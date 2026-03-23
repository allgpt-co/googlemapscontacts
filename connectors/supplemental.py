"""Supplemental data sources — government datasets, specialty directories."""
import sys, os, requests, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, insert_facility, find_facility_by_name_and_address
from taxonomy.provider_types import classify_facility_type, normalize_facility_name
from utils.helpers import normalize_phone

GOVERNMENT_DATASETS = {
    "dialysis": {
        "name": "Dialysis Facilities",
        "url": "https://data.cms.gov/provider-data/api/1/datastore/query/23ew-n7w9/0",
        "type": "json",
    },
    "hospice": {
        "name": "Hospice Providers",
        "url": "https://data.cms.gov/provider-data/api/1/datastore/query/252m-zfp9/0",
        "type": "json",
    },
    "home_health": {
        "name": "Home Health Agencies",
        "url": "https://data.cms.gov/provider-data/api/1/datastore/query/6jpm-sxkc/0",
        "type": "json",
    },
    "nursing_homes": {
        "name": "Nursing Homes",
        "url": "https://data.cms.gov/provider-data/api/1/datastore/query/4pq5-n9py/0",
        "type": "json",
    },
}


def _normalize_record(raw, dataset_key):
    """Normalize a record from any CMS dataset — handles varying field names."""
    def _get(keys, default=""):
        for k in (keys if isinstance(keys, list) else [keys]):
            v = raw.get(k)
            if v is not None and v != "":
                return str(v).strip()
        return default

    # CMS datasets use wildly different field names
    name = _get([
        "facility_name", "provider_name", "provider_name_text", "name",
        "agency_name", "provider_name_legal_business_name",
    ])
    return {
        "name": name,
        "address_1": _get([
            "address_line_1", "address", "provider_address",
            "address_line_1_text",
        ]),
        "city": _get([
            "citytown", "city", "city_town", "provider_city",
            "city_text",
        ]),
        "state": _get([
            "state", "state_code", "provider_state",
            "state_text",
        ]),
        "zip": _get([
            "zip_code", "zip", "provider_zip_code",
            "zip_text",
        ]),
        "phone": _get([
            "phone_number", "telephone_number", "phone",
            "provider_phone_number", "phone_text",
        ]),
        "facility_type": dataset_key,
        "source_type": f"supplemental_{dataset_key}",
    }

def fetch_government_dataset(dataset_key, limit=500, offset=0):
    ds = GOVERNMENT_DATASETS.get(dataset_key)
    if not ds:
        return []
    try:
        resp = requests.get(ds["url"], params={"limit": limit, "offset": offset}, timeout=60)
        if resp.status_code != 200:
            print(f"[supplemental] HTTP {resp.status_code} for {dataset_key}")
            return []
        data = resp.json()
        results = data.get("results", data.get("data", data if isinstance(data, list) else []))
        return [_normalize_record(r, dataset_key) for r in results]
    except Exception as e:
        print(f"[supplemental] Error fetching {dataset_key}: {e}")
        return []

def import_government_dataset(dataset_key, states=None, progress_callback=None):
    """Import a government dataset. If states is provided, only import facilities in those states.
    progress_callback(fetched, new, dataset_name) is called after each batch for UI updates."""
    # Normalize state filter to uppercase set
    state_filter = None
    if states:
        state_filter = {s.strip().upper() for s in states}
        print(f"[supplemental] Filtering {dataset_key} to states: {', '.join(sorted(state_filter))}")

    ds_name = GOVERNMENT_DATASETS.get(dataset_key, {}).get("name", dataset_key)
    stats = {"dataset": dataset_key, "total_fetched": 0, "new_facilities": 0, "duplicates": 0, "skipped_state": 0, "errors": 0}
    offset = 0
    while True:
        batch = fetch_government_dataset(dataset_key, limit=500, offset=offset)
        if not batch:
            break
        stats["total_fetched"] += len(batch)
        if progress_callback:
            progress_callback(stats["total_fetched"], stats["new_facilities"], ds_name)
        for rec in batch:
            try:
                name = rec.get("name", "")
                if not name:
                    continue

                # Skip if state doesn't match filter
                rec_state = (rec.get("state", "") or "").strip().upper()
                if state_filter and rec_state not in state_filter:
                    stats["skipped_state"] += 1
                    continue

                norm_name = normalize_facility_name(name)
                existing = find_facility_by_name_and_address(norm_name, rec.get("city", ""), rec.get("state", ""))
                if existing:
                    stats["duplicates"] += 1
                    continue
                ftype, _, _ = classify_facility_type(name)
                phone = normalize_phone(rec.get("phone", "")) if rec.get("phone") else None
                insert_facility({
                    "facility_name": norm_name or name, "normalized_name": (norm_name or "").lower(),
                    "facility_type": ftype, "address_1": rec.get("address_1", ""),
                    "city": rec.get("city", ""), "state": rec.get("state", ""),
                    "zip": rec.get("zip", ""), "phone_primary": phone, "status": "active",
                })
                stats["new_facilities"] += 1
            except Exception as e:
                stats["errors"] += 1
        if len(batch) < 500:
            break
        offset += 500
        time.sleep(1)
    print(f"[supplemental] {dataset_key}: new={stats['new_facilities']}, fetched={stats['total_fetched']}, skipped_state={stats['skipped_state']}")
    return stats

def import_all_government_datasets(states=None):
    """Import all government datasets. If states provided, only import facilities in those states."""
    results = {}
    for key in GOVERNMENT_DATASETS:
        print(f"[supplemental] Importing {GOVERNMENT_DATASETS[key]['name']}...")
        results[key] = import_government_dataset(key, states=states)
    return results

def get_supplemental_stats():
    from database import get_connection
    conn = get_connection()
    stats = {}
    for key in GOVERNMENT_DATASETS:
        count = conn.execute("SELECT COUNT(*) FROM source_records WHERE source_type = ?", (f"supplemental_{key}",)).fetchone()[0]
        stats[key] = count
    return stats

if __name__ == "__main__":
    print("Available datasets:", list(GOVERNMENT_DATASETS.keys()))
    for key in GOVERNMENT_DATASETS:
        batch = fetch_government_dataset(key, limit=3)
        print(f"  {key}: {len(batch)} records")
        for r in batch[:1]:
            print(f"    {r['name'][:40]} | {r['city']}, {r['state']}")
