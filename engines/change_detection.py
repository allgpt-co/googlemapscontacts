"""
Change detection engine.

Tracks changes to facility data over time, logs them in the change_log table,
detects closures, and provides a change feed for downstream consumers.
"""

import sys
import os
import json
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility


# =============================================================================
# Tracked fields (changes to these are logged)
# =============================================================================

TRACKED_FIELDS = [
    "facility_name",
    "facility_type",
    "specialties",
    "address_1",
    "address_2",
    "city",
    "state",
    "zip",
    "phone_primary",
    "website_url",
    "website_domain",
    "booking_url",
    "contact_url",
    "patient_portal_url",
    "hours_json",
    "status",
    "org_id",
    "npi_ids",
    "cms_ids",
]

# Fields that suggest closure when cleared or set to specific values
CLOSURE_INDICATORS = {
    "status": ["closed", "inactive", "permanently_closed", "defunct"],
    "phone_primary": [None, ""],
    "website_url": [None, ""],
}

# Number of consecutive crawl failures that suggest a closure
CLOSURE_FAILURE_THRESHOLD = 5


# =============================================================================
# Table creation helper
# =============================================================================

def _ensure_change_log_table():
    """Create the change_log table if it doesn't exist."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS change_log (
            change_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            field_name TEXT,
            old_value TEXT,
            new_value TEXT,
            change_source TEXT,
            detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (location_id) REFERENCES facilities(location_id)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_change_log_location ON change_log(location_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_change_log_detected ON change_log(detected_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_change_log_field ON change_log(field_name)")
    conn.commit()


# =============================================================================
# Change detection
# =============================================================================

def detect_changes(location_id, new_data):
    """
    Compare new data against the current facility record and identify changes.

    Args:
        location_id: The facility's location_id.
        new_data: Dict of field -> new_value to compare.

    Returns:
        List of change dicts, each with keys:
            field_name, old_value, new_value, is_significant
    """
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM facilities WHERE location_id = ?",
        (location_id,)
    ).fetchone()

    if not row:
        return []

    current = dict(row)
    changes = []

    for field in TRACKED_FIELDS:
        if field not in new_data:
            continue

        old_val = current.get(field)
        new_val = new_data[field]

        # Normalize for comparison
        old_str = _normalize_value(old_val)
        new_str = _normalize_value(new_val)

        if old_str != new_str:
            is_significant = _is_significant_change(field, old_val, new_val)
            changes.append({
                "field_name": field,
                "old_value": old_str,
                "new_value": new_str,
                "is_significant": is_significant,
            })

    return changes


def _normalize_value(val):
    """Normalize a value for comparison. Returns a string."""
    if val is None:
        return ""
    if isinstance(val, (dict, list)):
        return json.dumps(val, sort_keys=True)
    return str(val).strip()


def _is_significant_change(field, old_val, new_val):
    """
    Determine if a field change is significant (warrants review/notification).

    Significant changes:
    - Status changes (e.g., active -> closed)
    - Phone number changes
    - Address changes
    - Website URL changes (not just case or www prefix)
    - Name changes beyond normalization
    """
    if field == "status":
        return True
    if field == "phone_primary":
        return True
    if field in ("address_1", "city", "state", "zip"):
        return True
    if field == "website_url":
        # Check if it's just a normalization difference
        old_norm = (str(old_val or "").lower().strip()
                    .replace("https://", "").replace("http://", "")
                    .replace("www.", "").rstrip("/"))
        new_norm = (str(new_val or "").lower().strip()
                    .replace("https://", "").replace("http://", "")
                    .replace("www.", "").rstrip("/"))
        return old_norm != new_norm
    if field == "facility_name":
        return True
    if field == "hours_json":
        return True
    return False


# =============================================================================
# Change application
# =============================================================================

def apply_changes(location_id, new_data, source="recrawl"):
    """
    Detect changes, log them, and apply the updates to the facility record.

    Args:
        location_id: The facility's location_id.
        new_data: Dict of field -> new_value.
        source: Source of the change (e.g., "recrawl", "cms_update", "manual").

    Returns:
        List of change dicts that were applied.
    """
    _ensure_change_log_table()

    changes = detect_changes(location_id, new_data)

    if not changes:
        return []

    conn = get_connection()
    now = datetime.utcnow().isoformat()

    # Log each change
    for change in changes:
        conn.execute(
            "INSERT INTO change_log (location_id, field_name, old_value, new_value, "
            "change_source, detected_at) VALUES (?, ?, ?, ?, ?, ?)",
            (location_id, change["field_name"], change["old_value"],
             change["new_value"], source, now)
        )

    conn.commit()

    # Apply the actual updates
    update_fields = {}
    for change in changes:
        field = change["field_name"]
        if field in new_data:
            update_fields[field] = new_data[field]

    if update_fields:
        update_facility(location_id, update_fields)

    print(f"[ChangeDetection] Applied {len(changes)} changes to location_id={location_id} "
          f"(source={source})")
    return changes


# =============================================================================
# Closure detection
# =============================================================================

def detect_closures():
    """
    Scan facilities for signs of closure:
    - Status explicitly set to closed/inactive
    - Website returning 404/gone for many consecutive crawls
    - High crawl failure count
    - Phone disconnected (detected by clearing)

    Returns:
        List of location_ids that appear to be closed.
    """
    conn = get_connection()
    closed_ids = []

    # 1. Facilities with closure-indicating status
    status_values = CLOSURE_INDICATORS.get("status", [])
    if status_values:
        placeholders = ",".join(["?" for _ in status_values if isinstance(_, str)])
        if placeholders:
            valid_statuses = [s for s in status_values if isinstance(s, str)]
            rows = conn.execute(
                f"SELECT location_id FROM facilities WHERE LOWER(status) IN ({placeholders})",
                valid_statuses
            ).fetchall()
            for row in rows:
                closed_ids.append(row["location_id"])

    # 2. High crawl failure count
    try:
        rows = conn.execute(
            "SELECT location_id FROM facilities "
            "WHERE crawl_failures >= ? AND status = 'active'",
            (CLOSURE_FAILURE_THRESHOLD,)
        ).fetchall()
        for row in rows:
            if row["location_id"] not in closed_ids:
                closed_ids.append(row["location_id"])
    except Exception:
        pass  # crawl_failures column might not exist yet

    # 3. Check change_log for phone/website going blank
    _ensure_change_log_table()
    try:
        rows = conn.execute(
            "SELECT DISTINCT location_id FROM change_log "
            "WHERE field_name IN ('phone_primary', 'website_url') "
            "AND (new_value IS NULL OR new_value = '') "
            "AND detected_at >= ?",
            ((datetime.utcnow() - timedelta(days=30)).isoformat(),)
        ).fetchall()
        for row in rows:
            if row["location_id"] not in closed_ids:
                # Only flag if both phone and website are now blank
                fac = conn.execute(
                    "SELECT phone_primary, website_url FROM facilities WHERE location_id = ?",
                    (row["location_id"],)
                ).fetchone()
                if fac:
                    phone = fac["phone_primary"] or ""
                    website = fac["website_url"] or ""
                    if not phone and not website:
                        closed_ids.append(row["location_id"])
    except Exception:
        pass

    print(f"[ChangeDetection] Detected {len(closed_ids)} potentially closed facilities")
    return closed_ids


# =============================================================================
# Change summary and feed
# =============================================================================

def get_change_summary(since_date=None, state=None):
    """
    Summarize changes over a time period.

    Args:
        since_date: ISO date string. Defaults to last 7 days.
        state: Optional state filter.

    Returns:
        Dict with change counts by field, by source, and totals.
    """
    _ensure_change_log_table()
    conn = get_connection()

    if since_date is None:
        since_date = (datetime.utcnow() - timedelta(days=7)).isoformat()

    # Build query
    base_query = (
        "SELECT cl.* FROM change_log cl "
        "JOIN facilities f ON f.location_id = cl.location_id "
        "WHERE cl.detected_at >= ?"
    )
    params = [since_date]

    if state:
        base_query += " AND UPPER(f.state) = ?"
        params.append(state.upper())

    rows = conn.execute(base_query, params).fetchall()

    # Aggregate
    by_field = {}
    by_source = {}
    significant_count = 0
    total = len(rows)

    for row in rows:
        field = row["field_name"]
        source = row["change_source"] or "unknown"

        by_field[field] = by_field.get(field, 0) + 1
        by_source[source] = by_source.get(source, 0) + 1

        # Check significance
        if _is_significant_change(field, row["old_value"], row["new_value"]):
            significant_count += 1

    # Unique facilities changed
    unique_facilities = conn.execute(
        "SELECT COUNT(DISTINCT cl.location_id) FROM change_log cl "
        "JOIN facilities f ON f.location_id = cl.location_id "
        "WHERE cl.detected_at >= ?" + (" AND UPPER(f.state) = ?" if state else ""),
        params
    ).fetchone()[0]

    return {
        "since": since_date,
        "state_filter": state,
        "total_changes": total,
        "significant_changes": significant_count,
        "unique_facilities_changed": unique_facilities,
        "changes_by_field": by_field,
        "changes_by_source": by_source,
    }


def get_change_feed(since_date, state=None, facility_type=None, limit=1000):
    """
    Get a chronological feed of changes for downstream consumers.

    Args:
        since_date: ISO date string for the start of the feed.
        state: Optional state filter.
        facility_type: Optional facility type filter.
        limit: Maximum number of changes to return.

    Returns:
        List of change dicts with facility context.
    """
    _ensure_change_log_table()
    conn = get_connection()

    query = (
        "SELECT cl.change_id, cl.location_id, cl.field_name, cl.old_value, "
        "cl.new_value, cl.change_source, cl.detected_at, "
        "f.facility_name, f.city, f.state, f.facility_type "
        "FROM change_log cl "
        "JOIN facilities f ON f.location_id = cl.location_id "
        "WHERE cl.detected_at >= ?"
    )
    params = [since_date]

    if state:
        query += " AND UPPER(f.state) = ?"
        params.append(state.upper())

    if facility_type:
        query += " AND f.facility_type = ?"
        params.append(facility_type)

    query += " ORDER BY cl.detected_at DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(query, params).fetchall()

    feed = []
    for row in rows:
        feed.append({
            "change_id": row["change_id"],
            "location_id": row["location_id"],
            "facility_name": row["facility_name"],
            "city": row["city"],
            "state": row["state"],
            "facility_type": row["facility_type"],
            "field_name": row["field_name"],
            "old_value": row["old_value"],
            "new_value": row["new_value"],
            "change_source": row["change_source"],
            "detected_at": row["detected_at"],
        })

    return feed


# =============================================================================
# History for a single facility
# =============================================================================

def get_facility_history(location_id, limit=100):
    """
    Get the full change history for a single facility.

    Args:
        location_id: Facility location_id.
        limit: Maximum changes to return.

    Returns:
        List of change dicts ordered by time descending.
    """
    _ensure_change_log_table()
    conn = get_connection()

    rows = conn.execute(
        "SELECT * FROM change_log WHERE location_id = ? ORDER BY detected_at DESC LIMIT ?",
        (location_id, limit)
    ).fetchall()

    return [dict(row) for row in rows]


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    from database import init_db
    init_db()
    _ensure_change_log_table()

    print("=" * 60)
    print("Change Detection Engine - Self Test")
    print("=" * 60)

    # Test change detection with a mock facility
    print("\n--- Test: Change detection ---")
    conn = get_connection()

    # Check if there are any facilities to test with
    row = conn.execute("SELECT location_id FROM facilities LIMIT 1").fetchone()
    if row:
        location_id = row["location_id"]
        fac = conn.execute(
            "SELECT * FROM facilities WHERE location_id = ?",
            (location_id,)
        ).fetchone()
        fac_dict = dict(fac)

        # Simulate a change
        test_new_data = {
            "phone_primary": "+1555TESTNUM",
            "website_url": "https://new-website-example.com",
        }
        changes = detect_changes(location_id, test_new_data)
        print(f"  Detected {len(changes)} changes for location_id={location_id}:")
        for c in changes:
            print(f"    {c['field_name']}: {c['old_value']!r} -> {c['new_value']!r} "
                  f"(significant={c['is_significant']})")

        # Don't actually apply test changes
        print("  (Changes not applied - test mode)")
    else:
        print("  No facilities in database to test with.")

    # Test closure detection
    print("\n--- Test: Closure detection ---")
    closures = detect_closures()
    print(f"  Found {len(closures)} potentially closed facilities")

    # Test change summary
    print("\n--- Test: Change summary (last 30 days) ---")
    summary = get_change_summary(
        since_date=(datetime.utcnow() - timedelta(days=30)).isoformat()
    )
    for key, value in summary.items():
        print(f"  {key}: {value}")

    # Test change feed
    print("\n--- Test: Change feed (last 7 days, limit 5) ---")
    feed = get_change_feed(
        since_date=(datetime.utcnow() - timedelta(days=7)).isoformat(),
        limit=5
    )
    print(f"  {len(feed)} changes in feed")
    for item in feed[:3]:
        print(f"    {item['facility_name']}: {item['field_name']} changed "
              f"({item['change_source']})")

    print(f"\n--- Tracked fields ({len(TRACKED_FIELDS)}) ---")
    for f in TRACKED_FIELDS:
        print(f"  - {f}")

    print("\nDone.")
