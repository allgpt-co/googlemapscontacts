"""
FastAPI REST API for the US Healthcare Facility Discovery Platform.

Provides endpoints for querying facilities, organizations, coverage stats,
quality metrics, change feeds, and the review queue.
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
import json
from database import get_connection, init_db


# =============================================================================
# App setup
# =============================================================================

app = FastAPI(
    title="US Healthcare Facility Discovery Platform",
    description="REST API for querying and managing discovered healthcare facilities",
    version="1.0.0",
)


@app.on_event("startup")
def startup():
    """Initialize the database on startup."""
    init_db()
    # Ensure extra tables exist
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS change_log (
            change_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            field_name TEXT,
            old_value TEXT,
            new_value TEXT,
            change_source TEXT,
            detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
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
            resolved_at TIMESTAMP
        )
    """)
    conn.commit()


def _row_to_dict(row):
    """Convert a sqlite3.Row to a plain dict."""
    if row is None:
        return None
    return dict(row)


def _rows_to_list(rows):
    """Convert a list of sqlite3.Row objects to list of dicts."""
    return [dict(r) for r in rows]


# =============================================================================
# Facilities endpoints
# =============================================================================

@app.get("/facilities")
def list_facilities(
    state: Optional[str] = Query(None, description="State abbreviation filter"),
    city: Optional[str] = Query(None, description="City name filter"),
    facility_type: Optional[str] = Query(None, alias="type", description="Facility type filter"),
    specialty: Optional[str] = Query(None, description="Specialty keyword filter"),
    has_website: Optional[bool] = Query(None, description="Filter by website presence"),
    min_confidence: Optional[float] = Query(None, description="Minimum entity confidence"),
    org_id: Optional[int] = Query(None, description="Organization ID filter"),
    status: Optional[str] = Query(None, description="Status filter (default: active)"),
    limit: int = Query(100, ge=1, le=1000, description="Results per page"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
):
    """List facilities with optional filters."""
    conn = get_connection()
    clauses = []
    params = []

    if state:
        clauses.append("UPPER(f.state) = ?")
        params.append(state.upper())
    if city:
        clauses.append("LOWER(f.city) = ?")
        params.append(city.lower())
    if facility_type:
        clauses.append("LOWER(f.facility_type) = ?")
        params.append(facility_type.lower())
    if specialty:
        clauses.append("LOWER(f.specialties) LIKE ?")
        params.append(f"%{specialty.lower()}%")
    if has_website is True:
        clauses.append("f.website_url IS NOT NULL AND f.website_url != ''")
    elif has_website is False:
        clauses.append("(f.website_url IS NULL OR f.website_url = '')")
    if min_confidence is not None:
        clauses.append("f.entity_confidence >= ?")
        params.append(min_confidence)
    if org_id is not None:
        clauses.append("f.org_id = ?")
        params.append(org_id)
    if status:
        clauses.append("f.status = ?")
        params.append(status)
    else:
        clauses.append("f.status != 'merged'")

    where = " AND ".join(clauses) if clauses else "1=1"
    count_sql = f"SELECT COUNT(*) FROM facilities f WHERE {where}"
    total = conn.execute(count_sql, params).fetchone()[0]

    sql = (
        f"SELECT f.* FROM facilities f WHERE {where} "
        f"ORDER BY f.location_id LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    rows = conn.execute(sql, params).fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "facilities": _rows_to_list(rows),
    }


@app.get("/facilities/search")
def search_facilities(
    q: str = Query(..., min_length=2, description="Search query"),
    state: Optional[str] = Query(None, description="State filter"),
    limit: int = Query(50, ge=1, le=500),
):
    """
    Full-text search on facility name and address.
    Falls back to LIKE-based search if FTS5 is not available.
    """
    conn = get_connection()
    search_term = f"%{q}%"

    clauses = [
        "(LOWER(f.facility_name) LIKE ? OR LOWER(f.normalized_name) LIKE ? "
        "OR LOWER(f.address_1) LIKE ? OR LOWER(f.city) LIKE ?)"
    ]
    params = [search_term.lower(), search_term.lower(),
              search_term.lower(), search_term.lower()]

    if state:
        clauses.append("UPPER(f.state) = ?")
        params.append(state.upper())

    clauses.append("f.status != 'merged'")

    where = " AND ".join(clauses)
    sql = f"SELECT f.* FROM facilities f WHERE {where} ORDER BY f.facility_name LIMIT ?"
    params.append(limit)

    rows = conn.execute(sql, params).fetchall()

    return {
        "query": q,
        "count": len(rows),
        "facilities": _rows_to_list(rows),
    }


@app.get("/facilities/{location_id}")
def get_facility(location_id: int):
    """Get a single facility by location_id."""
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM facilities WHERE location_id = ?",
        (location_id,)
    ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail=f"Facility {location_id} not found")

    facility = _row_to_dict(row)

    # Include source records
    sources = conn.execute(
        "SELECT * FROM source_records WHERE matched_location_id = ?",
        (location_id,)
    ).fetchall()
    facility["source_records"] = _rows_to_list(sources)

    # Include org info if assigned
    if facility.get("org_id"):
        org = conn.execute(
            "SELECT * FROM organizations WHERE org_id = ?",
            (facility["org_id"],)
        ).fetchone()
        facility["organization"] = _row_to_dict(org)

    # Include recent changes
    try:
        changes = conn.execute(
            "SELECT * FROM change_log WHERE location_id = ? ORDER BY detected_at DESC LIMIT 20",
            (location_id,)
        ).fetchall()
        facility["recent_changes"] = _rows_to_list(changes)
    except Exception:
        facility["recent_changes"] = []

    return facility


