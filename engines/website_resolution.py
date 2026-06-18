"""
Website Resolution Engine - finds official websites for healthcare facilities
that don't have one.

Uses Serper branded search queries and a multi-signal scoring system to
identify the most likely official website for each facility.
"""

import sys
import os
import time
import traceback
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from connectors.serper_connector import resolve_website
from database import get_connection, update_facility
from utils.helpers import normalize_domain, extract_domain


# ---------------------------------------------------------------------------
# Directory / social blacklist - these are never official facility sites
# ---------------------------------------------------------------------------

DIRECTORY_BLACKLIST = {
    "yelp.com",
    "facebook.com",
    "healthgrades.com",
    "zocdoc.com",
    "vitals.com",
    "webmd.com",
    "npidb.org",
    "linkedin.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "mapquest.com",
    "yellowpages.com",
    "bbb.org",
    "indeed.com",
    "google.com",
    "bing.com",
    "npi.report",
    "doximity.com",
    "ratemds.com",
    "practo.com",
    "usnews.com",
    "wikipedia.org",
    "medicare.gov",
    "cms.gov",
    "tripadvisor.com",
    "manta.com",
    "superpages.com",
    "whitepages.com",
    "angieslist.com",
    "nextdoor.com",
    "tiktok.com",
    "pinterest.com",
}


import json

# ---------------------------------------------------------------------------
# Candidate Scoring
# ---------------------------------------------------------------------------

def _normalize_text(text):
    """Lowercase and strip non-alphanumeric for comparison."""
    if not text:
        return ""
    return "".join(c for c in text.lower() if c.isalnum() or c == " ").strip()


def _is_blacklisted(domain):
    """Check if domain is on the directory/social blacklist."""
    if not domain:
        return True
    domain = domain.lower().strip()
    for bl in DIRECTORY_BLACKLIST:
        if domain == bl or domain.endswith("." + bl):
            return True
    return False


def score_website_candidate(candidate, facility):
    """
    Score a search result candidate for how likely it is the official website.

    Args:
        candidate: Dict with keys like url, title, snippet, domain, position.
        facility: Dict with keys like facility_name, city, state, phone_primary.

    Returns:
        Float score from 0.0 to 1.0.
    """
    score = 0.0

    cand_domain = (candidate.get("domain", "")
                   or extract_domain(candidate.get("url", ""))
                   or "").lower()
    cand_title = (candidate.get("title", "") or "").lower()
    cand_snippet = (candidate.get("snippet", "") or "").lower()
    cand_position = candidate.get("position", 99)

    fac_name = _normalize_text(facility.get("facility_name", ""))
    fac_city = (facility.get("city", "") or "").lower()
    fac_state = (facility.get("state", "") or "").lower()
    fac_phone = (facility.get("phone_primary", "") or "").replace(" ", "").replace("-", "")

    # 1. Domain contains part of facility name (+0.3)
    if fac_name and cand_domain:
        name_words = [w for w in fac_name.split() if len(w) > 2]
        matching_words = sum(1 for w in name_words if w in cand_domain.replace(".", " "))
        if name_words and matching_words > 0:
            name_match_ratio = matching_words / len(name_words)
            score += 0.3 * name_match_ratio

    # 2. Title contains facility name (+0.2)
    if fac_name and cand_title:
        name_words = [w for w in fac_name.split() if len(w) > 2]
        matching_words = sum(1 for w in name_words if w in cand_title)
        if name_words and matching_words > 0:
            title_match_ratio = matching_words / len(name_words)
            score += 0.2 * title_match_ratio

    # 3. Snippet mentions city/state (+0.1)
    if fac_city and fac_city in cand_snippet:
        score += 0.05
    if fac_state and fac_state in cand_snippet:
        score += 0.05

    # 4. Domain is .com or .org (+0.1)
    if cand_domain:
        if cand_domain.endswith(".com") or cand_domain.endswith(".org"):
            score += 0.1
        elif cand_domain.endswith(".health") or cand_domain.endswith(".care"):
            score += 0.1

    # 5. Not a directory site (+0.2) / penalize if it IS a directory
    if _is_blacklisted(cand_domain):
        score -= 0.5  # Heavy penalty for directory/social sites
    else:
        score += 0.2

    # 6. Position 1 in search results (+0.1)
    if cand_position == 1:
        score += 0.1
    elif cand_position == 2:
        score += 0.05

    # Clamp between 0 and 1
    return max(0.0, min(1.0, score))


# ---------------------------------------------------------------------------
# Single Facility Resolution
# ---------------------------------------------------------------------------

