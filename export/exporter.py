"""
Export engine for the US Healthcare Facility Discovery Platform.
Generates CSV, XLSX, and JSON outputs from the facilities database.
"""

import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EXPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")

DEFAULT_FIELDS = [
    "facility_name",
    "facility_type",
    "specialties",
    "address_1",
    "city",
    "state",
    "zip",
    "phone_primary",
    "website_url",
    "website_domain",
    "entity_confidence",
    "website_confidence",
    "status",
    "last_verified_at",
    "source_ids",
]


def _ensure_exports_dir():
    """Create the exports directory if it does not exist."""
    os.makedirs(EXPORTS_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Data retrieval
# ---------------------------------------------------------------------------

def get_export_data(filters=None, fields=None):
    """
    Query the facilities table (left-joined with organizations) and return a
    list of dicts ready for export.

    Supported filter keys:
        state          -- two-letter state code
        city           -- city name (case-insensitive)
        facility_type  -- exact facility type string
        specialty      -- substring match in specialties column
        has_website    -- bool: True = only with website, False = only without
        min_confidence -- float: minimum entity_confidence
        source_type    -- e.g. "cms", "nppes", "serper"

    Args:
        filters: Optional dict of filter key/value pairs.
        fields:  Optional list of column names to include in output.
                 Defaults to DEFAULT_FIELDS.

    Returns:
        List of dicts, one per facility record.
    """
    if fields is None:
        fields = list(DEFAULT_FIELDS)

    # Build the SELECT columns, pulling org name when available
    select_cols = []
    for f in fields:
        if f == "organization_name":
            select_cols.append("o.official_name AS organization_name")
        else:
            select_cols.append(f"f.{f}")

    select_clause = ", ".join(select_cols)

    # Base query with LEFT JOIN on organizations
    sql = (
        f"SELECT {select_clause} "
        "FROM facilities f "
        "LEFT JOIN organizations o ON f.org_id = o.org_id"
    )

    conditions = []
    params = []

    if filters:
        if filters.get("state"):
            conditions.append("UPPER(f.state) = ?")
            params.append(filters["state"].upper().strip())

        if filters.get("city"):
            conditions.append("LOWER(f.city) = ?")
            params.append(filters["city"].lower().strip())

        if filters.get("facility_type"):
            conditions.append("f.facility_type LIKE ?")
            params.append(f"%{filters['facility_type']}%")

        if filters.get("specialty"):
            conditions.append("f.specialties LIKE ?")
            params.append(f"%{filters['specialty']}%")

        if "has_website" in filters and filters["has_website"] is not None:
            if filters["has_website"]:
                conditions.append("f.website_url IS NOT NULL AND f.website_url != ''")
            else:
                conditions.append("(f.website_url IS NULL OR f.website_url = '')")

        if filters.get("min_confidence") is not None:
            conditions.append("f.entity_confidence >= ?")
            params.append(float(filters["min_confidence"]))

        if filters.get("source_type"):
            # source_type may be in the source_ids or a dedicated column
            conditions.append("f.source_ids LIKE ?")
            params.append(f"%{filters['source_type']}%")

    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    sql += " ORDER BY f.state, f.city, f.facility_name"

    conn = get_connection()
    try:
        cursor = conn.execute(sql, params)
        rows = cursor.fetchall()
        data = [dict(row) for row in rows]
    except Exception as exc:
        print(f"[exporter] Query error: {exc}")
        data = []

    print(f"[exporter] Retrieved {len(data)} records for export")
    return data


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------

def export_csv(data, filename="export.csv", fields=None):
    """
    Write data to a CSV file.

    Args:
        data:     List of dicts to export.
        filename: Output filename (placed in EXPORTS_DIR).
        fields:   Optional list of column names. Defaults to all keys in the
                  first record.

    Returns:
        Absolute filepath of the created CSV file.
    """
    _ensure_exports_dir()
    filepath = os.path.join(EXPORTS_DIR, filename)

    if not data:
        print("[exporter] No data to export to CSV.")
        # Write an empty file with headers only
        with open(filepath, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            if fields:
                writer.writerow(fields)
        return filepath

    if fields is None:
        fields = list(data[0].keys())

    with open(filepath, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in data:
            writer.writerow(row)

    print(f"[exporter] CSV exported: {filepath} ({len(data)} rows)")
    return filepath


# ---------------------------------------------------------------------------
# XLSX export
# ---------------------------------------------------------------------------

def export_xlsx(data, filename="export.xlsx", fields=None, sheet_name="Facilities"):
    """
    Write data to an XLSX file using pandas + openpyxl.
    Includes auto-sized columns and bold header formatting.

    Args:
        data:       List of dicts.
        filename:   Output filename (placed in EXPORTS_DIR).
        fields:     Optional list of column names.
        sheet_name: Excel sheet name.

    Returns:
        Absolute filepath of the created XLSX file.
    """
    _ensure_exports_dir()
    filepath = os.path.join(EXPORTS_DIR, filename)

    try:
        import pandas as pd
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        print(f"[exporter] XLSX export requires pandas and openpyxl: {exc}")
        print("[exporter] Install with: pip install pandas openpyxl")
        return None

    if not data:
        print("[exporter] No data to export to XLSX.")
        df = pd.DataFrame(columns=fields or [])
    else:
        df = pd.DataFrame(data)
        if fields:
            # Only include requested fields that exist in the data
            available = [f for f in fields if f in df.columns]
            df = df[available]

    # Write to Excel
    with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=sheet_name)

        # Format the worksheet
        ws = writer.sheets[sheet_name]

        # Bold headers
        bold_font = Font(bold=True)
        for cell in ws[1]:
            cell.font = bold_font

        # Auto-size columns
        for col_idx, column_cells in enumerate(ws.columns, 1):
            max_length = 0
            for cell in column_cells:
                try:
                    cell_len = len(str(cell.value)) if cell.value else 0
                    if cell_len > max_length:
                        max_length = cell_len
                except Exception:
                    pass
            # Cap at 50 characters wide, minimum 10
            adjusted_width = min(max(max_length + 2, 10), 50)
            ws.column_dimensions[get_column_letter(col_idx)].width = adjusted_width

    print(f"[exporter] XLSX exported: {filepath} ({len(data)} rows)")
    return filepath


# ---------------------------------------------------------------------------
# JSON export
# ---------------------------------------------------------------------------

def export_json(data, filename="export.json"):
    """
    Write data as a formatted JSON array.

    Args:
        data:     List of dicts.
        filename: Output filename (placed in EXPORTS_DIR).

    Returns:
        Absolute filepath of the created JSON file.
    """
    _ensure_exports_dir()
    filepath = os.path.join(EXPORTS_DIR, filename)

    with open(filepath, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str, ensure_ascii=False)

    print(f"[exporter] JSON exported: {filepath} ({len(data)} records)")
    return filepath


# ---------------------------------------------------------------------------
# Multi-format export
# ---------------------------------------------------------------------------

def export_all_formats(data, base_filename="healthcare_facilities"):
    """
    Export data to CSV, XLSX, and JSON simultaneously.

    Args:
        data:          List of dicts.
        base_filename: Base name without extension.

    Returns:
        Dict with keys "csv", "xlsx", "json" mapping to file paths.
    """
    results = {}
    results["csv"] = export_csv(data, filename=f"{base_filename}.csv")
    results["xlsx"] = export_xlsx(data, filename=f"{base_filename}.xlsx")
    results["json"] = export_json(data, filename=f"{base_filename}.json")

    print(f"\n[exporter] All formats exported:")
    for fmt, path in results.items():
        if path:
            size = os.path.getsize(path)
            size_str = f"{size / 1024:.1f} KB" if size < 1048576 else f"{size / 1048576:.1f} MB"
            print(f"  {fmt.upper():5s} -> {path}  ({size_str})")
        else:
            print(f"  {fmt.upper():5s} -> FAILED")

    return results


# ---------------------------------------------------------------------------
# State-based export
# ---------------------------------------------------------------------------

def export_by_state(state, formats=None):
    """
    Export all facilities in a given state.

    Args:
        state:   Two-letter state code.
        formats: List of format strings ("csv", "xlsx", "json").
                 Defaults to ["csv"].

    Returns:
        Dict mapping format names to file paths.
    """
    if formats is None:
        formats = ["csv"]

    state = state.upper().strip()
    data = get_export_data(filters={"state": state})

    if not data:
        print(f"[exporter] No facilities found for state: {state}")
        return {}

    results = {}
    base = f"{state}_facilities"

    for fmt in formats:
        fmt = fmt.lower().strip()
        if fmt == "csv":
            results["csv"] = export_csv(data, filename=f"{base}.csv")
        elif fmt == "xlsx":
            results["xlsx"] = export_xlsx(data, filename=f"{base}.xlsx")
        elif fmt == "json":
            results["json"] = export_json(data, filename=f"{base}.json")
        else:
            print(f"[exporter] Unknown format: {fmt}")

    print(f"\n[exporter] State export for {state}: {len(data)} facilities")
    for fmt, path in results.items():
        print(f"  {fmt.upper():5s} -> {path}")

    return results


# ---------------------------------------------------------------------------
# Preset exports
# ---------------------------------------------------------------------------

EXPORT_PRESETS = {
    "hospitals_california": {
        "description": "All hospitals in California",
        "filters": {"state": "CA", "facility_type": "Hospital"},
        "filename": "hospitals_california",
    },
    "urgent_care_texas": {
        "description": "Urgent care facilities in Texas with websites",
        "filters": {"state": "TX", "facility_type": "Urgent care", "has_website": True},
        "filename": "urgent_care_texas",
    },
    "all_with_websites": {
        "description": "All facilities that have websites",
        "filters": {"has_website": True},
        "filename": "all_with_websites",
    },
    "missing_websites": {
        "description": "Facilities without websites",
        "filters": {"has_website": False},
        "filename": "missing_websites",
    },
    "high_confidence": {
        "description": "Facilities with entity confidence > 0.8",
        "filters": {"min_confidence": 0.8},
        "filename": "high_confidence_facilities",
    },
}


def export_preset(preset_name):
    """
    Run a predefined export configuration.

    Available presets:
        - "hospitals_california"  : Hospitals in CA
        - "urgent_care_texas"     : Urgent care in TX with websites
        - "all_with_websites"     : All facilities with websites
        - "missing_websites"      : Facilities missing websites
        - "high_confidence"       : Facilities with confidence > 0.8

    Args:
        preset_name: Name of the preset.

    Returns:
        Dict with export results (format -> filepath).
    """
    if preset_name not in EXPORT_PRESETS:
        available = ", ".join(EXPORT_PRESETS.keys())
        print(f"[exporter] Unknown preset: {preset_name}")
        print(f"[exporter] Available presets: {available}")
        return {}

    preset = EXPORT_PRESETS[preset_name]
    print(f"\n[exporter] Running preset: {preset_name}")
    print(f"  Description: {preset['description']}")
    print(f"  Filters: {preset['filters']}")

    data = get_export_data(filters=preset["filters"])
    return export_all_formats(data, base_filename=preset["filename"])


# ---------------------------------------------------------------------------
# Summary statistics
# ---------------------------------------------------------------------------

def get_summary_stats():
    """
    Compute and print summary statistics from the database.

    Returns:
        Dict with stat keys:
            total_records, by_state_top10, by_facility_type,
            website_coverage_pct, avg_entity_confidence, avg_website_confidence
    """
    conn = get_connection()
    stats = {}

    try:
        # Total records
        row = conn.execute("SELECT COUNT(*) FROM facilities").fetchone()
        stats["total_records"] = row[0] if row else 0

        # By state (top 10)
        rows = conn.execute("""
            SELECT state, COUNT(*) AS cnt
            FROM facilities
            WHERE state IS NOT NULL AND state != ''
            GROUP BY state
            ORDER BY cnt DESC
            LIMIT 10
        """).fetchall()
        stats["by_state_top10"] = {r["state"]: r["cnt"] for r in rows}

        # By facility type
        rows = conn.execute("""
            SELECT facility_type, COUNT(*) AS cnt
            FROM facilities
            WHERE facility_type IS NOT NULL AND facility_type != ''
            GROUP BY facility_type
            ORDER BY cnt DESC
        """).fetchall()
        stats["by_facility_type"] = {r["facility_type"]: r["cnt"] for r in rows}

        # Website coverage
        with_website = conn.execute("""
            SELECT COUNT(*) FROM facilities
            WHERE website_url IS NOT NULL AND website_url != ''
        """).fetchone()[0]

        total = stats["total_records"]
        stats["with_website"] = with_website
        stats["without_website"] = total - with_website
        stats["website_coverage_pct"] = round(
            (with_website / total * 100) if total > 0 else 0, 1
        )

        # Average confidence scores
        row = conn.execute("""
            SELECT
                AVG(entity_confidence) AS avg_ec,
                AVG(website_confidence) AS avg_wc
            FROM facilities
        """).fetchone()
        stats["avg_entity_confidence"] = round(row["avg_ec"] or 0, 3)
        stats["avg_website_confidence"] = round(row["avg_wc"] or 0, 3)

        # By source (from source_ids column)
        rows = conn.execute("""
            SELECT source_ids, COUNT(*) AS cnt
            FROM facilities
            WHERE source_ids IS NOT NULL AND source_ids != ''
            GROUP BY source_ids
            ORDER BY cnt DESC
            LIMIT 10
        """).fetchall()
        stats["by_source_top10"] = {r["source_ids"]: r["cnt"] for r in rows}

    except Exception as exc:
        print(f"[exporter] Error computing stats: {exc}")

    # Print formatted summary
    _print_summary(stats)

    return stats


def _print_summary(stats):
    """Print a nicely formatted summary to stdout."""
    print("")
    print("=" * 56)
    print("  DATABASE SUMMARY")
    print("=" * 56)
    print(f"  Total facilities:        {stats.get('total_records', 0):,}")
    print(f"  With website:            {stats.get('with_website', 0):,}")
    print(f"  Without website:         {stats.get('without_website', 0):,}")
    print(f"  Website coverage:        {stats.get('website_coverage_pct', 0):.1f}%")
    print(f"  Avg entity confidence:   {stats.get('avg_entity_confidence', 0):.3f}")
    print(f"  Avg website confidence:  {stats.get('avg_website_confidence', 0):.3f}")

    print("\n  Top States:")
    for state, count in stats.get("by_state_top10", {}).items():
        print(f"    {state:4s}  {count:>8,}")

    print("\n  Facility Types:")
    for ftype, count in stats.get("by_facility_type", {}).items():
        label = ftype if ftype else "(unknown)"
        print(f"    {label:30s}  {count:>8,}")

    print("=" * 56)


# ---------------------------------------------------------------------------
# CLI self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("Export Module -- Self-Test")
    print("=" * 60)

    # Show summary stats
    get_summary_stats()

    # Try a small export
    data = get_export_data(filters=None, fields=DEFAULT_FIELDS)
    if data:
        print(f"\nSample record: {data[0]}")
        paths = export_all_formats(data[:100], base_filename="test_export")
        print(f"\nExport paths: {paths}")
    else:
        print("\nNo data in database. Run the pipeline first.")

    print("\nDone.")
