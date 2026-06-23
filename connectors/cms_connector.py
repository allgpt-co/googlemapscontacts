"""
CMS (Centers for Medicare & Medicaid Services) data connector.
Fetches hospital and provider data from the free CMS Provider Data API.
"""

import os
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CMS_HOSPITAL_ENDPOINT = "https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0"

MAX_RETRIES = 3
RATE_LIMIT_DELAY = 1.0  # seconds between calls
DEFAULT_PAGE_SIZE = 500


def _request_with_retry(url, params=None):
    """GET request with exponential-backoff retry."""
    last_exception = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(url, params=params, timeout=60)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 429:
                wait = 2 ** attempt
                print(f"[cms] Rate limited (429). Retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
                time.sleep(wait)
                continue
            else:
                print(f"[cms] HTTP {resp.status_code}: {resp.text[:300]}")
                resp.raise_for_status()
        except requests.exceptions.RequestException as exc:
            last_exception = exc
            wait = 2 ** attempt
            print(f"[cms] Request error: {exc}. Retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
            time.sleep(wait)

    print(f"[cms] All {MAX_RETRIES} retries exhausted.")
    if last_exception:
        raise last_exception
    return {}


def normalize_cms_record(raw_record):
    """
    Map CMS field names to our standard schema fields.

    CMS datasets use varying field names; this function handles the most common
    variations seen in the Hospital General Information dataset.

    Args:
        raw_record: Raw dict from the CMS API response.

    Returns:
        Normalized dict with standard field names.
    """
    def _get(keys, default=""):
        """Return the first matching key's value from raw_record."""
        if isinstance(keys, str):
            keys = [keys]
        for key in keys:
            val = raw_record.get(key)
            if val is not None and val != "":
                return val
        return default

    return {
        "name": _get(["facility_name", "hospital_name", "provider_name", "name"]),
        "address_1": _get(["address", "address_1", "street_address", "provider_street_address"]),
        "city": _get(["city", "city_town", "provider_city"]),
        "state": _get(["state", "state_code", "provider_state"]),
        "zip": _get(["zip_code", "zip", "postal_code", "provider_zip_code"]),
        "county": _get(["county_name", "county", "county_parish"]),
        "phone": _get(["phone_number", "telephone_number", "phone", "provider_phone_number"]),
        "facility_type": _get(["hospital_type", "facility_type", "provider_type"]),
        "cms_id": _get(["facility_id", "provider_id", "cms_certification_number", "ccn"]),
        "ownership_type": _get(["hospital_ownership", "ownership_type", "ownership"]),
        "has_emergency": _get(["emergency_services", "has_emergency_services"]),
        "rating": _get(["hospital_overall_rating", "overall_rating", "rating"]),
        "source_type": "cms",
    }


def fetch_cms_hospitals(limit=500, offset=0):
    """
    Fetch a page of hospital records from the CMS Provider Data API.

    Args:
        limit: Number of records per page (max varies by endpoint; 500 is safe).
        offset: Record offset for pagination.

    Returns:
        List of normalized hospital dicts.
    """
    print(f"[cms] Fetching hospitals: limit={limit}, offset={offset}")
    params = {
        "limit": limit,
        "offset": offset,
    }
    data = _request_with_retry(CMS_HOSPITAL_ENDPOINT, params=params)

    # CMS API wraps results in a "results" key
    results_raw = data.get("results", data.get("data", []))
    if isinstance(results_raw, list):
        records = results_raw
    else:
        # Sometimes the API returns the list at the top level
        records = data if isinstance(data, list) else []

    normalized = [normalize_cms_record(r) for r in records]
    print(f"[cms] Fetched {len(normalized)} hospitals (offset={offset})")
    return normalized


def import_all_hospitals():
    """
    Paginate through ALL Medicare-certified hospitals in the CMS database.
    There are approximately 5,000 hospitals.

    Returns:
        List of all normalized hospital dicts.
    """
    print("[cms] Starting full hospital import...")
    all_records = []
    offset = 0
    page = 0

    while True:
        page += 1
        batch = fetch_cms_hospitals(limit=DEFAULT_PAGE_SIZE, offset=offset)
        if not batch:
            print(f"[cms] No more records at offset {offset}. Stopping.")
            break

        all_records.extend(batch)
        print(f"[cms] Page {page}: {len(batch)} records | Total so far: {len(all_records)}")

        if len(batch) < DEFAULT_PAGE_SIZE:
            # Last page — fewer records than requested means we've hit the end
            print("[cms] Received partial page — import complete.")
            break

        offset += DEFAULT_PAGE_SIZE
        time.sleep(RATE_LIMIT_DELAY)

    print(f"[cms] Full import complete: {len(all_records)} hospitals")
    return all_records


def fetch_cms_providers_by_state(state):
    """
    Query the CMS Hospital General Information API filtered by state.

    Args:
        state: Two-letter state abbreviation (e.g. "TX", "CA").

    Returns:
        List of normalized hospital dicts for the given state.
    """
    state = state.upper().strip()
    print(f"[cms] Fetching hospitals for state: {state}")

    all_records = []
    offset = 0
    page = 0

    while True:
        page += 1
        params = {
            "limit": DEFAULT_PAGE_SIZE,
            "offset": offset,
            "conditions[0][property]": "state",
            "conditions[0][value]": state,
            "conditions[0][operator]": "=",
        }
        data = _request_with_retry(CMS_HOSPITAL_ENDPOINT, params=params)

        results_raw = data.get("results", data.get("data", []))
        if isinstance(results_raw, list):
            records = results_raw
        else:
            records = data if isinstance(data, list) else []

        if not records:
            print(f"[cms] No more records for {state} at offset {offset}.")
            break

        normalized = [normalize_cms_record(r) for r in records]
        all_records.extend(normalized)
        print(f"[cms] State {state} page {page}: {len(normalized)} records | Total: {len(all_records)}")

        if len(records) < DEFAULT_PAGE_SIZE:
            break

        offset += DEFAULT_PAGE_SIZE
        time.sleep(RATE_LIMIT_DELAY)

    print(f"[cms] State {state}: {len(all_records)} hospitals total")
    return all_records


# ---------------------------------------------------------------------------
# Quick self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("CMS Connector — Self-Test")
    print("=" * 60)

    # Test 1: Fetch a small page
    print("\n--- Test 1: Fetch first 5 hospitals ---")
    hospitals = fetch_cms_hospitals(limit=5, offset=0)
    for h in hospitals:
        print(f"  {h['name']} | {h['city']}, {h['state']} | CMS ID: {h['cms_id']} | Type: {h['facility_type']}")

    # Test 2: By state
    print("\n--- Test 2: Hospitals in WY (small state) ---")
    wy = fetch_cms_providers_by_state("WY")
    print(f"  Total WY hospitals: {len(wy)}")
    for h in wy[:3]:
        print(f"  {h['name']} — {h['city']}, {h['state']}")

    # Test 3: Normalize a sample record
    print("\n--- Test 3: normalize_cms_record ---")
    sample = {
        "facility_name": "TEST GENERAL HOSPITAL",
        "address": "123 MAIN ST",
        "city": "ANYTOWN",
        "state": "TX",
        "zip_code": "75001",
        "county_name": "DALLAS",
        "phone_number": "2145551234",
        "hospital_type": "Acute Care Hospitals",
        "hospital_ownership": "Government - Federal",
        "emergency_services": "Yes",
        "hospital_overall_rating": "4",
        "facility_id": "450001",
    }
    norm = normalize_cms_record(sample)
    for k, v in norm.items():
        print(f"  {k}: {v}")

    print("\nDone.")