def resolve_facility_website(location_id):
    """
    Resolve the official website for a single facility.

    Args:
        location_id: The facility location_id in the database.

    Returns:
        Dict {location_id, website_url, confidence, candidates_count} or None.
    """
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Load facility
        cursor.execute(
            "SELECT location_id, facility_name, city, state, phone_primary, "
            "website_url, website_confidence "
            "FROM facilities WHERE location_id = ?",
            (location_id,)
        )
        row = cursor.fetchone()
        if not row:
            print(f"  [WARN] Facility {location_id} not found")
            return None

        columns = ["location_id", "facility_name", "city", "state",
                    "phone_primary", "website_url", "website_confidence"]
        facility = dict(zip(columns, row))

        # Skip if already has high-confidence website
        current_confidence = facility.get("website_confidence") or 0
        if (facility.get("website_url")
                and current_confidence > 0.7):
            print(f"  [SKIP] {facility['facility_name']} - already resolved "
                  f"(confidence={current_confidence})")
            return None

        # Build search query
        name = facility.get("facility_name", "")
        city = facility.get("city", "")
        state = facility.get("state", "")
        phone = facility.get("phone_primary", "")

        # Call Serper to find website candidates
        candidates = resolve_website(
            facility_name=name,
            city=city,
            state=state,
            phone=phone
        )

        if not candidates:
            print(f"  [MISS] {name} - no candidates returned")
            return {
                "location_id": location_id,
                "website_url": None,
                "confidence": 0.0,
                "candidates_count": 0,
            }

        # Score each candidate
        scored = []
        for idx, cand in enumerate(candidates):
            cand["position"] = cand.get("position", idx + 1)
            cand_score = score_website_candidate(cand, facility)
            scored.append((cand, cand_score))

        # Sort by score descending
        scored.sort(key=lambda x: x[1], reverse=True)

        # Store all candidates in website_candidates table
        for cand, cand_score in scored:
            try:
                reasons = {
                    "title": cand.get("title", ""),
                    "snippet": cand.get("snippet", ""),
                    "position": cand.get("position", 0),
                    "query_variant": cand.get("query_variant", ""),
                }
                cursor.execute(
                    "INSERT INTO website_candidates "
                    "(location_id, candidate_url, candidate_domain, score, reasons_json) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        location_id,
                        cand.get("url", "") or cand.get("link", ""),
                        cand.get("domain", "") or extract_domain(cand.get("url", "")),
                        round(cand_score, 4),
                        json.dumps(reasons),
                    )
                )
            except Exception:
                pass  # Non-critical

        conn.commit()

        # Pick the best candidate
        best_cand, best_score = scored[0]

        if best_score > 0.4:
            best_url = best_cand.get("url", "") or best_cand.get("link", "")
            best_domain = (best_cand.get("domain", "")
                          or extract_domain(best_url)
                          or normalize_domain(best_url))

            # Update facility directly with the same connection to avoid transaction issues
            try:
                cursor.execute(
                    "UPDATE facilities SET website_url = ?, website_domain = ?, "
                    "website_confidence = ?, updated_at = ? WHERE location_id = ?",
                    (
                        best_url,
                        best_domain,
                        round(best_score, 4),
                        datetime.utcnow().isoformat(),
                        location_id
                    )
                )
                conn.commit()
                print(f"  [OK] {name} -> {best_domain} (score={best_score:.2f})")
            except Exception as update_err:
                print(f"  [UPDATE_ERROR] {name}: {update_err}")
                conn.rollback()
                raise

            return {
                "location_id": location_id,
                "website_url": best_url,
                "confidence": round(best_score, 4),
                "candidates_count": len(scored),
            }
        else:
            print(f"  [LOW] {name} - best score {best_score:.2f} below threshold")
            return {
                "location_id": location_id,
                "website_url": None,
                "confidence": round(best_score, 4),
                "candidates_count": len(scored),
            }

    except Exception as e:
        print(f"  [ERROR] Resolving website for {location_id}: {e}")
        traceback.print_exc()
        return None


# ---------------------------------------------------------------------------
# Bulk Resolution
# ---------------------------------------------------------------------------

