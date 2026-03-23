"""
Grid-based geo discovery engine.

Divides each state into lat/lng grid cells and systematically searches
for healthcare facilities in each cell. Urban areas get finer grids.
Tracks coverage in the geo_cells table to identify gaps.
"""

import sys
import os
import time
import math
import json
import traceback
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from connectors.serper_connector import discover_facilities_in_area
from database import (get_connection, insert_facility, insert_source_record,
                       insert_discovery_job, update_job_status, find_facility_by_name_and_address)
from taxonomy.provider_types import classify_facility_type, normalize_facility_name
from utils.helpers import normalize_phone, normalize_domain


# =============================================================================
# State bounding boxes: (south_lat, north_lat, west_lng, east_lng)
# =============================================================================

US_STATE_BOUNDS = {
    "AL": (30.22, 35.01, -88.47, -84.89),
    "AK": (51.21, 71.39, -179.15, -129.98),
    "AZ": (31.33, 37.00, -114.81, -109.04),
    "AR": (33.00, 36.50, -94.62, -89.64),
    "CA": (32.53, 42.01, -124.48, -114.13),
    "CO": (36.99, 41.00, -109.06, -102.04),
    "CT": (40.95, 42.05, -73.73, -71.79),
    "DE": (38.45, 39.84, -75.79, -75.05),
    "DC": (38.79, 38.99, -77.12, -76.91),
    "FL": (24.40, 31.00, -87.63, -79.97),
    "GA": (30.36, 35.00, -85.61, -80.84),
    "HI": (18.91, 22.24, -160.25, -154.81),
    "ID": (41.99, 49.00, -117.24, -111.04),
    "IL": (36.97, 42.51, -91.51, -87.02),
    "IN": (37.77, 41.76, -88.10, -84.78),
    "IA": (40.38, 43.50, -96.64, -90.14),
    "KS": (36.99, 40.00, -102.05, -94.59),
    "KY": (36.50, 39.15, -89.57, -81.96),
    "LA": (28.93, 33.02, -94.04, -88.82),
    "ME": (43.06, 47.46, -71.08, -66.95),
    "MD": (37.91, 39.72, -79.49, -75.05),
    "MA": (41.24, 42.89, -73.51, -69.93),
    "MI": (41.70, 48.26, -90.42, -82.12),
    "MN": (43.50, 49.38, -97.24, -89.49),
    "MS": (30.17, 34.99, -91.66, -88.10),
    "MO": (35.99, 40.61, -95.77, -89.10),
    "MT": (44.36, 49.00, -116.05, -104.04),
    "NE": (39.99, 43.00, -104.05, -95.31),
    "NV": (35.00, 42.00, -120.01, -114.04),
    "NH": (42.70, 45.31, -72.56, -70.70),
    "NJ": (38.93, 41.36, -75.56, -73.89),
    "NM": (31.33, 37.00, -109.05, -103.00),
    "NY": (40.50, 45.02, -79.76, -71.86),
    "NC": (33.84, 36.59, -84.32, -75.46),
    "ND": (45.94, 49.00, -104.05, -96.55),
    "OH": (38.40, 41.98, -84.82, -80.52),
    "OK": (33.62, 37.00, -103.00, -94.43),
    "OR": (41.99, 46.29, -124.57, -116.46),
    "PA": (39.72, 42.27, -80.52, -74.69),
    "RI": (41.15, 42.02, -71.86, -71.12),
    "SC": (32.03, 35.22, -83.35, -78.54),
    "SD": (42.48, 45.95, -104.06, -96.44),
    "TN": (34.98, 36.68, -90.31, -81.65),
    "TX": (25.84, 36.50, -106.65, -93.51),
    "UT": (36.99, 42.00, -114.05, -109.04),
    "VT": (42.73, 45.02, -73.44, -71.46),
    "VA": (36.54, 39.47, -83.68, -75.24),
    "WA": (45.54, 49.00, -124.85, -116.92),
    "WV": (37.20, 40.64, -82.64, -77.72),
    "WI": (42.49, 47.08, -92.89, -86.25),
    "WY": (40.99, 45.01, -111.06, -104.05),
}

