"""
Recrawl scheduler engine.

Manages the recrawl queue by classifying facilities into priority tiers,
scheduling next crawl dates, and tracking crawl success/failure.
"""

import sys
import os
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility


# =============================================================================
# Recrawl policies: (max_days_between_crawls, default_priority)
# =============================================================================

RECRAWL_POLICIES = {
    # High-value, frequently changing facilities
    "hospital": {"days": 14, "priority": 1, "label": "Critical - hospitals change frequently"},
    "urgent_care": {"days": 14, "priority": 1, "label": "Critical - hours/availability change often"},
    "emergency_room": {"days": 14, "priority": 1, "label": "Critical - ER info must be current"},

    # Moderate change frequency
    "clinic": {"days": 30, "priority": 2, "label": "Standard - clinics change moderately"},
    "primary_care": {"days": 30, "priority": 2, "label": "Standard - PCP info changes moderately"},
    "specialist": {"days": 30, "priority": 2, "label": "Standard - specialty clinics"},
    "surgery_center": {"days": 30, "priority": 2, "label": "Standard - ASCs"},
    "imaging_center": {"days": 30, "priority": 2, "label": "Standard - imaging centers"},

    # Lower change frequency
    "nursing_home": {"days": 60, "priority": 3, "label": "Low - SNFs change infrequently"},
    "rehab_facility": {"days": 60, "priority": 3, "label": "Low - rehab facilities"},
    "dialysis_center": {"days": 60, "priority": 3, "label": "Low - dialysis centers"},
    "community_health_center": {"days": 45, "priority": 3, "label": "Low - FQHCs"},
    "dental": {"days": 60, "priority": 3, "label": "Low - dental offices"},
    "chiropractic": {"days": 90, "priority": 4, "label": "Minimal - chiropractors"},
    "physical_therapy": {"days": 60, "priority": 3, "label": "Low - PT clinics"},

    # Catch-all
    "unknown": {"days": 45, "priority": 3, "label": "Default policy for unknown types"},
}

# Priority escalation thresholds
FAILURE_ESCALATION_THRESHOLD = 3  # After N failures, deprioritize
STALE_DAYS_THRESHOLD = 90  # After N days without crawl, escalate priority


# =============================================================================
# Ensure columns exist
# =============================================================================

def _ensure_scheduler_columns():
    """
    Ensure the facilities table has the columns needed for scheduling:
    next_crawl_at, crawl_priority, crawl_failures.
    These may already exist per the schema spec.
    """
    conn = get_connection()
    existing = set()
    for row in conn.execute("PRAGMA table_info(facilities)").fetchall():
        existing.add(row[1])

    columns_to_add = {
        "next_crawl_at": "TIMESTAMP",
        "crawl_priority": "INTEGER DEFAULT 3",
        "crawl_failures": "INTEGER DEFAULT 0",
        "org_website": "TEXT",
        "website_type": "TEXT",
    }

    for col, col_type in columns_to_add.items():
        if col not in existing:
            try:
                conn.execute(f"ALTER TABLE facilities ADD COLUMN {col} {col_type}")
                conn.commit()
                print(f"[Scheduler] Added column: {col}")
            except Exception:
                pass  # Column might already exist in another thread


# =============================================================================
# Classification
# =============================================================================