def resolve_all_missing_websites(limit=None, min_confidence=0.4):
    """
    Resolve websites for all facilities that are missing one or have
    low-confidence assignments.

    Args:
        limit: Max number of facilities to process. None = unlimited.
        min_confidence: Minimum confidence to accept. Also used to select
                       facilities that need resolution.

    Returns:
        Dict stats: {total_processed, resolved, unresolved, errors, skipped}
    """
    stats = {
        "total_processed": 0,
        "resolved": 0,
        "unresolved": 0,
        "errors": 0,
        "skipped": 0,
    }

    conn = get_connection()
    cursor = conn.cursor()

    query = (
        "SELECT location_id FROM facilities "
        "WHERE status != 'merged' "
        "AND (website_url IS NULL OR website_url = '' "
        "     OR website_confidence IS NULL "
        "     OR website_confidence < ?) "
        "ORDER BY entity_confidence DESC"
    )
    params = [min_confidence]

    if limit:
        query += " LIMIT ?"
        params.append(limit)

    cursor.execute(query, params)
    rows = cursor.fetchall()

    location_ids = [row[0] for row in rows]
    total = len(location_ids)

    print(f"[WebsiteResolution] Found {total} facilities needing website resolution")

    for i, loc_id in enumerate(location_ids):
        if (i + 1) % 50 == 0 or i == 0:
            print(f"[WebsiteResolution] Processing {i + 1}/{total}...")

        stats["total_processed"] += 1

        try:
            result = resolve_facility_website(loc_id)

            if result is None:
                stats["skipped"] += 1
            elif result.get("website_url"):
                stats["resolved"] += 1
            else:
                stats["unresolved"] += 1

        except Exception as e:
            print(f"  [ERROR] {loc_id}: {e}")
            stats["errors"] += 1

        # Rate limit
        if i < total - 1:
            time.sleep(1.0)

    print(f"\n[WebsiteResolution] Complete:")
    print(f"  Processed:  {stats['total_processed']}")
    print(f"  Resolved:   {stats['resolved']}")
    print(f"  Unresolved: {stats['unresolved']}")
    print(f"  Skipped:    {stats['skipped']}")
    print(f"  Errors:     {stats['errors']}")

    return stats


def batch_resolve(location_ids, delay=1.0):
    """
    Resolve websites for specific facilities by ID.

    Args:
        location_ids: List of location_id values.
        delay: Seconds between API calls.

    Returns:
        Dict stats: {total_processed, resolved, unresolved, errors}
    """
    stats = {
        "total_processed": 0,
        "resolved": 0,
        "unresolved": 0,
        "errors": 0,
    }

    total = len(location_ids)
    print(f"[WebsiteResolution] Batch resolving {total} facilities")

    for i, loc_id in enumerate(location_ids):
        if (i + 1) % 20 == 0:
            print(f"[WebsiteResolution] Batch {i + 1}/{total}...")

        stats["total_processed"] += 1

        try:
            result = resolve_facility_website(loc_id)

            if result and result.get("website_url"):
                stats["resolved"] += 1
            else:
                stats["unresolved"] += 1

        except Exception as e:
            print(f"  [ERROR] {loc_id}: {e}")
            stats["errors"] += 1

        # Rate limit
        if delay > 0 and i < total - 1:
            time.sleep(delay)

    print(f"\n[WebsiteResolution] Batch complete:")
    print(f"  Processed:  {stats['total_processed']}")
    print(f"  Resolved:   {stats['resolved']}")
    print(f"  Unresolved: {stats['unresolved']}")
    print(f"  Errors:     {stats['errors']}")

    return stats


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Website Resolution Engine")
    print("=" * 50)

    # Demo scoring
    sample_facility = {
        "facility_name": "Mount Sinai Hospital",
        "city": "New York",
        "state": "NY",
        "phone_primary": "2122417981",
    }

    sample_candidates = [
        {
            "url": "https://www.mountsinai.org",
            "domain": "mountsinai.org",
            "title": "Mount Sinai Health System | New York City",
            "snippet": "Mount Sinai Health System in New York City...",
            "position": 1,
        },
        {
            "url": "https://www.healthgrades.com/hospital/mount-sinai",
            "domain": "healthgrades.com",
            "title": "Mount Sinai Hospital - Healthgrades",
            "snippet": "See ratings for Mount Sinai...",
            "position": 2,
        },
        {
            "url": "https://www.yelp.com/biz/mount-sinai-hospital-new-york",
            "domain": "yelp.com",
            "title": "Mount Sinai Hospital - Yelp",
            "snippet": "Reviews of Mount Sinai Hospital in NY...",
            "position": 3,
        },
    ]

    print("\nScoring sample candidates for Mount Sinai Hospital:")
    for cand in sample_candidates:
        s = score_website_candidate(cand, sample_facility)
        print(f"  {cand['domain']:30s} -> score={s:.3f}")

    # To run actual resolution:
    # stats = resolve_all_missing_websites(limit=10)
    # print(stats)