# =============================================================================
# Urban areas needing finer grid cells: {name: (center_lat, center_lng, radius_deg)}
# =============================================================================

URBAN_AREAS = {
    "New York": (40.71, -74.01, 0.5),
    "Los Angeles": (34.05, -118.24, 0.5),
    "Chicago": (41.88, -87.63, 0.4),
    "Houston": (29.76, -95.37, 0.4),
    "Phoenix": (33.45, -112.07, 0.35),
    "Philadelphia": (39.95, -75.17, 0.3),
    "San Antonio": (29.42, -98.49, 0.3),
    "San Diego": (32.72, -117.16, 0.3),
    "Dallas": (32.78, -96.80, 0.4),
    "San Jose": (37.34, -121.89, 0.25),
    "Austin": (30.27, -97.74, 0.3),
    "Jacksonville": (30.33, -81.66, 0.3),
    "Fort Worth": (32.76, -97.33, 0.25),
    "Columbus": (39.96, -82.99, 0.25),
    "Charlotte": (35.23, -80.84, 0.25),
    "Indianapolis": (39.77, -86.16, 0.25),
    "San Francisco": (37.77, -122.42, 0.2),
    "Seattle": (47.61, -122.33, 0.25),
    "Denver": (39.74, -104.99, 0.3),
    "Washington DC": (38.91, -77.04, 0.3),
    "Nashville": (36.16, -86.78, 0.25),
    "Oklahoma City": (35.47, -97.52, 0.25),
    "El Paso": (31.76, -106.44, 0.25),
    "Boston": (42.36, -71.06, 0.25),
    "Portland": (45.52, -122.68, 0.2),
    "Las Vegas": (36.17, -115.14, 0.3),
    "Memphis": (35.15, -90.05, 0.2),
    "Louisville": (38.25, -85.76, 0.2),
    "Baltimore": (39.29, -76.61, 0.2),
    "Milwaukee": (43.04, -87.91, 0.2),
    "Atlanta": (33.75, -84.39, 0.35),
    "Miami": (25.76, -80.19, 0.3),
    "Tampa": (27.95, -82.46, 0.25),
    "Detroit": (42.33, -83.05, 0.3),
    "Minneapolis": (44.98, -93.27, 0.25),
}

# =============================================================================
# Healthcare categories for grid discovery
# =============================================================================

GRID_CATEGORIES = [
    "hospital",
    "medical clinic",
    "urgent care",
    "nursing home",
    "dialysis center",
    "surgery center",
    "rehabilitation center",
    "community health center",
    "imaging center",
]


# =============================================================================
# Table creation helper
# =============================================================================