def classify_recrawl_priority(facility):
    """
    Determine the recrawl priority and interval for a facility.

    Args:
        facility: Dict-like facility record.

    Returns:
        Tuple of (priority: int, days: int, reason: str)
            priority: 1 (highest) to 5 (lowest)
            days: number of days until next crawl
            reason: human-readable explanation
    """
    ftype = (facility.get("facility_type") or "unknown").lower().strip()
    website_url = facility.get("website_url") or ""
    website_confidence = facility.get("website_confidence") or 0.0
    crawl_failures = facility.get("crawl_failures") or 0
    last_verified = facility.get("last_verified_at")

    # Base policy from facility type
    # Map common facility_type values to policy keys
    type_mapping = {
        "hospital": "hospital",
        "general acute care": "hospital",
        "specialty hospital": "hospital",
        "children's": "hospital",
        "rehabilitation": "rehab_facility",
        "psychiatric": "hospital",
        "critical access": "hospital",
        "clinic": "clinic",
        "primary care": "primary_care",
        "multispecialty": "clinic",
        "single specialty": "specialist",
        "urgent care": "urgent_care",
        "fqhc": "community_health_center",
        "asc": "surgery_center",
        "imaging center": "imaging_center",
        "infusion center": "clinic",
        "dialysis center": "dialysis_center",
    }

    policy_key = type_mapping.get(ftype, ftype)
    if policy_key not in RECRAWL_POLICIES:
        policy_key = "unknown"

    policy = RECRAWL_POLICIES[policy_key]
    priority = policy["priority"]
    days = policy["days"]
    reason = policy["label"]

    # Adjustments

    # 1. No website -> lower priority (can't crawl)
    if not website_url:
        priority = max(priority, 4)
        days = max(days, 90)
        reason += " | no website"

    # 2. Low website confidence -> lower priority
    if website_confidence > 0 and website_confidence < 0.5:
        priority = min(priority + 1, 5)
        days = int(days * 1.5)
        reason += " | low website confidence"

    # 3. Many crawl failures -> deprioritize
    if crawl_failures >= FAILURE_ESCALATION_THRESHOLD:
        priority = min(priority + 2, 5)
        days = int(days * 2)
        reason += f" | {crawl_failures} failures"

    # 4. Very stale data -> escalate priority
    if last_verified:
        try:
            last_dt = datetime.fromisoformat(str(last_verified))
            stale_days = (datetime.utcnow() - last_dt).days
            if stale_days > STALE_DAYS_THRESHOLD:
                priority = max(priority - 1, 1)
                days = max(int(days * 0.5), 7)
                reason += f" | stale ({stale_days}d)"
        except (ValueError, TypeError):
            pass

    return priority, days, reason


# =============================================================================
# Scheduling
# =============================================================================

