"""
NPPES / NPI Registry connector.
Queries the free NPI Registry API (v2.1) for healthcare organization records.
"""

import requests
import time
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

NPPES_API_URL = "https://npiregistry.cms.hhs.gov/api/"

MAX_RETRIES = 3
RATE_LIMIT_DELAY = 1.0  # seconds between calls
NPPES_MAX_LIMIT = 200   # API hard cap per request


def _request_with_retry(url, params=None):
    """GET request with exponential-backoff retry."""
    last_exception = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(url, params=params, timeout=60)
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 429:
                wait = 2 ** attempt
                print(f"[nppes] Rate limited (429). Retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
                time.sleep(wait)
                continue
            else:
                print(f"[nppes] HTTP {resp.status_code}: {resp.text[:300]}")
                resp.raise_for_status()
        except requests.exceptions.RequestException as exc:
            last_exception = exc
            wait = 2 ** attempt
            print(f"[nppes] Request error: {exc}. Retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
            time.sleep(wait)

    print(f"[nppes] All {MAX_RETRIES} retries exhausted.")
    if last_exception:
        raise last_exception
    return {}


def normalize_nppes_record(raw_result):
    """
    Map NPPES fields to our standard schema.

    NPPES structure:
        basic.organization_name -> name
        addresses[0] -> mailing address
        addresses[1] -> practice location (preferred)
        taxonomies[0].desc -> specialty

    Args:
        raw_result: Single result dict from NPPES API.

    Returns:
        Normalized dict with standard field names.
    """
    basic = raw_result.get("basic", {})
    addresses = raw_result.get("addresses", [])
    taxonomies = raw_result.get("taxonomies", [])

    # Prefer practice location (index 1); fall back to mailing (index 0)
    practice_addr = {}
    mailing_addr = {}
    for addr in addresses:
        purpose = addr.get("address_purpose", "").upper()
        if purpose == "LOCATION" or purpose == "PRACTICE":
            practice_addr = addr
        elif purpose == "MAILING":
            mailing_addr = addr

    # If we didn't match by purpose, fall back to positional
    if not practice_addr and len(addresses) > 1:
        practice_addr = addresses[1]
    if not practice_addr and len(addresses) > 0:
        practice_addr = addresses[0]
    if not mailing_addr and len(addresses) > 0:
        mailing_addr = addresses[0]

    addr = practice_addr or mailing_addr

    # Taxonomy
    primary_taxonomy = {}
    for t in taxonomies:
        if t.get("primary", False):
            primary_taxonomy = t
            break
    if not primary_taxonomy and taxonomies:
        primary_taxonomy = taxonomies[0]

    return {
        "name": basic.get("organization_name", basic.get("name", "")),
        "other_name": basic.get("other_organization_name", ""),
        "address_1": addr.get("address_1", ""),
        "address_2": addr.get("address_2", ""),
        "city": addr.get("city", ""),
        "state": addr.get("state", ""),
        "zip": addr.get("postal_code", ""),
        "phone": addr.get("telephone_number", ""),
        "fax": addr.get("fax_number", ""),
        "npi": str(raw_result.get("number", "")),
        "specialty": primary_taxonomy.get("desc", ""),
        "taxonomy_code": primary_taxonomy.get("code", ""),
        "enumeration_date": basic.get("enumeration_date", ""),
        "last_updated": basic.get("last_updated", ""),
        "status": basic.get("status", ""),
        "source_type": "nppes",
    }


def search_npi(organization_name=None, city=None, state=None,
               taxonomy_description=None, limit=200, skip=0):
    """
    Search the NPI Registry for organizations.

    Args:
        organization_name: Full or partial org name.
        city: City name.
        state: Two-letter state code.
        taxonomy_description: E.g. "Hospital", "Nursing Facility".
        limit: Max results (capped at 200 by the API).
        skip: Number of records to skip (for pagination).

    Returns:
        List of normalized dicts.
    """
    params = {
        "version": "2.1",
        "enumeration_type": "NPI-2",  # organizations only
        "limit": min(limit, NPPES_MAX_LIMIT),
    }
    if skip > 0:
        params["skip"] = skip
    if organization_name:
        params["organization_name"] = organization_name
    if city:
        params["city"] = city
    if state:
        params["state"] = state.upper()
    if taxonomy_description:
        params["taxonomy_description"] = taxonomy_description

    desc_parts = [f"{k}={v}" for k, v in params.items() if k not in ("version", "enumeration_type")]
    print(f"[nppes] search_npi: {', '.join(desc_parts)}")

    data = _request_with_retry(NPPES_API_URL, params=params)

    result_count = data.get("result_count", 0)
    results_raw = data.get("results", [])

    if result_count == 0 or not results_raw:
        print(f"[nppes] No results found.")
        return []

    normalized = [normalize_nppes_record(r) for r in results_raw]
    print(f"[nppes] Returned {len(normalized)} records (result_count={result_count})")
    time.sleep(RATE_LIMIT_DELAY)
    return normalized


def fetch_providers_by_state(state, taxonomy_description=None):
    """
    Fetch organization-type NPI records for a state, handling pagination.

    The NPPES API requires at least a name or taxonomy along with state.
    When no taxonomy is given, we iterate through common healthcare
    taxonomies to get broad coverage.

    Args:
        state: Two-letter state code.
        taxonomy_description: Optional taxonomy filter. If None, searches
                             multiple common taxonomies automatically.

    Returns:
        List of all normalized records for the state.
    """
    state = state.upper().strip()

    # If a specific taxonomy is requested, just search that
    if taxonomy_description:
        return _fetch_state_taxonomy(state, taxonomy_description)

    # Otherwise search across common healthcare organization taxonomies
    COMMON_TAXONOMIES = [
        "Hospital",
        "Clinic/Center",
        "Nursing Facility",
        "Home Health",
        "Hospice",
        "Ambulatory",
        "Pharmacy",
        "Laboratory",
        "Radiology",
        "Rehabilitation",
    ]

    print(f"[nppes] Fetching providers for {state} across {len(COMMON_TAXONOMIES)} taxonomies...")

    all_records = []
    seen_npis = set()

    for tax in COMMON_TAXONOMIES:
        batch = _fetch_state_taxonomy(state, tax)
        new_count = 0
        for rec in batch:
            npi = rec.get("npi", "")
            if npi and npi not in seen_npis:
                seen_npis.add(npi)
                all_records.append(rec)
                new_count += 1
        if new_count > 0:
            print(f"  {tax}: {new_count} new ({len(batch)} total)")

    # Also try a wildcard name search to catch anything missed
    try:
        wildcard_batch = search_npi(
            organization_name="*",
            state=state,
            limit=NPPES_MAX_LIMIT,
            skip=0,
        )
        for rec in wildcard_batch:
            npi = rec.get("npi", "")
            if npi and npi not in seen_npis:
                seen_npis.add(npi)
                all_records.append(rec)
    except Exception:
        pass  # Wildcard may not be supported

    print(f"[nppes] State {state}: {len(all_records)} unique provider records")
    return all_records


def _fetch_state_taxonomy(state, taxonomy_description):
    """Fetch all records for a state + taxonomy, handling pagination."""
    all_records = []
    skip = 0

    while True:
        batch = search_npi(
            state=state,
            taxonomy_description=taxonomy_description,
            limit=NPPES_MAX_LIMIT,
            skip=skip,
        )

        if not batch:
            break

        all_records.extend(batch)

        if len(batch) < NPPES_MAX_LIMIT:
            break

        skip += NPPES_MAX_LIMIT
        time.sleep(RATE_LIMIT_DELAY)

    return all_records


def batch_fetch_by_state(states, taxonomy=None, delay=1.0):
    """
    Iterate through multiple states, fetching NPI providers for each.

    Args:
        states: List of two-letter state codes.
        taxonomy: Optional taxonomy description filter.
        delay: Seconds to wait between state fetches.

    Returns:
        Accumulated list of all provider dicts.
    """
    all_results = []
    total = len(states)

    print(f"[nppes] batch_fetch_by_state: {total} states"
          + (f" (taxonomy={taxonomy})" if taxonomy else ""))

    for idx, state in enumerate(states, 1):
        print(f"[nppes] [{idx}/{total}] Fetching state: {state}")
        try:
            records = fetch_providers_by_state(state, taxonomy_description=taxonomy)
            all_results.extend(records)
            print(f"[nppes] Running total: {len(all_results)} records")
        except Exception as exc:
            print(f"[nppes] Error fetching state {state}: {exc}")
        time.sleep(delay)

    print(f"[nppes] batch_fetch_by_state complete: {len(all_results)} total records across {total} states")
    return all_results


# ---------------------------------------------------------------------------
# Quick self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("NPPES Connector — Self-Test")
    print("=" * 60)

    # Test 1: Basic org search
    print("\n--- Test 1: Search for hospitals in TX ---")
    results = search_npi(state="TX", taxonomy_description="Hospital", limit=5)
    for r in results[:5]:
        print(f"  NPI {r['npi']} | {r['name']} | {r['city']}, {r['state']} | {r['specialty']}")

    # Test 2: Search by name
    print("\n--- Test 2: Search by organization name ---")
    results2 = search_npi(organization_name="Memorial", state="TX", limit=5)
    for r in results2[:5]:
        print(f"  NPI {r['npi']} | {r['name']} | {r['city']}, {r['state']}")

    # Test 3: Normalize a sample record
    print("\n--- Test 3: normalize_nppes_record ---")
    sample = {
        "number": 1234567890,
        "basic": {
            "organization_name": "TEST HEALTH SYSTEM",
            "other_organization_name": "THS",
            "enumeration_date": "2005-06-01",
            "last_updated": "2024-01-15",
            "status": "A",
        },
        "addresses": [
            {
                "address_purpose": "MAILING",
                "address_1": "PO BOX 100",
                "city": "DALLAS",
                "state": "TX",
                "postal_code": "752010100",
                "telephone_number": "2145551111",
            },
            {
                "address_purpose": "LOCATION",
                "address_1": "456 OAK AVE",
                "city": "DALLAS",
                "state": "TX",
                "postal_code": "752020200",
                "telephone_number": "2145552222",
            },
        ],
        "taxonomies": [
            {
                "code": "282N00000X",
                "desc": "General Acute Care Hospital",
                "primary": True,
            }
        ],
    }
    norm = normalize_nppes_record(sample)
    for k, v in norm.items():
        print(f"  {k}: {v}")

    # Test 4: Fetch a small state
    print("\n--- Test 4: Fetch providers for WY (small state, hospital taxonomy) ---")
    wy = fetch_providers_by_state("WY", taxonomy_description="Hospital")
    print(f"  Total WY hospital providers: {len(wy)}")
    for r in wy[:3]:
        print(f"  NPI {r['npi']} | {r['name']} | {r['city']}, {r['state']}")

    print("\nDone.")