def _ensure_geo_cells_table():
    """Create the geo_cells table if it doesn't exist."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS geo_cells (
            cell_id INTEGER PRIMARY KEY AUTOINCREMENT,
            state TEXT,
            lat_min REAL,
            lat_max REAL,
            lng_min REAL,
            lng_max REAL,
            population_density REAL,
            categories_searched TEXT,
            results_count INTEGER DEFAULT 0,
            last_searched_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_geo_cells_state ON geo_cells(state)")
    conn.commit()


# =============================================================================
# Grid generation
# =============================================================================

def _is_in_urban_area(lat, lng):
    """Check if a point falls within any defined urban area."""
    for name, (ulat, ulng, radius) in URBAN_AREAS.items():
        if abs(lat - ulat) <= radius and abs(lng - ulng) <= radius:
            return True, name
    return False, None


def generate_grid_cells(state, cell_size=0.5, urban_cell_size=0.1):
    """
    Generate lat/lng grid cells for a given state.

    Args:
        state: Two-letter state code.
        cell_size: Size of regular grid cells in degrees.
        urban_cell_size: Size of cells in urban areas.

    Returns:
        List of cell dicts with keys:
            state, lat_min, lat_max, lng_min, lng_max, is_urban, urban_name
    """
    state = state.upper()
    if state not in US_STATE_BOUNDS:
        print(f"[GridDiscovery] Unknown state: {state}")
        return []

    south, north, west, east = US_STATE_BOUNDS[state]
    cells = []
    seen = set()

    # First pass: generate coarse grid
    lat = south
    while lat < north:
        lng = west
        while lng < east:
            cell_lat_max = min(lat + cell_size, north)
            cell_lng_max = min(lng + cell_size, east)
            center_lat = (lat + cell_lat_max) / 2
            center_lng = (lng + cell_lng_max) / 2

            is_urban, urban_name = _is_in_urban_area(center_lat, center_lng)

            if is_urban:
                # Subdivide into finer cells
                sub_lat = lat
                while sub_lat < cell_lat_max:
                    sub_lng = lng
                    while sub_lng < cell_lng_max:
                        sub_lat_max = min(sub_lat + urban_cell_size, cell_lat_max)
                        sub_lng_max = min(sub_lng + urban_cell_size, cell_lng_max)
                        key = (round(sub_lat, 4), round(sub_lng, 4),
                               round(sub_lat_max, 4), round(sub_lng_max, 4))
                        if key not in seen:
                            seen.add(key)
                            cells.append({
                                "state": state,
                                "lat_min": round(sub_lat, 4),
                                "lat_max": round(sub_lat_max, 4),
                                "lng_min": round(sub_lng, 4),
                                "lng_max": round(sub_lng_max, 4),
                                "is_urban": True,
                                "urban_name": urban_name,
                            })
                        sub_lng += urban_cell_size
                    sub_lat += urban_cell_size
            else:
                key = (round(lat, 4), round(lng, 4),
                       round(cell_lat_max, 4), round(cell_lng_max, 4))
                if key not in seen:
                    seen.add(key)
                    cells.append({
                        "state": state,
                        "lat_min": round(lat, 4),
                        "lat_max": round(cell_lat_max, 4),
                        "lng_min": round(lng, 4),
                        "lng_max": round(cell_lng_max, 4),
                        "is_urban": False,
                        "urban_name": None,
                    })
            lng += cell_size
        lat += cell_size

    print(f"[GridDiscovery] Generated {len(cells)} cells for {state} "
          f"(cell_size={cell_size}, urban_cell_size={urban_cell_size})")
    return cells


# =============================================================================
# Grid-based discovery
# =============================================================================

def _normalize_and_insert(result, state, category):
    """Normalize a raw Serper result and insert if not duplicate."""
    name = result.get("name", "") or result.get("title", "")
    if not name:
        return None, "no_name"

    raw_address = result.get("address", "")
    phone = result.get("phone", "")
    website = result.get("website", "") or result.get("link", "")
    lat = result.get("lat") or result.get("latitude")
    lng = result.get("lng") or result.get("longitude")
    categories = result.get("categories", "")
    if isinstance(categories, list):
        categories = ", ".join(categories)

    normalized_name = normalize_facility_name(name)
    ftype, _, confidence = classify_facility_type(name, [category, categories] if categories else [category])
    normalized_phone_val = normalize_phone(phone) if phone else None
    website_domain = normalize_domain(website) if website else None

    # Parse city from address if available
    city = ""
    if raw_address:
        parts = [p.strip() for p in raw_address.split(",")]
        if len(parts) >= 2:
            city = parts[-2] if len(parts) >= 3 else parts[0]

    # Check for duplicate
    existing = find_facility_by_name_and_address(
        normalized_name or name, city or "unknown", state
    )
    if existing:
        return existing.get("location_id"), "duplicate"

    facility_data = {
        "facility_name": name,
        "normalized_name": normalized_name,
        "facility_type": ftype,
        "specialties": categories if isinstance(categories, str) else "",
        "address_1": raw_address,
        "city": city,
        "state": state,
        "lat": lat,
        "lng": lng,
        "phone_primary": normalized_phone_val,
        "website_url": website,
        "website_domain": website_domain,
        "entity_confidence": confidence,
        "status": "active",
    }

    location_id = insert_facility(facility_data)

    # Insert source record
    source_data = {
        "source_type": "serper_grid",
        "raw_name": name,
        "raw_address": raw_address,
        "raw_phone": phone,
        "raw_website": website,
        "raw_categories": categories,
        "raw_payload_json": json.dumps(result),
        "query_used": f"grid:{category}",
        "geo_region": state,
        "matched_location_id": location_id,
    }
    insert_source_record(source_data)

    return location_id, "new"


def run_grid_discovery(states=None, categories=None, cell_size=0.5, delay=1.0):
    """
    Run grid-based discovery across states.

    For each cell+category combination, searches for facilities using Serper,
    deduplicates, inserts new records, and tracks coverage in geo_cells.

    Args:
        states: List of state codes. None = all 50 + DC.
        categories: Healthcare categories. None = GRID_CATEGORIES.
        cell_size: Grid cell size in degrees.
        delay: Seconds between API calls.

    Returns:
        Dict with discovery stats.
    """
    _ensure_geo_cells_table()

    if states is None:
        states = list(US_STATE_BOUNDS.keys())
    if categories is None:
        categories = list(GRID_CATEGORIES)

    stats = {
        "total_cells": 0,
        "total_searches": 0,
        "total_results": 0,
        "new_facilities": 0,
        "duplicates_skipped": 0,
        "errors": 0,
        "states_processed": 0,
    }

    for state in states:
        state = state.upper()
        cells = generate_grid_cells(state, cell_size=cell_size)
        stats["total_cells"] += len(cells)

        print(f"[GridDiscovery] Processing {state}: {len(cells)} cells x {len(categories)} categories")

        for cell_idx, cell in enumerate(cells):
            center_lat = (cell["lat_min"] + cell["lat_max"]) / 2
            center_lng = (cell["lng_min"] + cell["lng_max"]) / 2
            cell_results_total = 0
            categories_searched = []

            for category in categories:
                try:
                    # Create a discovery job
                    job_data = {
                        "state": state,
                        "category": category,
                        "query": f"grid:{category}@{center_lat:.2f},{center_lng:.2f}",
                        "status": "running",
                    }
                    job_id = insert_discovery_job(job_data)

                    # Call Serper with coordinate-based search
                    location_str = f"{center_lat:.2f},{center_lng:.2f}"
                    results = discover_facilities_in_area(category, location_str, state)

                    if results is None:
                        results = []

                    stats["total_searches"] += 1
                    stats["total_results"] += len(results)
                    cell_results_total += len(results)

                    for result in results:
                        try:
                            loc_id, status = _normalize_and_insert(result, state, category)
                            if status == "new":
                                stats["new_facilities"] += 1
                            elif status == "duplicate":
                                stats["duplicates_skipped"] += 1
                        except Exception as e:
                            print(f"  [ERROR] Processing result: {e}")
                            stats["errors"] += 1

                    categories_searched.append(category)
                    update_job_status(job_id, "completed", results_count=len(results))

                except Exception as e:
                    print(f"  [ERROR] Grid search failed for {category} at "
                          f"{center_lat:.2f},{center_lng:.2f}: {e}")
                    traceback.print_exc()
                    stats["errors"] += 1
                    if 'job_id' in locals() and job_id:
                        update_job_status(job_id, "failed", error_message=str(e))

                if delay > 0:
                    time.sleep(delay)

            # Record cell in geo_cells table
            conn = get_connection()
            conn.execute("""
                INSERT INTO geo_cells (state, lat_min, lat_max, lng_min, lng_max,
                                       categories_searched, results_count, last_searched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (state, cell["lat_min"], cell["lat_max"], cell["lng_min"], cell["lng_max"],
                  json.dumps(categories_searched), cell_results_total,
                  datetime.utcnow().isoformat()))
            conn.commit()

            if (cell_idx + 1) % 10 == 0:
                print(f"  [{state}] Processed {cell_idx + 1}/{len(cells)} cells, "
                      f"new={stats['new_facilities']}, dupes={stats['duplicates_skipped']}")

        stats["states_processed"] += 1
        print(f"[GridDiscovery] Completed {state}: new={stats['new_facilities']}")

    print(f"\n[GridDiscovery] Grid discovery complete:")
    print(f"  Cells searched: {stats['total_cells']}")
    print(f"  API calls:      {stats['total_searches']}")
    print(f"  Results:        {stats['total_results']}")
    print(f"  New facilities: {stats['new_facilities']}")
    print(f"  Duplicates:     {stats['duplicates_skipped']}")
    print(f"  Errors:         {stats['errors']}")

    return stats


