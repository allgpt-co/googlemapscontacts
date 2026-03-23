"""
Exhaustive Discovery Engine
============================
Goal: Find EVERY healthcare facility in the US, no matter how small.

Strategy:
1. Government backbone: CMS hospitals, ASCs, dialysis, hospice, home health,
   nursing homes, FQHCs — these are MANDATORY registrations, so coverage is ~100%
2. NPPES/NPI: Every billing provider MUST have an NPI — captures solo practices
3. ZIP-code level Serper search: Search every ZIP code × category to find
   facilities that only exist on Google Maps (no government registration)
4. Synonym flooding: For each category, use 5-10 synonym variants
5. Small-town sweep: Specifically target rural ZIPs that get missed

This engine orchestrates all sources for maximum coverage.
"""

import sys
import os
import time
import json
import csv
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import (
    init_db, get_connection, insert_facility, insert_source_record,
    find_facility_by_name_and_address, insert_discovery_job, update_job_status,
    upsert_geo_cell
)
from taxonomy.provider_types import classify_facility_type, normalize_facility_name
from utils.helpers import normalize_phone, normalize_domain


# ── ALL healthcare categories (50+) ──────────────────────────────────────

EXHAUSTIVE_CATEGORIES = [
    # Hospitals
    "hospital", "medical center", "children's hospital", "psychiatric hospital",
    "rehabilitation hospital", "VA hospital", "military hospital",

    # Clinics — primary care
    "medical clinic", "family practice", "family medicine", "internal medicine",
    "primary care", "general practice", "community health center", "free clinic",
    "FQHC", "rural health clinic",

    # Urgent / emergency
    "urgent care", "walk-in clinic", "emergency room", "freestanding ER",

    # Dental
    "dental clinic", "dentist", "orthodontist", "oral surgeon",
    "pediatric dentist", "endodontist", "periodontist",

    # Vision
    "eye clinic", "ophthalmologist", "optometrist", "optometry",
    "vision center", "LASIK center",

    # Surgery / ambulatory
    "surgery center", "ambulatory surgery", "outpatient surgery",

    # Imaging / diagnostics
    "imaging center", "radiology", "MRI center", "CT scan", "ultrasound",
    "diagnostic lab", "clinical laboratory", "pathology lab",

    # Specialty — cardiology
    "cardiology clinic", "heart center", "cardiovascular",

    # Specialty — oncology
    "oncology center", "cancer center", "radiation therapy",
    "chemotherapy center",

    # Specialty — orthopedic
    "orthopedic clinic", "orthopedic surgeon", "sports medicine",
    "joint replacement center",

    # Specialty — women's health
    "OB/GYN", "obstetrics", "gynecology", "women's health clinic",
    "fertility clinic", "IVF center", "midwife", "birthing center",

    # Specialty — pediatric
    "pediatric clinic", "pediatrician", "children's clinic",

    # Specialty — mental health
    "behavioral health", "mental health clinic", "psychiatry",
    "psychologist", "counseling center", "addiction treatment",
    "substance abuse", "drug rehab", "alcohol rehab",
    "methadone clinic", "suboxone clinic",

    # Specialty — ENT
    "ENT clinic", "ear nose throat", "otolaryngology", "audiology",
    "hearing center",

    # Specialty — dermatology
    "dermatology", "dermatologist", "skin clinic",

    # Specialty — urology
    "urology clinic", "urologist",

    # Specialty — gastroenterology
    "gastroenterology", "GI clinic", "endoscopy center",

    # Specialty — neurology
    "neurology clinic", "neurologist", "neurosurgeon",

    # Specialty — pulmonology
    "pulmonology", "pulmonologist", "lung clinic", "sleep center",
    "sleep clinic",

    # Specialty — endocrinology
    "endocrinology", "diabetes clinic", "thyroid clinic",

    # Specialty — nephrology
    "nephrology", "kidney clinic",

    # Specialty — allergy
    "allergy clinic", "allergist", "immunology",

    # Specialty — rheumatology
    "rheumatology", "rheumatologist", "arthritis clinic",

    # Specialty — pain management
    "pain management", "pain clinic", "interventional pain",

    # Specialty — podiatry
    "podiatrist", "podiatry", "foot clinic", "foot doctor",

    # Physical therapy / rehab
    "physical therapy", "occupational therapy", "speech therapy",
    "rehabilitation center", "outpatient rehab",

    # Chiropractic / alternative
    "chiropractor", "chiropractic", "acupuncture", "naturopath",
    "holistic medicine",

    # Dialysis
    "dialysis center", "dialysis clinic", "hemodialysis",

    # Home health / hospice
    "home health agency", "home care", "hospice", "palliative care",

    # Long-term care
    "nursing home", "skilled nursing facility", "assisted living",
    "long term care", "memory care", "adult day care",

    # Pharmacy / infusion
    "pharmacy", "compounding pharmacy", "infusion center",
    "IV therapy",

    # Other
    "weight loss clinic", "bariatric center",
    "plastic surgery", "cosmetic surgery",
    "dermatology", "med spa",
    "occupational health", "workers comp clinic",
    "travel medicine", "vaccine clinic",
    "blood bank", "plasma center",
    "prosthetics", "orthotics",
    "medical equipment", "DME supplier",
    "ambulance service", "EMS",
]

