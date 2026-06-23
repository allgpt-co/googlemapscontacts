"""
Quality and Confidence Scoring Engine.

Assigns entity confidence scores, website confidence scores, and QA flags
to healthcare facility records.
"""

import sys
import os
import json
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility


# ---------------------------------------------------------------------------
# Parked / Low-Quality Domain Indicators
# ---------------------------------------------------------------------------

PARKED_INDICATORS = [
    "parked", "domain for sale", "buy this domain", "this domain",
    "godaddy", "namecheap", "coming soon", "under construction",
    "website coming", "site under", "placeholder",
]

# Directory / social platforms that aren't official facility sites
SOCIAL_ONLY_DOMAINS = {
    "facebook.com", "yelp.com", "healthgrades.com", "zocdoc.com",
    "linkedin.com", "instagram.com", "twitter.com", "x.com",
    "youtube.com", "google.com", "yellowpages.com",
}


# ---------------------------------------------------------------------------
# Entity Confidence Scoring
# ---------------------------------------------------------------------------

def score_entity_confidence(facility):
    """
    Score overall confidence that a facility record is a real, valid entity.

    Scoring breakdown:
        - Has name:             +0.15
        - Has address:          +0.15
        - Has city+state+zip:   +0.15
        - Has phone:            +0.10
        - Has website:          +0.15
        - Multiple sources:     +0.10 per additional source (max 0.20)
        - Has NPI:              +0.05
        - Has CMS ID:           +0.05

    Args:
        facility: Dict with facility fields.

    Returns:
        Float from 0.0 to 1.0.
    """
    score = 0.0

    # Has name
    name = (facility.get("facility_name") or "").strip()
    if name:
        score += 0.15

    # Has address
    address = (facility.get("address_1") or "").strip()
    if address:
        score += 0.15

    # Has city + state + zip
    city = (facility.get("city") or "").strip()
    state = (facility.get("state") or "").strip()
    zip_code = (facility.get("zip") or "").strip()
    geo_fields = sum(1 for f in [city, state, zip_code] if f)
    if geo_fields == 3:
        score += 0.15
    elif geo_fields == 2:
        score += 0.10
    elif geo_fields == 1:
        score += 0.05

    # Has phone
    phone = (facility.get("phone_primary") or "").strip()
    if phone:
        score += 0.10

    # Has website
    website = (facility.get("website_url") or "").strip()
    if website:
        score += 0.15

    # Multiple sources
    source_count = facility.get("source_count", 1)
    if isinstance(source_count, (int, float)):
        if source_count >= 3:
            score += 0.20
        elif source_count >= 2:
            score += 0.10

    # Has NPI
    npi = str(facility.get("npi_ids") or facility.get("npi") or "").strip()
    if npi:
        score += 0.05

    # Has CMS ID
    cms_id = (facility.get("cms_id") or "").strip()
    if cms_id:
        score += 0.05

    return min(1.0, round(score, 4))


# ---------------------------------------------------------------------------
# Website Confidence Scoring
# ---------------------------------------------------------------------------

def score_website_confidence(facility, crawl_data=None):
    """
    Score confidence that the assigned website is the correct official site.

    Scoring breakdown:
        - Website found directly in listing: +0.30
        - Name match on site:                +0.20
        - Phone match on site:               +0.15
        - Address match on site:             +0.15
        - Has structured data:               +0.10
        - SSL (https):                       +0.05
        - Not redirected:                     +0.05

    Args:
        facility: Dict with facility fields.
        crawl_data: Optional dict with crawl results (contact, metadata, etc.)

    Returns:
        Float from 0.0 to 1.0.
    """
    score = 0.0

    website_url = (facility.get("website_url") or "").strip()
    if not website_url:
        return 0.0

    # Website source - was it found directly in a listing?
    website_source = (facility.get("website_source") or "").lower()
    if website_source in ("listing", "places", "maps", "cms", "direct"):
        score += 0.30
    elif website_source in ("serper", "search"):
        score += 0.15

    # If we have crawl data, check for matches
    if crawl_data:
        fac_name = (facility.get("facility_name") or "").lower()
        fac_phone = (facility.get("phone_primary") or "").replace(" ", "").replace("-", "")
        fac_phone_digits = "".join(c for c in fac_phone if c.isdigit())
        fac_address = (facility.get("address_1") or "").lower()

        # Name match on site
        site_title = (crawl_data.get("metadata", {}).get("title", "") or "").lower()
        site_text = ""
        contact = crawl_data.get("contact", {})
        metadata = crawl_data.get("metadata", {})

        if fac_name and site_title:
            name_words = [w for w in fac_name.split() if len(w) > 2]
            matching = sum(1 for w in name_words if w in site_title)
            if name_words and matching / len(name_words) > 0.5:
                score += 0.20

        # Phone match on site
        site_phones = contact.get("phones", [])
        if fac_phone_digits and site_phones:
            for sp in site_phones:
                sp_digits = "".join(c for c in str(sp) if c.isdigit())
                if len(sp_digits) >= 10 and sp_digits[-10:] == fac_phone_digits[-10:]:
                    score += 0.15
                    break

        # Address match on site
        site_addresses = contact.get("addresses", [])
        if fac_address and site_addresses:
            for sa in site_addresses:
                if fac_address[:20] in sa.lower():
                    score += 0.15
                    break

        # Has structured data
        structured = metadata.get("structured_data", [])
        if structured:
            score += 0.10
    else:
        # Without crawl data, give partial credit based on what we know
        existing_confidence = facility.get("website_confidence") or 0
        if existing_confidence > 0:
            score += existing_confidence * 0.5

    # SSL check
    if website_url.startswith("https://"):
        score += 0.05

    # Not redirected (check if final URL matches original)
    final_url = facility.get("final_url") or website_url
    if final_url and website_url:
        # Simple check: same domain means not redirected away
        orig_domain = _extract_domain_simple(website_url)
        final_domain = _extract_domain_simple(final_url)
        if orig_domain and final_domain and orig_domain == final_domain:
            score += 0.05

    return min(1.0, round(score, 4))