# =============================================================================
# Organizations endpoints
# =============================================================================

@app.get("/organizations")
def list_organizations(
    org_type: Optional[str] = Query(None, description="Organization type filter"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """List organizations with optional filters."""
    conn = get_connection()
    clauses = []
    params = []

    if org_type:
        clauses.append("o.org_type = ?")
        params.append(org_type)

    where = " AND ".join(clauses) if clauses else "1=1"
    total = conn.execute(
        f"SELECT COUNT(*) FROM organizations o WHERE {where}", params
    ).fetchone()[0]

    sql = (
        f"SELECT o.*, "
        f"(SELECT COUNT(*) FROM facilities f WHERE f.org_id = o.org_id AND f.status != 'merged') "
        f"as actual_location_count "
        f"FROM organizations o WHERE {where} "
        f"ORDER BY actual_location_count DESC LIMIT ? OFFSET ?"
    )
    params.extend([limit, offset])
    rows = conn.execute(sql, params).fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "organizations": _rows_to_list(rows),
    }


@app.get("/organizations/{org_id}")
def get_organization(org_id: int):
    """Get a single organization by org_id."""
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM organizations WHERE org_id = ?",
        (org_id,)
    ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail=f"Organization {org_id} not found")

    org = _row_to_dict(row)

    # Include location count
    count = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE org_id = ? AND status != 'merged'",
        (org_id,)
    ).fetchone()[0]
    org["actual_location_count"] = count

    # State footprint
    states = conn.execute(
        "SELECT DISTINCT state FROM facilities WHERE org_id = ? AND status != 'merged' "
        "ORDER BY state",
        (org_id,)
    ).fetchall()
    org["states"] = [r["state"] for r in states]

    return org


@app.get("/organizations/{org_id}/locations")
def get_org_locations(
    org_id: int,
    state: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """List all facilities belonging to an organization."""
    conn = get_connection()

    # Verify org exists
    org = conn.execute(
        "SELECT org_id FROM organizations WHERE org_id = ?",
        (org_id,)
    ).fetchone()
    if not org:
        raise HTTPException(status_code=404, detail=f"Organization {org_id} not found")

    clauses = ["f.org_id = ?", "f.status != 'merged'"]
    params = [org_id]

    if state:
        clauses.append("UPPER(f.state) = ?")
        params.append(state.upper())

    where = " AND ".join(clauses)
    total = conn.execute(
        f"SELECT COUNT(*) FROM facilities f WHERE {where}", params
    ).fetchone()[0]

    sql = f"SELECT f.* FROM facilities f WHERE {where} ORDER BY f.state, f.city LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    rows = conn.execute(sql, params).fetchall()

    return {
        "org_id": org_id,
        "total": total,
        "limit": limit,
        "offset": offset,
        "locations": _rows_to_list(rows),
    }


# =============================================================================
# Stats endpoints
# =============================================================================

@app.get("/stats/coverage")
def get_coverage_stats():
    """Get coverage statistics across states and facility types."""
    conn = get_connection()

    total = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE status != 'merged'"
    ).fetchone()[0]

    # By state
    state_rows = conn.execute(
        "SELECT state, COUNT(*) as count FROM facilities "
        "WHERE status != 'merged' GROUP BY state ORDER BY count DESC"
    ).fetchall()
    by_state = {r["state"]: r["count"] for r in state_rows}

    # By type
    type_rows = conn.execute(
        "SELECT facility_type, COUNT(*) as count FROM facilities "
        "WHERE status != 'merged' GROUP BY facility_type ORDER BY count DESC"
    ).fetchall()
    by_type = {(r["facility_type"] or "unknown"): r["count"] for r in type_rows}

    # Website coverage
    with_website = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status != 'merged' AND website_url IS NOT NULL AND website_url != ''"
    ).fetchone()[0]

    # Phone coverage
    with_phone = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status != 'merged' AND phone_primary IS NOT NULL AND phone_primary != ''"
    ).fetchone()[0]

    # Org assignment coverage
    with_org = conn.execute(
        "SELECT COUNT(*) FROM facilities "
        "WHERE status != 'merged' AND org_id IS NOT NULL"
    ).fetchone()[0]

    # Source record counts
    source_rows = conn.execute(
        "SELECT source_type, COUNT(*) as count FROM source_records GROUP BY source_type"
    ).fetchall()
    by_source = {r["source_type"]: r["count"] for r in source_rows}

    # Discovery job stats
    job_rows = conn.execute(
        "SELECT status, COUNT(*) as count FROM discovery_jobs GROUP BY status"
    ).fetchall()
    jobs_by_status = {r["status"]: r["count"] for r in job_rows}

    return {
        "total_facilities": total,
        "facilities_by_state": by_state,
        "facilities_by_type": by_type,
        "states_covered": len(by_state),
        "website_coverage": {
            "with_website": with_website,
            "without_website": total - with_website,
            "percentage": round(with_website / max(total, 1) * 100, 1),
        },
        "phone_coverage": {
            "with_phone": with_phone,
            "without_phone": total - with_phone,
            "percentage": round(with_phone / max(total, 1) * 100, 1),
        },
        "org_coverage": {
            "assigned": with_org,
            "unassigned": total - with_org,
            "percentage": round(with_org / max(total, 1) * 100, 1),
        },
        "source_records_by_type": by_source,
        "discovery_jobs_by_status": jobs_by_status,
    }