# =============================================================================
# Coverage gap analysis
# =============================================================================

def get_coverage_gaps(state=None):
    """
    Identify grid cells with low or zero results that may need additional searching.

    Args:
        state: Optional state filter. None = all states.

    Returns:
        List of cell dicts with low results (< 5).
    """
    _ensure_geo_cells_table()
    conn = get_connection()

    if state:
        rows = conn.execute(
            "SELECT * FROM geo_cells WHERE state = ? AND results_count < 5 "
            "ORDER BY results_count ASC",
            (state.upper(),)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM geo_cells WHERE results_count < 5 "
            "ORDER BY results_count ASC"
        ).fetchall()

    gaps = []
    for row in rows:
        gaps.append({
            "cell_id": row["cell_id"],
            "state": row["state"],
            "lat_min": row["lat_min"],
            "lat_max": row["lat_max"],
            "lng_min": row["lng_min"],
            "lng_max": row["lng_max"],
            "results_count": row["results_count"],
            "categories_searched": row["categories_searched"],
            "last_searched_at": row["last_searched_at"],
        })

    print(f"[GridDiscovery] Found {len(gaps)} coverage gaps"
          + (f" for {state}" if state else ""))
    return gaps


def get_grid_stats():
    """
    Return summary statistics for grid discovery.

    Returns:
        Dict with cell counts, coverage stats, and per-state breakdowns.
    """
    _ensure_geo_cells_table()
    conn = get_connection()

    total_cells = conn.execute("SELECT COUNT(*) FROM geo_cells").fetchone()[0]
    searched_cells = conn.execute(
        "SELECT COUNT(*) FROM geo_cells WHERE last_searched_at IS NOT NULL"
    ).fetchone()[0]
    empty_cells = conn.execute(
        "SELECT COUNT(*) FROM geo_cells WHERE results_count = 0"
    ).fetchone()[0]
    low_cells = conn.execute(
        "SELECT COUNT(*) FROM geo_cells WHERE results_count BETWEEN 1 AND 4"
    ).fetchone()[0]
    total_results = conn.execute(
        "SELECT COALESCE(SUM(results_count), 0) FROM geo_cells"
    ).fetchone()[0]

    # Per-state breakdown
    state_rows = conn.execute(
        "SELECT state, COUNT(*) as cells, SUM(results_count) as results "
        "FROM geo_cells GROUP BY state ORDER BY state"
    ).fetchall()
    by_state = {}
    for row in state_rows:
        by_state[row["state"]] = {
            "cells": row["cells"],
            "results": row["results"] or 0,
        }

    return {
        "total_cells": total_cells,
        "searched_cells": searched_cells,
        "empty_cells": empty_cells,
        "low_result_cells": low_cells,
        "total_results": total_results,
        "avg_results_per_cell": round(total_results / max(total_cells, 1), 1),
        "by_state": by_state,
    }


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    from database import init_db
    init_db()
    _ensure_geo_cells_table()

    print("=" * 60)
    print("Grid Discovery Engine - Self Test")
    print("=" * 60)

    # Test grid generation
    print("\n--- Test: Generate grid cells for Rhode Island (small state) ---")
    cells = generate_grid_cells("RI", cell_size=0.5, urban_cell_size=0.1)
    print(f"  Total cells: {len(cells)}")
    for c in cells[:5]:
        print(f"  lat=[{c['lat_min']:.2f}, {c['lat_max']:.2f}] "
              f"lng=[{c['lng_min']:.2f}, {c['lng_max']:.2f}] "
              f"urban={c['is_urban']}")

    # Test for a state with urban areas
    print("\n--- Test: Generate grid cells for New York ---")
    ny_cells = generate_grid_cells("NY", cell_size=0.5, urban_cell_size=0.1)
    urban_count = sum(1 for c in ny_cells if c["is_urban"])
    print(f"  Total cells: {len(ny_cells)}, Urban: {urban_count}, Rural: {len(ny_cells) - urban_count}")

    # Show grid stats
    print("\n--- Grid stats ---")
    gstats = get_grid_stats()
    print(f"  {json.dumps(gstats, indent=2)}")

    # Show coverage gaps
    print("\n--- Coverage gaps ---")
    gaps = get_coverage_gaps()
    print(f"  {len(gaps)} gaps found")

    print("\nDone.")
