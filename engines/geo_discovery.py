"""
Geo Discovery Engine - plans and executes nationwide discovery searches.

Orchestrates Serper, CMS, and NPPES connectors to discover healthcare
facilities across the United States.
"""

import sys
import os
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from connectors.serper_connector import discover_facilities_in_area, batch_discover
from connectors.cms_connector import import_all_hospitals
from connectors.nppes_connector import fetch_providers_by_state
from database import (
    init_db, insert_facility, insert_source_record,
    insert_discovery_job, update_job_status, find_facility_by_name_and_address,
    get_connection
)
from taxonomy.provider_types import classify_facility_type, normalize_facility_name
from utils.helpers import normalize_phone, normalize_domain


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

US_STATES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC"
]

DEFAULT_CATEGORIES = [
    "hospital",
    "medical clinic",
    "urgent care",
    "family practice",
    "internal medicine",
    "cardiology clinic",
    "oncology center",
    "radiology center",
    "surgery center",
    "dialysis center",
    "rehab facility",
    "dental clinic",
    "behavioral health clinic",
    "pediatric clinic",
    "orthopedic clinic",
    "dermatology clinic",
    "ophthalmology clinic",
    "OB/GYN clinic",
    "ENT clinic",
    "nursing home",
    "skilled nursing facility",
    "home health agency",
    "hospice",
    "community health center",
    "imaging center",
    "physical therapy clinic",
]

# Major cities per state for search targeting
MAJOR_CITIES = {
    "AL": ["Birmingham", "Montgomery", "Huntsville", "Mobile", "Tuscaloosa"],
    "AK": ["Anchorage", "Fairbanks", "Juneau", "Sitka", "Wasilla"],
    "AZ": ["Phoenix", "Tucson", "Mesa", "Scottsdale", "Chandler", "Tempe"],
    "AR": ["Little Rock", "Fort Smith", "Fayetteville", "Springdale", "Jonesboro"],
    "CA": ["Los Angeles", "San Francisco", "San Diego", "San Jose", "Sacramento",
            "Fresno", "Oakland", "Long Beach", "Bakersfield", "Anaheim",
            "Riverside", "Santa Ana", "Irvine", "Stockton"],
    "CO": ["Denver", "Colorado Springs", "Aurora", "Fort Collins", "Boulder"],
    "CT": ["Hartford", "New Haven", "Bridgeport", "Stamford", "Waterbury"],
    "DE": ["Wilmington", "Dover", "Newark"],
    "FL": ["Miami", "Orlando", "Tampa", "Jacksonville", "Fort Lauderdale",
            "St. Petersburg", "Tallahassee", "Hialeah", "Cape Coral", "Naples"],
    "GA": ["Atlanta", "Augusta", "Savannah", "Columbus", "Macon"],
    "HI": ["Honolulu", "Hilo", "Kailua", "Pearl City"],
    "ID": ["Boise", "Meridian", "Nampa", "Idaho Falls", "Pocatello"],
    "IL": ["Chicago", "Springfield", "Peoria", "Rockford", "Naperville", "Aurora", "Joliet"],
    "IN": ["Indianapolis", "Fort Wayne", "Evansville", "South Bend", "Carmel"],
    "IA": ["Des Moines", "Cedar Rapids", "Davenport", "Sioux City", "Iowa City"],
    "KS": ["Wichita", "Overland Park", "Kansas City", "Topeka", "Olathe"],
    "KY": ["Louisville", "Lexington", "Bowling Green", "Owensboro", "Covington"],
    "LA": ["New Orleans", "Baton Rouge", "Shreveport", "Lafayette", "Lake Charles"],
    "ME": ["Portland", "Lewiston", "Bangor", "Augusta"],
    "MD": ["Baltimore", "Bethesda", "Rockville", "Frederick", "Silver Spring"],
    "MA": ["Boston", "Worcester", "Springfield", "Cambridge", "Lowell"],
    "MI": ["Detroit", "Grand Rapids", "Ann Arbor", "Lansing", "Flint", "Kalamazoo"],
    "MN": ["Minneapolis", "St. Paul", "Rochester", "Duluth", "Bloomington"],
    "MS": ["Jackson", "Gulfport", "Hattiesburg", "Biloxi", "Southaven"],
    "MO": ["Kansas City", "St. Louis", "Springfield", "Columbia", "Jefferson City"],
    "MT": ["Billings", "Missoula", "Great Falls", "Bozeman", "Helena"],
    "NE": ["Omaha", "Lincoln", "Bellevue", "Grand Island"],
    "NV": ["Las Vegas", "Reno", "Henderson", "Sparks", "Carson City"],
    "NH": ["Manchester", "Nashua", "Concord", "Dover"],
    "NJ": ["Newark", "Jersey City", "Trenton", "Paterson", "Elizabeth", "Edison", "Camden"],
    "NM": ["Albuquerque", "Las Cruces", "Santa Fe", "Rio Rancho", "Roswell"],
    "NY": ["New York", "Buffalo", "Rochester", "Syracuse", "Albany", "Yonkers",
            "White Plains", "New Rochelle"],
    "NC": ["Charlotte", "Raleigh", "Durham", "Greensboro", "Winston-Salem", "Fayetteville"],
    "ND": ["Fargo", "Bismarck", "Grand Forks", "Minot"],
    "OH": ["Columbus", "Cleveland", "Cincinnati", "Toledo", "Akron", "Dayton"],
    "OK": ["Oklahoma City", "Tulsa", "Norman", "Broken Arrow", "Edmond"],
    "OR": ["Portland", "Salem", "Eugene", "Bend", "Medford"],
    "PA": ["Philadelphia", "Pittsburgh", "Allentown", "Erie", "Reading", "Harrisburg"],
    "RI": ["Providence", "Warwick", "Cranston", "Pawtucket"],
    "SC": ["Charleston", "Columbia", "Greenville", "Myrtle Beach", "Rock Hill"],
    "SD": ["Sioux Falls", "Rapid City", "Aberdeen", "Brookings"],
    "TN": ["Nashville", "Memphis", "Knoxville", "Chattanooga", "Murfreesboro"],
    "TX": ["Houston", "Dallas", "San Antonio", "Austin", "Fort Worth",
            "El Paso", "Arlington", "Plano", "Lubbock", "Corpus Christi"],
    "UT": ["Salt Lake City", "Provo", "West Valley City", "Ogden", "St. George"],
    "VT": ["Burlington", "South Burlington", "Rutland", "Montpelier"],
    "VA": ["Virginia Beach", "Norfolk", "Richmond", "Arlington", "Fairfax", "Alexandria"],
    "WA": ["Seattle", "Spokane", "Tacoma", "Vancouver", "Bellevue", "Olympia"],
    "WV": ["Charleston", "Huntington", "Morgantown", "Parkersburg", "Wheeling"],
    "WI": ["Milwaukee", "Madison", "Green Bay", "Kenosha", "Racine"],
    "WY": ["Cheyenne", "Casper", "Laramie", "Gillette", "Rock Springs"],
    "DC": ["Washington"],
}

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia"
}