def _extract_domain_simple(url):
    """Extract domain from URL for simple comparison."""
    if not url:
        return ""
    url = url.lower().strip()
    if url.startswith("https://"):
        url = url[8:]
    elif url.startswith("http://"):
        url = url[7:]
    if url.startswith("www."):
        url = url[4:]
    return url.split("/")[0].split("?")[0]


# ---------------------------------------------------------------------------
# QA Flag Generation
# ---------------------------------------------------------------------------

def generate_qa_flags(facility):
    """
    Generate quality assurance flags for a facility record.

    Checks for common data quality issues and returns a list of flag strings.

    Args:
        facility: Dict with facility fields.

    Returns:
        List of flag strings.
    """
    flags = []

    # missing_website
    website = (facility.get("website_url") or "").strip()
    if not website:
        flags.append("missing_website")

    # missing_phone
    phone = (facility.get("phone_primary") or "").strip()
    if not phone:
        flags.append("missing_phone")

    # missing_address
    address = (facility.get("address_1") or "").strip()
    if not address:
        flags.append("missing_address")

    # missing_city_state
    city = (facility.get("city") or "").strip()
    state = (facility.get("state") or "").strip()
    if not city or not state:
        flags.append("missing_city_state")

    # suspected_duplicate
    if facility.get("suspected_duplicate"):
        flags.append("suspected_duplicate")

    # parked_domain
    if website:
        crawl_status = (facility.get("crawl_status") or "").lower()
        website_lower = website.lower()
        # Check for known parked indicators
        for indicator in PARKED_INDICATORS:
            if indicator in website_lower:
                flags.append("parked_domain")
                break
        # If crawl returned specific errors
        if crawl_status in ("parked", "unreachable", "error"):
            flags.append("parked_domain")

    # social_only_presence
    if website:
        domain = _extract_domain_simple(website)
        for social_domain in SOCIAL_ONLY_DOMAINS:
            if domain == social_domain or domain.endswith("." + social_domain):
                flags.append("social_only_presence")
                break

    # low_confidence
    entity_conf = facility.get("entity_confidence") or 0
    if isinstance(entity_conf, (int, float)) and entity_conf < 0.3:
        flags.append("low_confidence")

    # website_low_confidence
    web_conf = facility.get("website_confidence") or 0
    if website and isinstance(web_conf, (int, float)) and 0 < web_conf < 0.5:
        flags.append("website_low_confidence")

    # address_mismatch (if we have crawl data showing different address)
    if facility.get("address_mismatch"):
        flags.append("address_mismatch")

    # stale_record
    last_verified = facility.get("last_verified_at") or facility.get("last_crawled_at")
    if not last_verified:
        flags.append("stale_record")

    # missing_name
    name = (facility.get("facility_name") or "").strip()
    if not name:
        flags.append("missing_name")

    # missing_facility_type
    ftype = (facility.get("facility_type") or "").strip()
    if not ftype or ftype.lower() in ("unknown", "other"):
        flags.append("missing_facility_type")

    return flags


# ---------------------------------------------------------------------------
# Score All Facilities
# ---------------------------------------------------------------------------

