"""
Manual review queue engine.

Manages a queue of facility records that need human review due to
low confidence, data conflicts, potential duplicates, or other QA flags.
"""

import sys
import os
import json
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility, _insert_row


# =============================================================================
# Review types and their default priorities
# =============================================================================

REVIEW_TYPES = {
    "low_confidence": {
        "description": "Entity or website confidence below threshold",
        "default_priority": 3,
        "auto_detect": True,
    },
    "potential_duplicate": {
        "description": "May be a duplicate of another facility record",
        "default_priority": 2,
        "auto_detect": True,
    },
    "missing_website": {
        "description": "No website found for this facility",
        "default_priority": 4,
        "auto_detect": True,
    },
    "website_mismatch": {
        "description": "Website may not belong to this facility",
        "default_priority": 2,
        "auto_detect": True,
    },
    "data_conflict": {
        "description": "Conflicting data from multiple sources",
        "default_priority": 2,
        "auto_detect": False,
    },
    "closure_suspected": {
        "description": "Facility may be permanently closed",
        "default_priority": 1,
        "auto_detect": True,
    },
    "manual_flag": {
        "description": "Manually flagged for review",
        "default_priority": 3,
        "auto_detect": False,
    },
}

# Review status values
REVIEW_STATUSES = ["pending", "in_progress", "approved", "rejected", "deferred"]


# =============================================================================
# Table creation helper
# =============================================================================