# ---------------------------------------------------------------------------
# Crawl Plan Generation
# ---------------------------------------------------------------------------

def generate_crawl_plan(states=None, categories=None, cities_per_state=None):
    """
    Generate a crawl plan for nationwide healthcare facility discovery.

    Args:
        states: List of two-letter state codes. None = all 50 states + DC.
        categories: List of healthcare facility categories. None = defaults.
        cities_per_state: Dict of {state: [city list]}. None = use MAJOR_CITIES.

    Returns:
        List of job dicts: {state, city, category, query, status}
    """
    if states is None:
        states = list(US_STATES)
    if categories is None:
        categories = list(DEFAULT_CATEGORIES)
    if cities_per_state is None:
        cities_per_state = MAJOR_CITIES

    jobs = []
    for state in states:
        state = state.upper()
        cities = cities_per_state.get(state, [])
        if not cities:
            # Fallback: use the state name itself as a broad search
            state_name = STATE_NAMES.get(state, state)
            cities = [state_name]

        for city in cities:
            for category in categories:
                query = f"{category} in {city}, {state}"
                job = {
                    "state": state,
                    "city": city,
                    "category": category,
                    "query": query,
                    "status": "pending",
                }
                jobs.append(job)

    print(f"[GeoDiscovery] Generated crawl plan: {len(jobs)} jobs "
          f"across {len(states)} states, {len(categories)} categories")
    return jobs


# ---------------------------------------------------------------------------
# Serper-based Discovery
# ---------------------------------------------------------------------------