# Deduplicate
EXHAUSTIVE_CATEGORIES = list(dict.fromkeys(EXHAUSTIVE_CATEGORIES))


# ── US ZIP codes loader ──────────────────────────────────────────────────

# We'll generate ZIPs from state/city combos or use a known list
# For real production: use a full ZIP code database
# For now: use city-level + rural area targeting

def _load_zip_codes_for_state(state):
    """
    Load ZIP codes for a state. In production, use a ZIP code database.
    For now, we generate search targets from major cities + county seats.
    """
    from engines.geo_discovery import MAJOR_CITIES
    cities = MAJOR_CITIES.get(state.upper(), [])
    return cities


# ── Government dataset keys (already have connectors) ────────────────────

GOVERNMENT_SOURCES = [
    "cms_hospitals",      # CMS Hospital Compare — ~5,400
    "asc",                # Ambulatory Surgical Centers — ~5,700
    "dialysis",           # Dialysis facilities — ~7,800
    "hospice",            # Hospice providers — ~5,500
    "home_health",        # Home Health Agencies — ~11,000
    "nursing_homes",      # Nursing Homes — ~15,000
]
# Total government backbone: ~50,000+ facilities with mandatory registration


# ── Exhaustive discovery orchestrator ────────────────────────────────────

def run_exhaustive_discovery(
    states=None,
    categories=None,
    include_government=True,
    include_nppes=True,
    include_serper=True,
    serper_delay=1.0,
    batch_categories=10,
):
    """
    Run the full exhaustive discovery pipeline.

    For a single state this will:
    - Import ALL government datasets (~50K facilities nationwide)
    - Import ALL NPPES organizations for the state
    - Run Serper searches for every city × every category

    Args:
        states: List of state codes. None = all 51.
        categories: Category list. None = all 120+ categories.
        include_government: Import CMS/ASC/dialysis/hospice/home_health/nursing
        include_nppes: Import NPPES organizations
        include_serper: Run Serper Maps+Web searches
        serper_delay: Seconds between Serper API calls
        batch_categories: How many categories to search per city
    """
    if states is None:
        from engines.geo_discovery import US_STATES
        states = list(US_STATES)
    if categories is None:
        categories = list(EXHAUSTIVE_CATEGORIES)

    stats = {
        "government": {},
        "nppes": {},
        "serper": {},
        "total_new": 0,
        "total_duplicates": 0,
        "total_errors": 0,
        "states_processed": 0,
    }

    print("=" * 70)
    print("  EXHAUSTIVE HEALTHCARE FACILITY DISCOVERY")
    print("=" * 70)
    print(f"  States:     {len(states)}")
    print(f"  Categories: {len(categories)}")
    print(f"  Sources:    Government={include_government}, NPPES={include_nppes}, Serper={include_serper}")
    print(f"  Estimated searches: {len(states)} states × ~{len(categories)} categories × ~5 cities = ~{len(states) * len(categories) * 5:,}")
    print("=" * 70)

    start_time = time.time()

    # ── Phase 1: Government backbone (one-time, nationwide) ──────────
    if include_government:
        print("\n[Phase 1] Government datasets (nationwide backbone)...")

        # CMS Hospitals
        try:
            from engines.geo_discovery import run_cms_import
            cms_stats = run_cms_import()
            stats["government"]["cms_hospitals"] = cms_stats
            stats["total_new"] += cms_stats.get("new_facilities", 0)
            print(f"  CMS Hospitals: {cms_stats.get('new_facilities', 0):,} new")
        except Exception as e:
            print(f"  CMS Hospitals: ERROR — {e}")
            stats["total_errors"] += 1

        # Supplemental government datasets
        try:
            from connectors.supplemental import import_all_government_datasets
            supp_stats = import_all_government_datasets()
            for key, s in supp_stats.items():
                stats["government"][key] = s
                stats["total_new"] += s.get("new_facilities", 0)
                print(f"  {key}: {s.get('new_facilities', 0):,} new / {s.get('total_fetched', 0):,} total")
        except Exception as e:
            print(f"  Supplemental datasets: ERROR — {e}")
            stats["total_errors"] += 1

    # ── Phase 2: NPPES/NPI (per state) ───────────────────────────────
    if include_nppes:
        print(f"\n[Phase 2] NPPES/NPI import for {len(states)} states...")
        try:
            from engines.geo_discovery import run_nppes_import
            nppes_stats = run_nppes_import(states=states)
            stats["nppes"] = nppes_stats
            stats["total_new"] += nppes_stats.get("new_facilities", 0)
            print(f"  NPPES: {nppes_stats.get('new_facilities', 0):,} new / {nppes_stats.get('total_fetched', 0):,} total")
        except Exception as e:
            print(f"  NPPES: ERROR — {e}")
            stats["total_errors"] += 1

    # ── Phase 3: Serper exhaustive search (per state × city × category) ──
    if include_serper:
        print(f"\n[Phase 3] Serper exhaustive search...")

        from connectors.serper_connector import discover_facilities_in_area

        serper_stats = {
            "total_searches": 0,
            "total_found": 0,
            "new_facilities": 0,
            "duplicates": 0,
            "errors": 0,
        }

        for state_idx, state in enumerate(states):
            cities = _load_zip_codes_for_state(state)
            print(f"\n  [{state_idx+1}/{len(states)}] {state}: {len(cities)} cities × {len(categories)} categories")

            for city in cities:
                # Search in batches of categories to manage API usage
                for cat_batch_start in range(0, len(categories), batch_categories):
                    cat_batch = categories[cat_batch_start:cat_batch_start + batch_categories]

                    for category in cat_batch:
                        try:
                            results = discover_facilities_in_area(category, city, state)
                            serper_stats["total_searches"] += 1

                            if results:
                                serper_stats["total_found"] += len(results)

                                for result in results:
                                    try:
                                        name = result.get("name", "") or result.get("title", "")
                                        if not name:
                                            continue

                                        norm_name = normalize_facility_name(name)
                                        address = result.get("address", "")
                                        phone = result.get("phone", "")
                                        website = result.get("website", "") or result.get("link", "")

                                        # Check for duplicates
                                        existing = find_facility_by_name_and_address(
                                            norm_name, city, state
                                        )
                                        if existing:
                                            serper_stats["duplicates"] += 1
                                            continue

                                        ftype, _, _ = classify_facility_type(name, [category])
                                        norm_phone = normalize_phone(phone) if phone else None
                                        domain = normalize_domain(website) if website else None

                                        loc_id = insert_facility({
                                            "facility_name": norm_name or name,
                                            "normalized_name": (norm_name or "").lower(),
                                            "facility_type": ftype,
                                            "address_1": address,
                                            "city": city,
                                            "state": state,
                                            "phone_primary": norm_phone,
                                            "website_url": website,
                                            "website_domain": domain,
                                            "lat": result.get("latitude") or result.get("lat"),
                                            "lng": result.get("longitude") or result.get("lng"),
                                            "status": "active",
                                        })

                                        insert_source_record({
                                            "matched_location_id": loc_id,
                                            "source_type": "serper_exhaustive",
                                            "raw_name": name,
                                            "raw_address": address,
                                            "raw_phone": phone,
                                            "raw_website": website,
                                            "query_used": f"{category} in {city}, {state}",
                                        })

                                        serper_stats["new_facilities"] += 1

                                    except Exception:
                                        serper_stats["errors"] += 1

                        except Exception as e:
                            serper_stats["errors"] += 1

                        time.sleep(serper_delay)

                    # Progress report every batch
                    if serper_stats["total_searches"] % 50 == 0:
                        print(f"    Searches: {serper_stats['total_searches']:,} | "
                              f"Found: {serper_stats['total_found']:,} | "
                              f"New: {serper_stats['new_facilities']:,} | "
                              f"Dupes: {serper_stats['duplicates']:,}")

            stats["states_processed"] += 1

        stats["serper"] = serper_stats
        stats["total_new"] += serper_stats["new_facilities"]
        stats["total_duplicates"] += serper_stats["duplicates"]
        stats["total_errors"] += serper_stats["errors"]

    # ── Summary ──────────────────────────────────────────────────────
    elapsed = time.time() - start_time
    elapsed_str = f"{int(elapsed//3600)}h {int((elapsed%3600)//60)}m {int(elapsed%60)}s"

    print("\n" + "=" * 70)
    print("  EXHAUSTIVE DISCOVERY COMPLETE")
    print("=" * 70)
    print(f"  Time elapsed:     {elapsed_str}")
    print(f"  States processed: {stats['states_processed']}")
    print(f"  Total new:        {stats['total_new']:,}")
    print(f"  Total duplicates: {stats['total_duplicates']:,}")
    print(f"  Total errors:     {stats['total_errors']:,}")

    if stats.get("serper"):
        print(f"  Serper searches:  {stats['serper'].get('total_searches', 0):,}")
        print(f"  Serper results:   {stats['serper'].get('total_found', 0):,}")

    # Database totals
    from database import get_stats
    db_stats = get_stats()
    print(f"\n  Database total:   {db_stats.get('total_facilities', 0):,} facilities")
    print(f"  With website:     {db_stats.get('facilities_with_website', 0):,}")
    print("=" * 70)

    return stats