def schedule_recrawls():
    """
    Schedule or reschedule all facilities for recrawling based on their type
    and current state.

    Returns:
        Dict with scheduling stats.
    """
    _ensure_scheduler_columns()
    conn = get_connection()

    rows = conn.execute(
        "SELECT location_id, facility_type, website_url, website_confidence, "
        "crawl_failures, last_verified_at, next_crawl_at, crawl_priority "
        "FROM facilities WHERE status = 'active'"
    ).fetchall()

    stats = {
        "total_facilities": len(rows),
        "scheduled": 0,
        "rescheduled": 0,
        "skipped_no_website": 0,
        "by_priority": {1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
    }

    now = datetime.utcnow()

    for row in rows:
        facility = dict(row)
        priority, days, reason = classify_recrawl_priority(facility)

        website_url = facility.get("website_url") or ""
        if not website_url:
            stats["skipped_no_website"] += 1

        # Calculate next_crawl_at
        last_verified = facility.get("last_verified_at")
        if last_verified:
            try:
                base_date = datetime.fromisoformat(str(last_verified))
            except (ValueError, TypeError):
                base_date = now
        else:
            base_date = now

        next_crawl = base_date + timedelta(days=days)
        # Don't schedule in the past
        if next_crawl < now:
            next_crawl = now + timedelta(hours=priority)  # stagger by priority

        current_next = facility.get("next_crawl_at")
        current_priority = facility.get("crawl_priority")

        update_data = {
            "next_crawl_at": next_crawl.isoformat(),
            "crawl_priority": priority,
        }

        if current_next is None:
            stats["scheduled"] += 1
        else:
            stats["rescheduled"] += 1

        update_facility(row["location_id"], update_data)
        stats["by_priority"][priority] = stats["by_priority"].get(priority, 0) + 1

    print(f"[Scheduler] Scheduling complete:")
    print(f"  Total: {stats['total_facilities']}")
    print(f"  Scheduled: {stats['scheduled']}")
    print(f"  Rescheduled: {stats['rescheduled']}")
    print(f"  No website: {stats['skipped_no_website']}")
    print(f"  Priority distribution: {stats['by_priority']}")

    return stats


def get_recrawl_queue(batch_size=200):
    """
    Get the next batch of facilities due for recrawling, ordered by priority
    and next_crawl_at.

    Args:
        batch_size: Maximum number of facilities to return.

    Returns:
        List of facility dicts ready for crawling.
    """
    _ensure_scheduler_columns()
    conn = get_connection()
    now = datetime.utcnow().isoformat()

    rows = conn.execute(
        "SELECT location_id, facility_name, website_url, website_domain, "
        "state, city, facility_type, crawl_priority, next_crawl_at, "
        "crawl_failures, last_verified_at "
        "FROM facilities "
        "WHERE status = 'active' "
        "AND website_url IS NOT NULL AND website_url != '' "
        "AND (next_crawl_at IS NULL OR next_crawl_at <= ?) "
        "ORDER BY crawl_priority ASC, next_crawl_at ASC "
        "LIMIT ?",
        (now, batch_size)
    ).fetchall()

    queue = [dict(row) for row in rows]
    print(f"[Scheduler] Recrawl queue: {len(queue)} facilities ready (batch_size={batch_size})")
    return queue


# =============================================================================
# Crawl tracking
# =============================================================================

def mark_crawl_success(location_id):
    """
    Mark a successful crawl for a facility. Resets failure count,
    updates last_verified_at, and schedules next crawl.

    Args:
        location_id: Facility location_id.
    """
    _ensure_scheduler_columns()
    conn = get_connection()
    now = datetime.utcnow()

    # Get current facility info for rescheduling
    row = conn.execute(
        "SELECT facility_type, website_url, website_confidence FROM facilities "
        "WHERE location_id = ?",
        (location_id,)
    ).fetchone()

    update_data = {
        "last_verified_at": now.isoformat(),
        "crawl_failures": 0,
    }

    if row:
        facility = dict(row)
        facility["crawl_failures"] = 0
        facility["last_verified_at"] = now.isoformat()
        priority, days, _ = classify_recrawl_priority(facility)
        update_data["next_crawl_at"] = (now + timedelta(days=days)).isoformat()
        update_data["crawl_priority"] = priority

    update_facility(location_id, update_data)


def mark_crawl_failure(location_id):
    """
    Mark a failed crawl for a facility. Increments failure count and
    adjusts next crawl timing with backoff.

    Args:
        location_id: Facility location_id.
    """
    _ensure_scheduler_columns()
    conn = get_connection()
    now = datetime.utcnow()

    row = conn.execute(
        "SELECT crawl_failures, facility_type, website_url, website_confidence "
        "FROM facilities WHERE location_id = ?",
        (location_id,)
    ).fetchone()

    current_failures = (row["crawl_failures"] or 0) if row else 0
    new_failures = current_failures + 1

    # Exponential backoff: double the delay with each failure, cap at 180 days
    backoff_days = min(7 * (2 ** current_failures), 180)

    update_data = {
        "crawl_failures": new_failures,
        "next_crawl_at": (now + timedelta(days=backoff_days)).isoformat(),
    }

    # Deprioritize after many failures
    if new_failures >= FAILURE_ESCALATION_THRESHOLD:
        update_data["crawl_priority"] = 5

    update_facility(location_id, update_data)
    print(f"[Scheduler] Crawl failure #{new_failures} for location_id={location_id}, "
          f"next retry in {backoff_days} days")


# =============================================================================
# Summary
# =============================================================================

def get_schedule_summary():
    """
    Return a summary of the current recrawl schedule state.

    Returns:
        Dict with queue sizes, priority breakdown, overdue counts, etc.
    """
    _ensure_scheduler_columns()
    conn = get_connection()
    now = datetime.utcnow().isoformat()

    total_active = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE status = 'active'"
    ).fetchone()[0]

    with_website = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status = 'active' AND website_url IS NOT NULL AND website_url != ''"
    ).fetchone()[0]

    scheduled = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status = 'active' AND next_crawl_at IS NOT NULL"
    ).fetchone()[0]

    overdue = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status = 'active' AND next_crawl_at IS NOT NULL AND next_crawl_at <= ?",
        (now,)
    ).fetchone()[0]

    # By priority
    priority_rows = conn.execute(
        "SELECT crawl_priority, COUNT(*) as cnt FROM facilities "
        "WHERE status = 'active' AND crawl_priority IS NOT NULL "
        "GROUP BY crawl_priority ORDER BY crawl_priority"
    ).fetchall()
    by_priority = {row["crawl_priority"]: row["cnt"] for row in priority_rows}

    # Failure distribution
    failure_rows = conn.execute(
        "SELECT "
        "SUM(CASE WHEN crawl_failures = 0 OR crawl_failures IS NULL THEN 1 ELSE 0 END) as none, "
        "SUM(CASE WHEN crawl_failures BETWEEN 1 AND 2 THEN 1 ELSE 0 END) as low, "
        "SUM(CASE WHEN crawl_failures BETWEEN 3 AND 5 THEN 1 ELSE 0 END) as medium, "
        "SUM(CASE WHEN crawl_failures > 5 THEN 1 ELSE 0 END) as high "
        "FROM facilities WHERE status = 'active'"
    ).fetchone()

    # Upcoming crawls (next 7 days)
    week_from_now = (datetime.utcnow() + timedelta(days=7)).isoformat()
    upcoming = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status = 'active' AND next_crawl_at IS NOT NULL "
        "AND next_crawl_at > ? AND next_crawl_at <= ?",
        (now, week_from_now)
    ).fetchone()[0]

    # Recently verified (last 7 days)
    week_ago = (datetime.utcnow() - timedelta(days=7)).isoformat()
    recently_verified = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status = 'active' AND last_verified_at IS NOT NULL AND last_verified_at >= ?",
        (week_ago,)
    ).fetchone()[0]

    return {
        "total_active_facilities": total_active,
        "with_website": with_website,
        "scheduled_for_crawl": scheduled,
        "not_scheduled": total_active - scheduled,
        "overdue_for_crawl": overdue,
        "upcoming_7_days": upcoming,
        "recently_verified_7_days": recently_verified,
        "by_priority": by_priority,
        "failure_distribution": {
            "no_failures": failure_rows["none"] or 0,
            "low_failures_1_2": failure_rows["low"] or 0,
            "medium_failures_3_5": failure_rows["medium"] or 0,
            "high_failures_6_plus": failure_rows["high"] or 0,
        },
    }


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    from database import init_db
    init_db()
    _ensure_scheduler_columns()

    print("=" * 60)
    print("Recrawl Scheduler - Self Test")
    print("=" * 60)

    # Test priority classification
    print("\n--- Test: Priority classification ---")
    test_facilities = [
        {"facility_type": "Hospital", "website_url": "https://hospital.com",
         "website_confidence": 0.9, "crawl_failures": 0, "last_verified_at": None},
        {"facility_type": "Clinic", "website_url": "https://clinic.com",
         "website_confidence": 0.7, "crawl_failures": 0, "last_verified_at": None},
        {"facility_type": "Urgent care", "website_url": "",
         "website_confidence": 0.0, "crawl_failures": 0, "last_verified_at": None},
        {"facility_type": "Unknown", "website_url": "https://unknown.com",
         "website_confidence": 0.3, "crawl_failures": 5, "last_verified_at": None},
        {"facility_type": "Hospital", "website_url": "https://stale.com",
         "website_confidence": 0.8, "crawl_failures": 0,
         "last_verified_at": (datetime.utcnow() - timedelta(days=120)).isoformat()},
    ]
    for tf in test_facilities:
        priority, days, reason = classify_recrawl_priority(tf)
        print(f"  type={tf['facility_type']:<15} web={bool(tf['website_url']):<6} "
              f"fails={tf['crawl_failures']} -> P{priority}, {days}d | {reason}")

    # Schedule recrawls
    print("\n--- Schedule recrawls ---")
    stats = schedule_recrawls()

    # Get queue
    print("\n--- Recrawl queue (top 5) ---")
    queue = get_recrawl_queue(batch_size=5)
    for item in queue:
        print(f"  {item.get('facility_name', 'N/A')[:40]:<40} "
              f"P{item.get('crawl_priority', '?')} "
              f"next={item.get('next_crawl_at', 'N/A')}")

    # Summary
    print("\n--- Schedule summary ---")
    summary = get_schedule_summary()
    for key, value in summary.items():
        print(f"  {key}: {value}")

    print("\nDone.")