def _normalize_serper_result(result, state, city, category):
    """Normalize a raw Serper search result into a facility dict."""
    name = result.get("title", "") or result.get("name", "")
    raw_address = result.get("address", "")
    phone = result.get("phone", "")
    website = result.get("link", "") or result.get("website", "")
    lat = result.get("latitude") or result.get("lat")
    lng = result.get("longitude") or result.get("lng")

    normalized_name = normalize_facility_name(name) if name else name
    ftype, _, _ = classify_facility_type(name, [category]) if name else ("unknown", "", 0.0)
    normalized_phone_val = normalize_phone(phone) if phone else None
    website_domain = normalize_domain(website) if website else None

    facility = {
        "facility_name": normalized_name or name,
        "normalized_name": (normalized_name or name or "").lower(),
        "facility_type": ftype,
        "address_1": raw_address,
        "city": city,
        "state": state,
        "phone_primary": normalized_phone_val,
        "website_url": website,
        "website_domain": website_domain,
        "lat": lat,
        "lng": lng,
        "status": "active",
    }
    # Keep raw_name for source_record but don't put it in the facility dict
    facility["_raw_name"] = name
    return facility


def run_serper_discovery(states=None, categories=None, cities=None, delay=1.0):
    """
    Run Serper-based discovery of healthcare facilities.

    Args:
        states: List of state codes to search. None = all.
        categories: Healthcare categories. None = defaults.
        cities: Dict {state: [city list]}. None = use MAJOR_CITIES.
        delay: Seconds between API calls.

    Returns:
        Dict with stats: {total_searched, total_found, new_facilities,
                         duplicate_skipped, errors}
    """
    plan = generate_crawl_plan(states=states, categories=categories,
                               cities_per_state=cities)

    stats = {
        "total_searched": 0,
        "total_found": 0,
        "new_facilities": 0,
        "duplicate_skipped": 0,
        "errors": 0,
        "jobs_completed": 0,
        "jobs_failed": 0,
    }

    for i, job in enumerate(plan):
        job_id = insert_discovery_job(job)
        print(f"[GeoDiscovery] Job {i + 1}/{len(plan)}: {job['query']}")

        try:
            results = discover_facilities_in_area(
                job["category"], job["city"], job["state"]
            )

            if results is None:
                results = []

            stats["total_searched"] += 1
            stats["total_found"] += len(results)

            for result in results:
                try:
                    facility = _normalize_serper_result(
                        result, job["state"], job["city"], job["category"]
                    )

                    # Check for existing record to avoid duplicates
                    existing = find_facility_by_name_and_address(
                        facility["facility_name"],
                        facility.get("city", job["city"]),
                        facility["state"]
                    )

                    if existing:
                        stats["duplicate_skipped"] += 1
                        continue

                    # Insert new facility
                    location_id = insert_facility(facility)

                    # Store raw source record
                    source_record = {
                        "matched_location_id": location_id,
                        "source_type": "serper",
                        "raw_name": facility.get("_raw_name", ""),
                        "raw_address": facility.get("address_1", ""),
                        "raw_phone": facility.get("phone_primary", ""),
                        "raw_website": facility.get("website_url", ""),
                        "raw_payload_json": str(result),
                    }
                    insert_source_record(source_record)

                    stats["new_facilities"] += 1

                except Exception as e:
                    print(f"  [ERROR] Processing result: {e}")
                    stats["errors"] += 1

            update_job_status(job_id, "completed")
            stats["jobs_completed"] += 1

        except Exception as e:
            print(f"  [ERROR] Job failed: {e}")
            traceback.print_exc()
            update_job_status(job_id, "failed")
            stats["jobs_failed"] += 1
            stats["errors"] += 1

        # Rate limiting
        if delay > 0 and i < len(plan) - 1:
            time.sleep(delay)

    print(f"\n[GeoDiscovery] Serper discovery complete:")
    print(f"  Searched: {stats['total_searched']}")
    print(f"  Found:    {stats['total_found']}")
    print(f"  New:      {stats['new_facilities']}")
    print(f"  Dupes:    {stats['duplicate_skipped']}")
    print(f"  Errors:   {stats['errors']}")

    return stats


# ---------------------------------------------------------------------------
# CMS Import
# ---------------------------------------------------------------------------