def _ensure_review_queue_table():
    """Create the review_queue table if it doesn't exist."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS review_queue (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            review_type TEXT NOT NULL,
            priority INTEGER DEFAULT 3,
            context_json TEXT,
            status TEXT DEFAULT 'pending',
            resolved_by TEXT,
            resolution_notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at TIMESTAMP,
            FOREIGN KEY (location_id) REFERENCES facilities(location_id)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_queue_status ON review_queue(status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_queue_type ON review_queue(review_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_queue_priority ON review_queue(priority)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_queue_location ON review_queue(location_id)")
    conn.commit()


# =============================================================================
# Queue management
# =============================================================================

def queue_for_review(location_id, review_type, context=None, priority=None):
    """
    Add a facility to the review queue.

    Args:
        location_id: Facility location_id.
        review_type: One of the REVIEW_TYPES keys.
        context: Optional dict with additional context about why review is needed.
        priority: Override priority (1=highest, 5=lowest). None = use default.

    Returns:
        review_id of the created review item.
    """
    _ensure_review_queue_table()

    if review_type not in REVIEW_TYPES:
        print(f"[ReviewQueue] Warning: unknown review type '{review_type}', using 'manual_flag'")
        review_type = "manual_flag"

    if priority is None:
        priority = REVIEW_TYPES[review_type]["default_priority"]

    conn = get_connection()

    # Check for existing pending review of the same type for this facility
    existing = conn.execute(
        "SELECT review_id FROM review_queue "
        "WHERE location_id = ? AND review_type = ? AND status = 'pending'",
        (location_id, review_type)
    ).fetchone()

    if existing:
        # Update priority if higher (lower number = higher priority)
        current_priority = conn.execute(
            "SELECT priority FROM review_queue WHERE review_id = ?",
            (existing["review_id"],)
        ).fetchone()
        if current_priority and priority < current_priority["priority"]:
            conn.execute(
                "UPDATE review_queue SET priority = ?, context_json = ? WHERE review_id = ?",
                (priority, json.dumps(context) if context else None, existing["review_id"])
            )
            conn.commit()
        return existing["review_id"]

    # Insert new review item
    review_data = {
        "location_id": location_id,
        "review_type": review_type,
        "priority": priority,
        "context_json": json.dumps(context) if context else None,
        "status": "pending",
    }

    review_id = _insert_row("review_queue", review_data, "review_id")
    return review_id


def auto_populate_review_queue(min_confidence=0.5):
    """
    Automatically scan facilities and populate the review queue based on
    detection rules.

    Args:
        min_confidence: Confidence threshold below which to flag for review.

    Returns:
        Dict with stats about items added.
    """
    _ensure_review_queue_table()
    conn = get_connection()

    stats = {
        "low_confidence": 0,
        "missing_website": 0,
        "website_mismatch": 0,
        "closure_suspected": 0,
        "potential_duplicate": 0,
        "total_added": 0,
    }

    # 1. Low confidence facilities
    rows = conn.execute(
        "SELECT location_id, entity_confidence, website_confidence, facility_name "
        "FROM facilities WHERE status = 'active' "
        "AND (entity_confidence < ? OR entity_confidence IS NULL)",
        (min_confidence,)
    ).fetchall()

    for row in rows:
        context = {
            "entity_confidence": row["entity_confidence"],
            "website_confidence": row["website_confidence"],
            "reason": "Entity confidence below threshold",
        }
        queue_for_review(row["location_id"], "low_confidence", context=context)
        stats["low_confidence"] += 1

    # 2. Missing website
    rows = conn.execute(
        "SELECT location_id, facility_name FROM facilities "
        "WHERE status = 'active' "
        "AND (website_url IS NULL OR website_url = '')"
    ).fetchall()

    for row in rows:
        context = {"reason": "No website URL found"}
        queue_for_review(row["location_id"], "missing_website", context=context)
        stats["missing_website"] += 1

    # 3. Low website confidence (potential mismatch)
    rows = conn.execute(
        "SELECT location_id, facility_name, website_url, website_confidence "
        "FROM facilities WHERE status = 'active' "
        "AND website_url IS NOT NULL AND website_url != '' "
        "AND website_confidence IS NOT NULL AND website_confidence < ? "
        "AND website_confidence > 0",
        (min_confidence,)
    ).fetchall()

    for row in rows:
        context = {
            "website_url": row["website_url"],
            "website_confidence": row["website_confidence"],
            "reason": "Website confidence below threshold - may not be correct site",
        }
        queue_for_review(row["location_id"], "website_mismatch", context=context)
        stats["website_mismatch"] += 1

    # 4. Potential closures (high crawl failure count)
    try:
        rows = conn.execute(
            "SELECT location_id, facility_name, crawl_failures "
            "FROM facilities WHERE status = 'active' AND crawl_failures >= 5"
        ).fetchall()

        for row in rows:
            context = {
                "crawl_failures": row["crawl_failures"],
                "reason": "Multiple consecutive crawl failures suggest possible closure",
            }
            queue_for_review(row["location_id"], "closure_suspected", context=context,
                           priority=1)
            stats["closure_suspected"] += 1
    except Exception:
        pass  # crawl_failures column might not exist

    # 5. Potential duplicates (same phone number, different records)
    rows = conn.execute(
        "SELECT phone_primary, COUNT(*) as cnt "
        "FROM facilities "
        "WHERE status = 'active' "
        "AND phone_primary IS NOT NULL AND phone_primary != '' "
        "GROUP BY phone_primary HAVING cnt > 1"
    ).fetchall()

    for row in rows:
        phone = row["phone_primary"]
        dup_rows = conn.execute(
            "SELECT location_id FROM facilities "
            "WHERE phone_primary = ? AND status = 'active'",
            (phone,)
        ).fetchall()
        for dr in dup_rows:
            context = {
                "phone": phone,
                "duplicate_count": row["cnt"],
                "reason": f"Phone number shared by {row['cnt']} facilities",
            }
            queue_for_review(dr["location_id"], "potential_duplicate", context=context)
            stats["potential_duplicate"] += 1

    stats["total_added"] = sum(v for k, v in stats.items() if k != "total_added")

    print(f"[ReviewQueue] Auto-populated review queue:")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    return stats


# =============================================================================
# Review resolution
# =============================================================================

def review_item(review_id, action, notes=None, updated_data=None):
    """
    Resolve a review item.

    Args:
        review_id: The review_id to resolve.
        action: Resolution action - one of "approved", "rejected", "deferred".
        notes: Optional resolution notes.
        updated_data: Optional dict of facility field updates to apply.

    Returns:
        True if successful, False otherwise.
    """
    _ensure_review_queue_table()
    conn = get_connection()

    if action not in ("approved", "rejected", "deferred"):
        print(f"[ReviewQueue] Invalid action: {action}")
        return False

    row = conn.execute(
        "SELECT * FROM review_queue WHERE review_id = ?",
        (review_id,)
    ).fetchone()

    if not row:
        print(f"[ReviewQueue] Review item {review_id} not found")
        return False

    if row["status"] not in ("pending", "in_progress"):
        print(f"[ReviewQueue] Review item {review_id} already resolved (status={row['status']})")
        return False

    now = datetime.utcnow().isoformat()

    conn.execute(
        "UPDATE review_queue SET status = ?, resolution_notes = ?, "
        "resolved_by = 'manual', resolved_at = ? WHERE review_id = ?",
        (action, notes, now, review_id)
    )
    conn.commit()

    # Apply facility updates if provided and action is approved
    if action == "approved" and updated_data and row["location_id"]:
        update_facility(row["location_id"], updated_data)
        print(f"[ReviewQueue] Applied {len(updated_data)} field updates to "
              f"location_id={row['location_id']}")

    # Special handling for closure approval
    if action == "approved" and row["review_type"] == "closure_suspected":
        if row["location_id"]:
            update_facility(row["location_id"], {"status": "closed"})
            print(f"[ReviewQueue] Marked location_id={row['location_id']} as closed")

    # Special handling for duplicate rejection (merge)
    if action == "approved" and row["review_type"] == "potential_duplicate":
        if row["location_id"]:
            update_facility(row["location_id"], {"status": "merged"})
            print(f"[ReviewQueue] Marked location_id={row['location_id']} as merged")

    print(f"[ReviewQueue] Resolved review_id={review_id}: {action}")
    return True


# =============================================================================
# Stats
# =============================================================================

def get_review_stats():
    """
    Get statistics about the review queue.

    Returns:
        Dict with counts by status, type, priority, and aging info.
    """
    _ensure_review_queue_table()
    conn = get_connection()

    total = conn.execute("SELECT COUNT(*) FROM review_queue").fetchone()[0]

    # By status
    status_rows = conn.execute(
        "SELECT status, COUNT(*) as cnt FROM review_queue GROUP BY status ORDER BY cnt DESC"
    ).fetchall()
    by_status = {row["status"]: row["cnt"] for row in status_rows}

    # By type
    type_rows = conn.execute(
        "SELECT review_type, COUNT(*) as cnt FROM review_queue "
        "WHERE status = 'pending' GROUP BY review_type ORDER BY cnt DESC"
    ).fetchall()
    pending_by_type = {row["review_type"]: row["cnt"] for row in type_rows}

    # By priority
    priority_rows = conn.execute(
        "SELECT priority, COUNT(*) as cnt FROM review_queue "
        "WHERE status = 'pending' GROUP BY priority ORDER BY priority"
    ).fetchall()
    pending_by_priority = {row["priority"]: row["cnt"] for row in priority_rows}

    # Aging: how old are the oldest pending items?
    oldest = conn.execute(
        "SELECT created_at FROM review_queue WHERE status = 'pending' "
        "ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    oldest_pending_date = oldest["created_at"] if oldest else None

    if oldest_pending_date:
        try:
            oldest_dt = datetime.fromisoformat(oldest_pending_date)
            oldest_age_days = (datetime.utcnow() - oldest_dt).days
        except (ValueError, TypeError):
            oldest_age_days = None
    else:
        oldest_age_days = None

    # Resolution rate (last 30 days)
    thirty_days_ago = (datetime.utcnow() - __import__("datetime").timedelta(days=30)).isoformat()
    resolved_count = conn.execute(
        "SELECT COUNT(*) FROM review_queue "
        "WHERE resolved_at IS NOT NULL AND resolved_at >= ?",
        (thirty_days_ago,)
    ).fetchone()[0]
    created_count = conn.execute(
        "SELECT COUNT(*) FROM review_queue WHERE created_at >= ?",
        (thirty_days_ago,)
    ).fetchone()[0]

    return {
        "total_reviews": total,
        "by_status": by_status,
        "pending_by_type": pending_by_type,
        "pending_by_priority": pending_by_priority,
        "oldest_pending_date": oldest_pending_date,
        "oldest_pending_age_days": oldest_age_days,
        "resolved_last_30_days": resolved_count,
        "created_last_30_days": created_count,
        "resolution_rate_30d": round(resolved_count / max(created_count, 1) * 100, 1),
    }


# =============================================================================
# Interactive CLI review
# =============================================================================

def interactive_review(review_type=None, limit=20):
    """
    Run an interactive CLI review session.

    Presents pending review items one at a time and prompts for action.

    Args:
        review_type: Optional filter by review type.
        limit: Maximum items to review in this session.
    """
    _ensure_review_queue_table()
    conn = get_connection()

    query = (
        "SELECT rq.*, f.facility_name, f.city, f.state, f.facility_type, "
        "f.website_url, f.phone_primary, f.entity_confidence, f.website_confidence "
        "FROM review_queue rq "
        "JOIN facilities f ON f.location_id = rq.location_id "
        "WHERE rq.status = 'pending'"
    )
    params = []

    if review_type:
        query += " AND rq.review_type = ?"
        params.append(review_type)

    query += " ORDER BY rq.priority ASC, rq.created_at ASC LIMIT ?"
    params.append(limit)

    rows = conn.execute(query, params).fetchall()

    if not rows:
        print("[ReviewQueue] No pending items to review.")
        return

    print(f"\n{'='*70}")
    print(f"Interactive Review - {len(rows)} items")
    print(f"{'='*70}")

    reviewed = 0
    for i, row in enumerate(rows):
        print(f"\n--- Item {i + 1}/{len(rows)} (review_id={row['review_id']}) ---")
        print(f"  Type:       {row['review_type']}")
        print(f"  Priority:   {row['priority']}")
        print(f"  Facility:   {row['facility_name']}")
        print(f"  Location:   {row['city']}, {row['state']}")
        print(f"  Type:       {row['facility_type']}")
        print(f"  Website:    {row['website_url'] or 'N/A'}")
        print(f"  Phone:      {row['phone_primary'] or 'N/A'}")
        print(f"  Confidence: entity={row['entity_confidence']}, "
              f"website={row['website_confidence']}")

        if row["context_json"]:
            try:
                ctx = json.loads(row["context_json"])
                print(f"  Context:    {json.dumps(ctx, indent=4)}")
            except json.JSONDecodeError:
                print(f"  Context:    {row['context_json']}")

        print(f"\n  Actions: [a]pprove  [r]eject  [d]efer  [s]kip  [q]uit")

        try:
            choice = input("  Your choice: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n  Session ended.")
            break

        if choice == "q":
            print("  Session ended by user.")
            break
        elif choice == "s":
            continue
        elif choice == "a":
            notes = input("  Notes (optional): ").strip() or None
            review_item(row["review_id"], "approved", notes=notes)
            reviewed += 1
        elif choice == "r":
            notes = input("  Notes (optional): ").strip() or None
            review_item(row["review_id"], "rejected", notes=notes)
            reviewed += 1
        elif choice == "d":
            notes = input("  Notes (optional): ").strip() or None
            review_item(row["review_id"], "deferred", notes=notes)
            reviewed += 1
        else:
            print(f"  Unknown choice: {choice}, skipping.")

    print(f"\n[ReviewQueue] Session complete: reviewed {reviewed} items")


# =============================================================================
# Utility: get pending items (non-interactive)
# =============================================================================

def get_pending_reviews(review_type=None, priority=None, limit=50, offset=0):
    """
    Get pending review items (non-interactive).

    Args:
        review_type: Optional type filter.
        priority: Optional priority filter.
        limit: Max items to return.
        offset: Pagination offset.

    Returns:
        List of review item dicts with facility context.
    """
    _ensure_review_queue_table()
    conn = get_connection()

    query = (
        "SELECT rq.*, f.facility_name, f.city, f.state, f.facility_type, "
        "f.website_url, f.phone_primary "
        "FROM review_queue rq "
        "JOIN facilities f ON f.location_id = rq.location_id "
        "WHERE rq.status = 'pending'"
    )
    params = []

    if review_type:
        query += " AND rq.review_type = ?"
        params.append(review_type)

    if priority is not None:
        query += " AND rq.priority = ?"
        params.append(priority)

    query += " ORDER BY rq.priority ASC, rq.created_at ASC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    rows = conn.execute(query, params).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        if item.get("context_json"):
            try:
                item["context"] = json.loads(item["context_json"])
            except json.JSONDecodeError:
                item["context"] = None
        else:
            item["context"] = None
        results.append(item)

    return results


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    from database import init_db
    init_db()
    _ensure_review_queue_table()

    print("=" * 60)
    print("Review Queue Engine - Self Test")
    print("=" * 60)

    # Show review types
    print(f"\n--- Review types ({len(REVIEW_TYPES)}) ---")
    for rtype, info in REVIEW_TYPES.items():
        print(f"  {rtype}: priority={info['default_priority']} "
              f"auto={info['auto_detect']} - {info['description']}")

    # Auto-populate
    print("\n--- Auto-populate review queue ---")
    stats = auto_populate_review_queue(min_confidence=0.5)

    # Get stats
    print("\n--- Review queue stats ---")
    rstats = get_review_stats()
    for key, value in rstats.items():
        print(f"  {key}: {value}")

    # Get pending items
    print("\n--- Pending reviews (top 5) ---")
    pending = get_pending_reviews(limit=5)
    for item in pending:
        print(f"  review_id={item['review_id']} type={item['review_type']} "
              f"P{item['priority']} - {item.get('facility_name', 'N/A')}")

    # Note: interactive_review() not run in self-test mode
    print("\n  (Interactive review not run in self-test mode)")
    print("  Use: interactive_review() for CLI review session")

    print("\nDone.")
