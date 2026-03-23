"""Bulk enrichment API — accept facilities, resolve, enrich, return."""
import sys, os, json, csv, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, insert_facility, get_connection, find_facility_by_name_and_address
from engines.normalization import normalize_name, normalize_phone_number, normalize_url, normalize_state, normalize_zip
from taxonomy.provider_types import classify_facility_type, normalize_facility_name
from utils.helpers import normalize_phone

def normalize_input_record(record):
    name = record.get("name", "") or record.get("facility_name", "")
    norm_name = normalize_facility_name(name) if name else ""
    ftype, _, conf = classify_facility_type(name) if name else ("Unknown", "", 0)
    phone = normalize_phone(record.get("phone", "") or record.get("phone_primary", ""))
    state = normalize_state(record.get("state", "")) if record.get("state") else ""
    return {
        "facility_name": norm_name or name, "normalized_name": (norm_name or "").lower(),
        "facility_type": ftype, "address_1": record.get("address", "") or record.get("address_1", ""),
        "city": record.get("city", ""), "state": state,
        "zip": normalize_zip(record.get("zip", "")) if record.get("zip") else "",
        "phone_primary": phone, "website_url": normalize_url(record.get("website", "")) if record.get("website") else "",
        "status": "active", "entity_confidence": conf,
    }

def enrich_single(record, resolve_web=True):
    normalized = normalize_input_record(record)
    if resolve_web and not normalized.get("website_url"):
        try:
            from connectors.serper_connector import resolve_website
            from engines.website_resolution import score_website_candidate
            candidates = resolve_website(normalized["facility_name"], normalized.get("city", ""),
                                          normalized.get("state", ""), normalized.get("phone_primary"))
            if candidates:
                best = max(candidates, key=lambda c: score_website_candidate(c, normalized))
                score = score_website_candidate(best, normalized)
                if score > 0.4:
                    normalized["website_url"] = best.get("url", "")
                    normalized["website_confidence"] = score
        except Exception:
            pass
    return normalized

def bulk_enrich(records, resolve_web=True, max_workers=1):
    results = []
    for i, rec in enumerate(records):
        results.append(enrich_single(rec, resolve_web=resolve_web))
        if resolve_web and i < len(records) - 1:
            time.sleep(1)
        if (i + 1) % 20 == 0:
            print(f"[BulkEnrich] {i + 1}/{len(records)}...")
    return results

def bulk_import_and_enrich(records, resolve_web=True):
    stats = {"total_input": len(records), "normalized": 0, "enriched": 0, "inserted": 0, "duplicates": 0, "errors": 0}
    enriched = bulk_enrich(records, resolve_web=resolve_web)
    stats["normalized"] = len(enriched)
    for rec in enriched:
        try:
            existing = find_facility_by_name_and_address(rec["facility_name"], rec.get("city", ""), rec.get("state", ""))
            if existing:
                stats["duplicates"] += 1
                continue
            insert_facility(rec)
            stats["inserted"] += 1
            if rec.get("website_url"):
                stats["enriched"] += 1
        except Exception:
            stats["errors"] += 1
    return stats

def enrich_from_csv(filepath, resolve_web=True):
    records = []
    with open(filepath, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            records.append(row)
    return bulk_import_and_enrich(records, resolve_web=resolve_web)

def enrich_from_json(filepath, resolve_web=True):
    with open(filepath, 'r', encoding='utf-8') as f:
        records = json.load(f)
    return bulk_import_and_enrich(records, resolve_web=resolve_web)

if __name__ == "__main__":
    rec = normalize_input_record({"name": "Test Clinic", "city": "Austin", "state": "Texas", "phone": "5125551234"})
    print(f"Normalized: {rec}")