def run_cms_import():
    """
    Import hospitals from CMS public datasets.

    Returns:
        Dict with stats: {total_fetched, new_facilities, duplicate_skipped, errors}
    """
    stats = {
        "total_fetched": 0,
        "new_facilities": 0,
        "duplicate_skipped": 0,
        "errors": 0,
    }

    print("[GeoDiscovery] Starting CMS hospital import...")

    try:
        hospitals = import_all_hospitals()
    except Exception as e:
        print(f"[ERROR] Failed to fetch CMS data: {e}")
        traceback.print_exc()
        stats["errors"] += 1
        return stats

    if not hospitals:
        print("[GeoDiscovery] No hospitals returned from CMS.")
        return stats

    stats["total_fetched"] = len(hospitals)
    print(f"[GeoDiscovery] Fetched {len(hospitals)} hospitals from CMS")

    for i, hospital in enumerate(hospitals):
        if (i + 1) % 500 == 0:
            print(f"  Processing CMS record {i + 1}/{len(hospitals)}...")

        try:
            name = hospital.get("hospital_name", "") or hospital.get("facility_name", "") or hospital.get("name", "")
            address = hospital.get("address", "") or hospital.get("address_1", "")
            city = hospital.get("city", "")
            state = hospital.get("state", "")
            zip_code = hospital.get("zip_code", "") or hospital.get("zip", "")
            phone = hospital.get("phone_number", "") or hospital.get("phone", "")
            cms_id = hospital.get("provider_id", "") or hospital.get("cms_id", "")
            hospital_type = hospital.get("hospital_type", "")

            if not name:
                stats["errors"] += 1
                continue

            normalized_name = normalize_facility_name(name)
            normalized_phone_val = normalize_phone(phone) if phone else None
            ftype, _, _ = classify_facility_type(name, [hospital_type] if hospital_type else None)

            # Check for existing
            existing = find_facility_by_name_and_address(normalized_name, city, state)

            if existing:
                stats["duplicate_skipped"] += 1
                continue

            facility = {
                "facility_name": normalized_name or name,
                "normalized_name": normalized_name.lower() if normalized_name else "",
                "facility_type": ftype,
                "address_1": address,
                "city": city,
                "state": state,
                "zip": zip_code,
                "phone_primary": normalized_phone_val,
                "cms_ids": cms_id,
                "status": "active",
            }

            location_id = insert_facility(facility)

            source_record = {
                "matched_location_id": location_id,
                "source_type": "cms",
                "raw_name": name,
                "raw_address": address,
                "raw_phone": phone,
                "raw_website": "",
                "raw_payload_json": str(hospital),
            }
            insert_source_record(source_record)

            stats["new_facilities"] += 1

        except Exception as e:
            print(f"  [ERROR] CMS record processing: {e}")
            stats["errors"] += 1

    print(f"\n[GeoDiscovery] CMS import complete:")
    print(f"  Fetched:  {stats['total_fetched']}")
    print(f"  New:      {stats['new_facilities']}")
    print(f"  Dupes:    {stats['duplicate_skipped']}")
    print(f"  Errors:   {stats['errors']}")

    return stats


# ---------------------------------------------------------------------------
# NPPES Import
# ---------------------------------------------------------------------------