@app.get("/stats/quality")
def get_quality_stats():
    """Get data quality metrics."""
    conn = get_connection()

    total = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE status != 'merged'"
    ).fetchone()[0]

    # Confidence distribution
    confidence_ranges = {
        "high_0.8_plus": 0,
        "medium_0.5_to_0.8": 0,
        "low_0.2_to_0.5": 0,
        "very_low_below_0.2": 0,
        "no_score": 0,
    }

    rows = conn.execute(
        "SELECT entity_confidence FROM facilities WHERE status != 'merged'"
    ).fetchall()
    for row in rows:
        conf = row["entity_confidence"]
        if conf is None or conf == 0:
            confidence_ranges["no_score"] += 1
        elif conf >= 0.8:
            confidence_ranges["high_0.8_plus"] += 1
        elif conf >= 0.5:
            confidence_ranges["medium_0.5_to_0.8"] += 1
        elif conf >= 0.2:
            confidence_ranges["low_0.2_to_0.5"] += 1
        else:
            confidence_ranges["very_low_below_0.2"] += 1

    # Completeness metrics
    completeness = {}
    fields_to_check = [
        ("facility_name", "name"),
        ("address_1", "address"),
        ("city", "city"),
        ("state", "state"),
        ("zip", "zip"),
        ("phone_primary", "phone"),
        ("website_url", "website"),
        ("facility_type", "type"),
        ("lat", "coordinates"),
    ]
    for db_field, label in fields_to_check:
        filled = conn.execute(
            f"SELECT COUNT(*) FROM facilities "
            f"WHERE status != 'merged' AND {db_field} IS NOT NULL AND {db_field} != ''",
        ).fetchone()[0]
        completeness[label] = {
            "filled": filled,
            "missing": total - filled,
            "percentage": round(filled / max(total, 1) * 100, 1),
        }

    # Review queue stats
    try:
        pending_reviews = conn.execute(
            "SELECT COUNT(*) FROM review_queue WHERE status = 'pending'"
        ).fetchone()[0]
    except Exception:
        pending_reviews = 0

    # Duplicate indicators
    dup_phone = conn.execute(
        "SELECT COUNT(*) FROM ("
        "  SELECT phone_primary FROM facilities "
        "  WHERE status != 'merged' AND phone_primary IS NOT NULL AND phone_primary != '' "
        "  GROUP BY phone_primary HAVING COUNT(*) > 1"
        ")"
    ).fetchone()[0]

    return {
        "total_facilities": total,
        "entity_confidence_distribution": confidence_ranges,
        "data_completeness": completeness,
        "pending_reviews": pending_reviews,
        "potential_duplicate_phones": dup_phone,
    }


# =============================================================================
# Changes endpoint
# =============================================================================