def score_all_facilities():
    """
    Score every facility in the database and update confidence scores
    and QA flags.

    Returns:
        Dict stats: {total_processed, scored, flags_generated, errors}
    """
    stats = {
        "total_processed": 0,
        "scored": 0,
        "flags_generated": 0,
        "errors": 0,
    }

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "SELECT * FROM facilities WHERE status != 'merged'"
        )
        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
    except Exception as e:
        print(f"[ERROR] Loading facilities: {e}")
        pass  # Don't close thread-local connection
        return stats

    total = len(rows)
    print(f"[Scoring] Processing {total} facilities")

    # Also get source counts per facility
    source_counts = {}
    try:
        cursor.execute(
            "SELECT matched_location_id, COUNT(*) FROM source_records GROUP BY matched_location_id"
        )
        for row in cursor.fetchall():
            source_counts[row[0]] = row[1]
    except Exception:
        pass  # Table might not exist yet

    # Load crawl data for website confidence
    crawl_data_map = {}
    try:
        cursor.execute(
            "SELECT location_id, extracted_json FROM crawl_results"
        )
        for row in cursor.fetchall():
            if row[1]:
                try:
                    crawl_data_map[row[0]] = json.loads(row[1]) if isinstance(row[1], str) else row[1]
                except (json.JSONDecodeError, TypeError):
                    pass
    except Exception:
        pass  # Table might not exist yet

    for i, row in enumerate(rows):
        if (i + 1) % 1000 == 0:
            print(f"  Progress: {i + 1}/{total}")

        facility = dict(row)
        location_id = facility.get("location_id")

        try:
            # Add source count to facility
            facility["source_count"] = source_counts.get(location_id, 1)

            # Score entity confidence
            entity_score = score_entity_confidence(facility)

            # Score website confidence
            crawl_data = crawl_data_map.get(location_id)
            web_score = score_website_confidence(facility, crawl_data)

            # Generate QA flags
            facility["entity_confidence"] = entity_score
            facility["website_confidence"] = web_score
            qa_flags = generate_qa_flags(facility)

            # Update database
            update_fields = {
                "entity_confidence": entity_score,
            }

            if web_score > 0:
                update_fields["website_confidence"] = web_score

            if qa_flags:
                update_fields["qa_flags"] = json.dumps(qa_flags)
                stats["flags_generated"] += len(qa_flags)

            update_facility(location_id, update_fields)
            stats["scored"] += 1

        except Exception as e:
            import traceback
            print(f"  [ERROR] Scoring {location_id}: {e}")
            traceback.print_exc()
            stats["errors"] += 1

        stats["total_processed"] += 1

    print(f"\n[Scoring] Complete:")
    print(f"  Processed:  {stats['total_processed']}")
    print(f"  Scored:     {stats['scored']}")
    print(f"  QA flags:   {stats['flags_generated']}")
    print(f"  Errors:     {stats['errors']}")

    return stats


# ---------------------------------------------------------------------------
# Quality Report
# ---------------------------------------------------------------------------