def run_nppes_import(states=None):
    """
    Import provider organizations from NPPES/NPI registry.

    Args:
        states: List of state codes. None = all states.

    Returns:
        Dict with stats: {total_fetched, new_facilities, duplicate_skipped, errors}
    """
    if states is None:
        states = list(US_STATES)

    stats = {
        "total_fetched": 0,
        "new_facilities": 0,
        "duplicate_skipped": 0,
        "errors": 0,
        "states_processed": 0,
    }

    for state_idx, state in enumerate(states):
        state = state.upper()
        print(f"[GeoDiscovery] NPPES import for {state} "
              f"({state_idx + 1}/{len(states)})...")

        try:
            providers = fetch_providers_by_state(state)
        except Exception as e:
            print(f"  [ERROR] Failed to fetch NPPES data for {state}: {e}")
            stats["errors"] += 1
            continue

        if not providers:
            print(f"  No providers found for {state}")
            stats["states_processed"] += 1
            continue

        stats["total_fetched"] += len(providers)

        for provider in providers:
            try:
                name = (provider.get("basic", {}).get("organization_name", "")
                        or provider.get("organization_name", "")
                        or provider.get("name", ""))
                npi = provider.get("number", "") or provider.get("npi", "")

                # Get address from first practice location
                addresses = provider.get("addresses", [])
                practice_addr = {}
                for addr in addresses:
                    if addr.get("address_purpose", "").upper() == "LOCATION":
                        practice_addr = addr
                        break
                if not practice_addr and addresses:
                    practice_addr = addresses[0]

                address = practice_addr.get("address_1", "")
                city = practice_addr.get("city", "")
                prov_state = practice_addr.get("state", state)
                zip_code = practice_addr.get("postal_code", "")
                phone = practice_addr.get("telephone_number", "")

                if not name:
                    continue

                normalized_name = normalize_facility_name(name)
                normalized_phone_val = normalize_phone(phone) if phone else None
                ftype, _, _ = classify_facility_type(name)

                # Check existing
                existing = find_facility_by_name_and_address(
                    normalized_name, city, prov_state
                )

                if existing:
                    stats["duplicate_skipped"] += 1
                    continue

                facility = {
                    "facility_name": normalized_name or name,
                    "normalized_name": normalized_name.lower() if normalized_name else "",
                    "facility_type": ftype,
                    "address_1": address,
                    "city": city,
                    "state": prov_state,
                    "zip": zip_code,
                    "phone_primary": normalized_phone_val,
                    "npi_ids": npi,
                    "status": "active",
                }

                location_id = insert_facility(facility)

                source_record = {
                    "matched_location_id": location_id,
                    "source_type": "nppes",
                    "raw_name": name,
                    "raw_address": address,
                    "raw_phone": phone,
                    "raw_website": "",
                    "raw_payload_json": str(provider),
                }
                insert_source_record(source_record)

                stats["new_facilities"] += 1

            except Exception as e:
                print(f"  [ERROR] NPPES record: {e}")
                stats["errors"] += 1

        stats["states_processed"] += 1

    print(f"\n[GeoDiscovery] NPPES import complete:")
    print(f"  States:   {stats['states_processed']}")
    print(f"  Fetched:  {stats['total_fetched']}")
    print(f"  New:      {stats['new_facilities']}")
    print(f"  Dupes:    {stats['duplicate_skipped']}")
    print(f"  Errors:   {stats['errors']}")

    return stats


# ---------------------------------------------------------------------------
# Full Discovery Pipeline
# ---------------------------------------------------------------------------

def run_full_discovery(states=None, categories=None):
    """
    Run the complete multi-source discovery pipeline.

    Phase 1: CMS import (backbone)
    Phase 2: NPPES import
    Phase 3: Serper geo discovery

    Args:
        states: List of state codes. None = all states.
        categories: Healthcare categories. None = defaults.

    Returns:
        Dict with combined stats from all phases.
    """
    print("=" * 70)
    print("[GeoDiscovery] FULL DISCOVERY PIPELINE")
    print("=" * 70)

    combined = {
        "cms": {},
        "nppes": {},
        "serper": {},
    }

    # Phase 1: CMS backbone
    print("\n--- Phase 1: CMS Hospital Import ---")
    combined["cms"] = run_cms_import()

    # Phase 2: NPPES
    print("\n--- Phase 2: NPPES Provider Import ---")
    combined["nppes"] = run_nppes_import(states=states)

    # Phase 3: Serper
    print("\n--- Phase 3: Serper Geo Discovery ---")
    combined["serper"] = run_serper_discovery(states=states, categories=categories)

    # Summary
    total_new = (combined["cms"].get("new_facilities", 0)
                 + combined["nppes"].get("new_facilities", 0)
                 + combined["serper"].get("new_facilities", 0))
    total_dupes = (combined["cms"].get("duplicate_skipped", 0)
                   + combined["nppes"].get("duplicate_skipped", 0)
                   + combined["serper"].get("duplicate_skipped", 0))
    total_errors = (combined["cms"].get("errors", 0)
                    + combined["nppes"].get("errors", 0)
                    + combined["serper"].get("errors", 0))

    print("\n" + "=" * 70)
    print("[GeoDiscovery] FULL DISCOVERY SUMMARY")
    print("=" * 70)
    print(f"  Total new facilities:  {total_new}")
    print(f"  Total duplicates:      {total_dupes}")
    print(f"  Total errors:          {total_errors}")
    print(f"  CMS new:               {combined['cms'].get('new_facilities', 0)}")
    print(f"  NPPES new:             {combined['nppes'].get('new_facilities', 0)}")
    print(f"  Serper new:            {combined['serper'].get('new_facilities', 0)}")
    print("=" * 70)

    combined["summary"] = {
        "total_new": total_new,
        "total_dupes": total_dupes,
        "total_errors": total_errors,
    }

    return combined