def estimate_api_usage(states=None, categories=None):
    """
    Estimate how many Serper API credits this will use.
    Each search = 1 credit. Maps search = 1 credit. Web search = 1 credit.
    discover_facilities_in_area = 2 credits (1 maps + 1 web).
    """
    if states is None:
        from engines.geo_discovery import US_STATES
        states = list(US_STATES)
    if categories is None:
        categories = EXHAUSTIVE_CATEGORIES

    from engines.geo_discovery import MAJOR_CITIES
    total_cities = sum(len(MAJOR_CITIES.get(s, [s])) for s in states)
    total_searches = total_cities * len(categories)
    credits = total_searches * 2  # maps + web per search

    print(f"  States:          {len(states)}")
    print(f"  Categories:      {len(categories)}")
    print(f"  Total cities:    {total_cities}")
    print(f"  Total searches:  {total_searches:,}")
    print(f"  API credits:     ~{credits:,}")
    print(f"  Estimated time:  ~{total_searches * 2 / 60:.0f} minutes (at 1 search/sec)")
    print(f"  Estimated cost:  ~${credits * 0.001:.2f} (at $1/1000 credits)")

    return {
        "states": len(states),
        "categories": len(categories),
        "total_cities": total_cities,
        "total_searches": total_searches,
        "api_credits": credits,
        "estimated_minutes": total_searches * 2 / 60,
    }