def get_quality_report():
    """
    Generate a comprehensive quality report across all facilities.

    Returns:
        Dict with total, averages, distributions, flag counts, and coverage.
    """
    report = {
        "total_facilities": 0,
        "average_entity_confidence": 0.0,
        "average_website_confidence": 0.0,
        "confidence_bands": {
            "high (0.8-1.0)": 0,
            "medium (0.5-0.8)": 0,
            "low (0.3-0.5)": 0,
            "very_low (0-0.3)": 0,
        },
        "qa_flag_counts": {},
        "website_coverage_pct": 0.0,
        "phone_coverage_pct": 0.0,
        "address_coverage_pct": 0.0,
        "npi_coverage_pct": 0.0,
        "by_facility_type": {},
        "by_state_avg_confidence": {},
    }

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Total facilities
        cursor.execute(
            "SELECT COUNT(*) FROM facilities WHERE status != 'merged'"
        )
        total = cursor.fetchone()[0]
        report["total_facilities"] = total

        if total == 0:
            pass  # Don't close thread-local connection
            return report

        # Average confidence scores
        cursor.execute(
            "SELECT AVG(entity_confidence), AVG(website_confidence) "
            "FROM facilities WHERE status != 'merged'"
        )
        row = cursor.fetchone()
        report["average_entity_confidence"] = round(row[0] or 0, 4)
        report["average_website_confidence"] = round(row[1] or 0, 4)

        # Confidence bands
        cursor.execute(
            "SELECT "
            "  SUM(CASE WHEN entity_confidence >= 0.8 THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN entity_confidence >= 0.5 AND entity_confidence < 0.8 THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN entity_confidence >= 0.3 AND entity_confidence < 0.5 THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN entity_confidence < 0.3 OR entity_confidence IS NULL THEN 1 ELSE 0 END) "
            "FROM facilities WHERE status != 'merged'"
        )
        row = cursor.fetchone()
        report["confidence_bands"]["high (0.8-1.0)"] = row[0] or 0
        report["confidence_bands"]["medium (0.5-0.8)"] = row[1] or 0
        report["confidence_bands"]["low (0.3-0.5)"] = row[2] or 0
        report["confidence_bands"]["very_low (0-0.3)"] = row[3] or 0

        # QA flag counts
        cursor.execute(
            "SELECT qa_flags FROM facilities "
            "WHERE status != 'merged' AND qa_flags IS NOT NULL AND qa_flags != ''"
        )
        for row in cursor.fetchall():
            try:
                flags = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                if isinstance(flags, list):
                    for flag in flags:
                        if isinstance(flag, dict):
                            flag = json.dumps(flag)
                        elif not isinstance(flag, str):
                            flag = str(flag)
                        report["qa_flag_counts"][flag] = report["qa_flag_counts"].get(flag, 0) + 1
            except (json.JSONDecodeError, TypeError):
                pass

        # Coverage percentages
        cursor.execute(
            "SELECT "
            "  SUM(CASE WHEN website_url IS NOT NULL AND website_url != '' THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN phone_primary IS NOT NULL AND phone_primary != '' THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN address_1 IS NOT NULL AND address_1 != '' THEN 1 ELSE 0 END), "
            "  SUM(CASE WHEN npi_ids IS NOT NULL AND npi_ids != '' THEN 1 ELSE 0 END) "
            "FROM facilities WHERE status != 'merged'"
        )
        row = cursor.fetchone()
        report["website_coverage_pct"] = round(((row[0] or 0) / total) * 100, 2)
        report["phone_coverage_pct"] = round(((row[1] or 0) / total) * 100, 2)
        report["address_coverage_pct"] = round(((row[2] or 0) / total) * 100, 2)
        report["npi_coverage_pct"] = round(((row[3] or 0) / total) * 100, 2)

        # Average confidence by facility type
        cursor.execute(
            "SELECT facility_type, COUNT(*), AVG(entity_confidence) "
            "FROM facilities WHERE status != 'merged' "
            "GROUP BY facility_type ORDER BY COUNT(*) DESC"
        )
        for row in cursor.fetchall():
            ftype = row[0] or "unknown"
            report["by_facility_type"][ftype] = {
                "count": row[1],
                "avg_confidence": round(row[2] or 0, 4),
            }

        # Average confidence by state (top states)
        cursor.execute(
            "SELECT state, COUNT(*), AVG(entity_confidence) "
            "FROM facilities WHERE status != 'merged' "
            "GROUP BY state ORDER BY COUNT(*) DESC LIMIT 20"
        )
        for row in cursor.fetchall():
            state = row[0] or "unknown"
            report["by_state_avg_confidence"][state] = {
                "count": row[1],
                "avg_confidence": round(row[2] or 0, 4),
            }

    except Exception as e:
        print(f"[ERROR] Quality report: {e}")
        traceback.print_exc()
    finally:
        pass  # Don't close thread-local connection

    return report


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Quality & Confidence Scoring Engine")
    print("=" * 50)

    # Demo: score sample facilities
    sample_facilities = [
        {
            "facility_name": "Mayo Clinic",
            "address_1": "200 First Street SW",
            "city": "Rochester",
            "state": "MN",
            "zip": "55905",
            "phone_primary": "(507) 284-2511",
            "website_url": "https://www.mayoclinic.org",
            "npi": "1234567890",
            "cms_id": "240010",
            "source_count": 3,
        },
        {
            "facility_name": "Some Clinic",
            "address_1": "",
            "city": "Somewhere",
            "state": "CA",
            "zip": "",
            "phone_primary": "",
            "website_url": "",
            "npi": "",
            "cms_id": "",
            "source_count": 1,
        },
        {
            "facility_name": "Mid-Range Medical Center",
            "address_1": "500 Health Drive",
            "city": "Tampa",
            "state": "FL",
            "zip": "33601",
            "phone_primary": "(813) 555-0100",
            "website_url": "https://www.facebook.com/midrangemedical",
            "npi": "",
            "cms_id": "",
            "source_count": 1,
        },
    ]

    print("\nEntity confidence scoring:")
    for fac in sample_facilities:
        entity_score = score_entity_confidence(fac)
        web_score = score_website_confidence(fac)
        flags = generate_qa_flags(fac)
        print(f"\n  {fac['facility_name']}:")
        print(f"    Entity confidence:  {entity_score}")
        print(f"    Website confidence: {web_score}")
        print(f"    QA flags: {flags}")

    # To run full scoring:
    # stats = score_all_facilities()
    # report = get_quality_report()
    # print(json.dumps(report, indent=2))