# ---------------------------------------------------------------------------
# Coverage Summary
# ---------------------------------------------------------------------------

def get_coverage_summary():
    """
    Query the database for coverage statistics.

    Returns:
        Dict with counts by state, facility_type, website coverage, etc.
    """
    conn = get_connection()
    cursor = conn.cursor()

    summary = {
        "total_facilities": 0,
        "by_state": {},
        "by_facility_type": {},
        "with_website": 0,
        "without_website": 0,
        "website_coverage_pct": 0.0,
        "by_source": {},
        "with_phone": 0,
        "with_npi": 0,
        "with_cms_id": 0,
    }

    try:
        # Total count
        cursor.execute("SELECT COUNT(*) FROM facilities WHERE status != 'merged'")
        row = cursor.fetchone()
        summary["total_facilities"] = row[0] if row else 0

        # By state
        cursor.execute(
            "SELECT state, COUNT(*) FROM facilities "
            "WHERE status != 'merged' GROUP BY state ORDER BY COUNT(*) DESC"
        )
        for row in cursor.fetchall():
            summary["by_state"][row[0]] = row[1]

        # By facility type
        cursor.execute(
            "SELECT facility_type, COUNT(*) FROM facilities "
            "WHERE status != 'merged' GROUP BY facility_type ORDER BY COUNT(*) DESC"
        )
        for row in cursor.fetchall():
            summary["by_facility_type"][row[0] or "unknown"] = row[1]

        # Website coverage
        cursor.execute(
            "SELECT COUNT(*) FROM facilities "
            "WHERE status != 'merged' AND website_url IS NOT NULL AND website_url != ''"
        )
        row = cursor.fetchone()
        summary["with_website"] = row[0] if row else 0
        summary["without_website"] = summary["total_facilities"] - summary["with_website"]

        if summary["total_facilities"] > 0:
            summary["website_coverage_pct"] = round(
                (summary["with_website"] / summary["total_facilities"]) * 100, 2
            )

        # By source
        cursor.execute(
            "SELECT source_type, COUNT(*) FROM source_records GROUP BY source_type"
        )
        for row in cursor.fetchall():
            summary["by_source"][row[0] or "unknown"] = row[1]

        # Phone coverage
        cursor.execute(
            "SELECT COUNT(*) FROM facilities "
            "WHERE status != 'merged' AND phone_primary IS NOT NULL AND phone_primary != ''"
        )
        row = cursor.fetchone()
        summary["with_phone"] = row[0] if row else 0

        # NPI coverage
        cursor.execute(
            "SELECT COUNT(*) FROM facilities "
            "WHERE status != 'merged' AND npi_ids IS NOT NULL AND npi_ids != ''"
        )
        row = cursor.fetchone()
        summary["with_npi"] = row[0] if row else 0

        # CMS ID coverage
        cursor.execute(
            "SELECT COUNT(*) FROM facilities "
            "WHERE status != 'merged' AND cms_ids IS NOT NULL AND cms_ids != ''"
        )
        row = cursor.fetchone()
        summary["with_cms_id"] = row[0] if row else 0

    except Exception as e:
        print(f"[ERROR] Coverage summary query failed: {e}")
        traceback.print_exc()

    return summary


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Geo Discovery Engine")
    print("=" * 50)

    # Demo: generate a small crawl plan
    plan = generate_crawl_plan(states=["CA", "NY"], categories=["hospital", "urgent care"])
    print(f"\nSample plan (CA + NY, 2 categories):")
    for job in plan[:5]:
        print(f"  {job['query']}")
    print(f"  ... ({len(plan)} total jobs)")

    # If you want to run actual discovery, uncomment:
    # init_db()
    # stats = run_full_discovery(states=["CA"], categories=["hospital"])
    # print(stats)

    # Coverage summary (requires database):
    # summary = get_coverage_summary()
    # print(summary)