def run_single_state_exhaustive(state, categories=None, delay=1.0):
    """
    Run exhaustive discovery for a SINGLE state.
    Good for testing or when you want to focus on one state at a time.
    """
    print(f"\n  Running exhaustive discovery for: {state}")
    return run_exhaustive_discovery(
        states=[state],
        categories=categories,
        include_government=True,
        include_nppes=True,
        include_serper=True,
        serper_delay=delay,
    )


# ── Coverage checker ─────────────────────────────────────────────────────

def check_coverage_completeness(state=None):
    """
    Check how complete our coverage is by comparing against known counts.
    """
    # Known approximate facility counts from government data
    KNOWN_COUNTS = {
        "hospitals": 5400,       # CMS-certified hospitals
        "asc": 5700,             # Ambulatory Surgery Centers
        "dialysis": 7800,        # Dialysis facilities
        "hospice": 5500,         # Hospice providers
        "home_health": 11000,    # Home Health Agencies
        "nursing_homes": 15000,  # Nursing Homes
        "fqhc": 1400,            # FQHCs
        # Total registered: ~52,000
        # Plus unregistered clinics/practices: estimated 200,000-500,000
    }

    conn = get_connection()

    if state:
        total = conn.execute("SELECT COUNT(*) FROM facilities WHERE UPPER(state) = ? AND status != 'merged'",
                             (state.upper(),)).fetchone()[0]
        with_web = conn.execute(
            "SELECT COUNT(*) FROM facilities WHERE UPPER(state) = ? AND status != 'merged' AND website_url IS NOT NULL AND website_url != ''",
            (state.upper(),)).fetchone()[0]
    else:
        total = conn.execute("SELECT COUNT(*) FROM facilities WHERE status != 'merged'").fetchone()[0]
        with_web = conn.execute(
            "SELECT COUNT(*) FROM facilities WHERE status != 'merged' AND website_url IS NOT NULL AND website_url != ''").fetchone()[0]

    # Source breakdown
    sources = {}
    for src in ["cms", "nppes", "serper", "serper_exhaustive", "supplemental_asc",
                "supplemental_dialysis", "supplemental_hospice", "supplemental_home_health",
                "supplemental_nursing_homes"]:
        count = conn.execute("SELECT COUNT(DISTINCT matched_location_id) FROM source_records WHERE source_type = ?",
                             (src,)).fetchone()[0]
        if count > 0:
            sources[src] = count

    print(f"\n  Coverage Report{' for ' + state.upper() if state else ' (Nationwide)'}:")
    print(f"  {'─' * 50}")
    print(f"  Total facilities:     {total:>10,}")
    print(f"  With website:         {with_web:>10,}")
    print(f"  Coverage:             {round(with_web/total*100,1) if total else 0:>9.1f}%")
    print(f"\n  By Source:")
    for src, count in sorted(sources.items(), key=lambda x: -x[1]):
        print(f"    {src:30s}  {count:>8,}")

    if not state:
        known_total = sum(KNOWN_COUNTS.values())
        govt_pct = min(total / known_total * 100, 100) if known_total else 0
        print(f"\n  Known government facilities: ~{known_total:,}")
        print(f"  Our coverage vs known:       {govt_pct:.1f}%")
        if total < known_total:
            print(f"  Gap:                         ~{known_total - total:,} facilities to find")

    return {"total": total, "with_website": with_web, "sources": sources}


if __name__ == "__main__":
    print("Exhaustive Discovery Engine")
    print("=" * 50)
    print(f"\nTotal categories: {len(EXHAUSTIVE_CATEGORIES)}")
    print("Sample categories:")
    for cat in EXHAUSTIVE_CATEGORIES[:10]:
        print(f"  - {cat}")
    print(f"  ... and {len(EXHAUSTIVE_CATEGORIES) - 10} more")

    print("\n--- API Usage Estimate (CA only) ---")
    estimate_api_usage(states=["CA"])

    print("\n--- API Usage Estimate (ALL states) ---")
    estimate_api_usage()