@app.get("/changes")
def get_changes(
    since: str = Query(..., description="ISO date string (e.g., 2024-01-01)"),
    state: Optional[str] = Query(None),
    facility_type: Optional[str] = Query(None, alias="type"),
    field: Optional[str] = Query(None, description="Filter by changed field name"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """Get change feed since a given date."""
    conn = get_connection()

    clauses = ["cl.detected_at >= ?"]
    params = [since]

    if state:
        clauses.append("UPPER(f.state) = ?")
        params.append(state.upper())
    if facility_type:
        clauses.append("LOWER(f.facility_type) = ?")
        params.append(facility_type.lower())
    if field:
        clauses.append("cl.field_name = ?")
        params.append(field)

    where = " AND ".join(clauses)

    try:
        total = conn.execute(
            f"SELECT COUNT(*) FROM change_log cl "
            f"JOIN facilities f ON f.location_id = cl.location_id "
            f"WHERE {where}",
            params
        ).fetchone()[0]

        sql = (
            f"SELECT cl.*, f.facility_name, f.city, f.state, f.facility_type "
            f"FROM change_log cl "
            f"JOIN facilities f ON f.location_id = cl.location_id "
            f"WHERE {where} "
            f"ORDER BY cl.detected_at DESC LIMIT ? OFFSET ?"
        )
        params.extend([limit, offset])
        rows = conn.execute(sql, params).fetchall()

        return {
            "since": since,
            "total": total,
            "limit": limit,
            "offset": offset,
            "changes": _rows_to_list(rows),
        }
    except Exception as e:
        return {
            "since": since,
            "total": 0,
            "limit": limit,
            "offset": offset,
            "changes": [],
            "error": str(e),
        }


# =============================================================================
# Review queue endpoints
# =============================================================================

@app.get("/reviews/pending")
def get_pending_reviews(
    review_type: Optional[str] = Query(None, alias="type"),
    priority: Optional[int] = Query(None, ge=1, le=5),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """Get pending review items."""
    conn = get_connection()

    clauses = ["rq.status = 'pending'"]
    params = []

    if review_type:
        clauses.append("rq.review_type = ?")
        params.append(review_type)
    if priority is not None:
        clauses.append("rq.priority = ?")
        params.append(priority)

    where = " AND ".join(clauses)

    try:
        total = conn.execute(
            f"SELECT COUNT(*) FROM review_queue rq WHERE {where}", params
        ).fetchone()[0]

        sql = (
            f"SELECT rq.*, f.facility_name, f.city, f.state, f.facility_type, "
            f"f.website_url, f.phone_primary "
            f"FROM review_queue rq "
            f"JOIN facilities f ON f.location_id = rq.location_id "
            f"WHERE {where} "
            f"ORDER BY rq.priority ASC, rq.created_at ASC LIMIT ? OFFSET ?"
        )
        params.extend([limit, offset])
        rows = conn.execute(sql, params).fetchall()

        items = []
        for row in rows:
            item = dict(row)
            if item.get("context_json"):
                try:
                    item["context"] = json.loads(item["context_json"])
                except json.JSONDecodeError:
                    item["context"] = None
            items.append(item)

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "reviews": items,
        }
    except Exception as e:
        return {
            "total": 0,
            "limit": limit,
            "offset": offset,
            "reviews": [],
            "error": str(e),
        }


@app.post("/reviews/{review_id}/resolve")
def resolve_review(
    review_id: int,
    action: str = Query(..., description="approved, rejected, or deferred"),
    notes: Optional[str] = Query(None),
):
    """Resolve a review item."""
    if action not in ("approved", "rejected", "deferred"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid action: {action}. Must be approved, rejected, or deferred."
        )

    conn = get_connection()

    row = conn.execute(
        "SELECT * FROM review_queue WHERE review_id = ?",
        (review_id,)
    ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail=f"Review {review_id} not found")

    if row["status"] not in ("pending", "in_progress"):
        raise HTTPException(
            status_code=400,
            detail=f"Review {review_id} already resolved (status={row['status']})"
        )

    from datetime import datetime
    now = datetime.utcnow().isoformat()

    conn.execute(
        "UPDATE review_queue SET status = ?, resolution_notes = ?, "
        "resolved_by = 'api', resolved_at = ? WHERE review_id = ?",
        (action, notes, now, review_id)
    )
    conn.commit()

    # Handle closure approval
    if action == "approved" and row["review_type"] == "closure_suspected":
        if row["location_id"]:
            from database import update_facility
            update_facility(row["location_id"], {"status": "closed"})

    return {
        "review_id": review_id,
        "status": action,
        "resolved_at": now,
    }


# =============================================================================
# Health check
# =============================================================================

@app.get("/health")
def health_check():
    """Health check endpoint."""
    conn = get_connection()
    try:
        facility_count = conn.execute("SELECT COUNT(*) FROM facilities").fetchone()[0]
        return {
            "status": "healthy",
            "database": "connected",
            "facility_count": facility_count,
        }
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": "error",
                "error": str(e),
            }
        )


# =============================================================================
# Run with uvicorn
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
