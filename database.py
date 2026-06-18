"""
SQLite database module for the US Healthcare Facility Discovery Platform.

Manages all tables: organizations, facilities, source_records,
crawl_results, website_candidates, and discovery_jobs.
"""

import json
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

try:
    from .config import DATABASE_PATH
except ImportError:
    from config import DATABASE_PATH

# Thread-local storage for connections
_local = threading.local()


def get_connection(db_path: str = None) -> sqlite3.Connection:
    """
    Return a thread-local SQLite connection.
    Uses Row factory so results can be accessed by column name.
    """
    path = db_path or DATABASE_PATH
    if not hasattr(_local, "connections"):
        _local.connections = {}
        
    # Check if we have a connection and if it's still open
    if path in _local.connections and _local.connections[path] is not None:
        try:
            # Quick check if connection is open
            _local.connections[path].execute("SELECT 1")
        except sqlite3.ProgrammingError:
            # Connection is closed, need a new one
            _local.connections[path] = None

    if path not in _local.connections or _local.connections[path] is None:
        conn = sqlite3.connect(path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.connections[path] = conn
    return _local.connections[path]


def init_db(db_path: str = None) -> None:
    """
    Create all tables and indexes. Safe to call multiple times
    (uses IF NOT EXISTS).
    """
    conn = get_connection(db_path)
    cur = conn.cursor()

    # ------------------------------------------------------------------
    # Organizations
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS organizations (
            org_id INTEGER PRIMARY KEY AUTOINCREMENT,
            official_name TEXT NOT NULL,
            normalized_name TEXT,
            aliases TEXT,
            parent_org_id INTEGER,
            org_type TEXT,
            website_root_domain TEXT,
            npi_ids TEXT,
            cms_ids TEXT,
            state_footprint TEXT,
            location_count INTEGER DEFAULT 0,
            confidence_score REAL DEFAULT 0.0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (parent_org_id) REFERENCES organizations(org_id)
        )
    """)

    # ------------------------------------------------------------------
    # Facilities
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS facilities (
            location_id INTEGER PRIMARY KEY AUTOINCREMENT,
            org_id INTEGER,
            facility_name TEXT NOT NULL,
            normalized_name TEXT,
            facility_type TEXT,
            specialties TEXT,
            address_1 TEXT,
            address_2 TEXT,
            city TEXT,
            state TEXT,
            zip TEXT,
            county TEXT,
            lat REAL,
            lng REAL,
            phone_primary TEXT,
            phone_normalized TEXT,
            website_url TEXT,
            website_domain TEXT,
            booking_url TEXT,
            contact_url TEXT,
            patient_portal_url TEXT,
            hours_json TEXT,
            place_id TEXT,
            npi_ids TEXT,
            cms_ids TEXT,
            source_ids TEXT,
            merged_into_id INTEGER,
            status TEXT DEFAULT 'active',
            website_confidence REAL DEFAULT 0.0,
            entity_confidence REAL DEFAULT 0.0,
            qa_flags TEXT,
            last_verified_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (org_id) REFERENCES organizations(org_id)
        )
    """)

    # ------------------------------------------------------------------
    # Source Records
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS source_records (
            source_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_type TEXT NOT NULL,
            raw_name TEXT,
            raw_address TEXT,
            raw_phone TEXT,
            raw_website TEXT,
            raw_categories TEXT,
            raw_payload_json TEXT,
            query_used TEXT,
            geo_region TEXT,
            matched_location_id INTEGER,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (matched_location_id) REFERENCES facilities(location_id)
        )
    """)

    # ------------------------------------------------------------------
    # Crawl Results
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS crawl_results (
            crawl_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            domain TEXT,
            url TEXT,
            status_code INTEGER,
            content_type TEXT,
            page_type TEXT,
            extracted_json TEXT,
            title TEXT,
            meta_description TEXT,
            crawl_depth INTEGER DEFAULT 0,
            crawled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (location_id) REFERENCES facilities(location_id)
        )
    """)

    # ------------------------------------------------------------------
    # Website Candidates
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS website_candidates (
            match_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            candidate_url TEXT,
            candidate_domain TEXT,
            score REAL DEFAULT 0.0,
            reasons_json TEXT,
            is_approved INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (location_id) REFERENCES facilities(location_id)
        )
    """)

    # ------------------------------------------------------------------
    # Discovery Jobs
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS discovery_jobs (
            job_id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_type TEXT,
            state TEXT,
            city TEXT,
            category TEXT,
            query TEXT,
            status TEXT DEFAULT 'pending',
            results_count INTEGER DEFAULT 0,
            error_message TEXT,
            started_at TIMESTAMP,
            completed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # ------------------------------------------------------------------
    # Geo Cells (grid-based discovery)
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS geo_cells (
            cell_id TEXT PRIMARY KEY,
            state TEXT,
            lat_min REAL, lat_max REAL,
            lng_min REAL, lng_max REAL,
            population_density TEXT,
            categories_searched TEXT,
            results_count INTEGER DEFAULT 0,
            last_searched_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # ------------------------------------------------------------------
    # Crawl Policies (compliance)
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS crawl_policies (
            domain TEXT PRIMARY KEY,
            robots_txt TEXT,
            robots_fetched_at TIMESTAMP,
            rate_limit_ms INTEGER DEFAULT 1000,
            is_excluded BOOLEAN DEFAULT FALSE,
            exclusion_reason TEXT,
            last_request_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # ------------------------------------------------------------------
    # Change Log
    # ------------------------------------------------------------------
    cur.execute("""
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

    # ------------------------------------------------------------------
    # Review Queue
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE TABLE IF NOT EXISTS review_queue (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            review_type TEXT,
            priority INTEGER DEFAULT 5,
            context_json TEXT,
            status TEXT DEFAULT 'pending',
            resolved_by TEXT,
            resolution_notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at TIMESTAMP,
            FOREIGN KEY (location_id) REFERENCES facilities(location_id)
        )
    """)

    # ------------------------------------------------------------------
    # FTS5 Full-Text Search Index (standalone, not external-content)
    # ------------------------------------------------------------------
    cur.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS facilities_fts USING fts5(
            facility_name, normalized_name, city, state, specialties, facility_type
        )
    """)

    # ------------------------------------------------------------------
    # Add new columns to facilities (safe: ALTER TABLE IF NOT EXISTS equivalent)
    # ------------------------------------------------------------------
    for col_def in [
        ("next_crawl_at", "TIMESTAMP"),
        ("crawl_priority", "INTEGER DEFAULT 5"),
        ("crawl_failures", "INTEGER DEFAULT 0"),
        ("org_website", "TEXT"),
        ("website_type", "TEXT"),
    ]:
        try:
            cur.execute(f"ALTER TABLE facilities ADD COLUMN {col_def[0]} {col_def[1]}")
        except sqlite3.OperationalError:
            pass  # Column already exists

    # ------------------------------------------------------------------
    # Indexes
    # ------------------------------------------------------------------
    cur.execute("CREATE INDEX IF NOT EXISTS idx_facilities_state_city ON facilities(state, city)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_facilities_type ON facilities(facility_type)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_facilities_domain ON facilities(website_domain)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_facilities_norm_name ON facilities(normalized_name)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_facilities_phone ON facilities(phone_normalized)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_source_records_type ON source_records(source_type)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_source_records_matched ON source_records(matched_location_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_discovery_jobs_status ON discovery_jobs(status)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_change_log_location ON change_log(location_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_review_queue_status ON review_queue(status)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_facilities_recrawl ON facilities(next_crawl_at)")

    conn.commit()


# =========================================================================
# Generic insert helper
# =========================================================================

def _get_table_columns(conn: sqlite3.Connection, table: str) -> set:
    """Return the set of column names for a table."""
    cur = conn.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cur.fetchall()}


def _insert_row(table: str, data: Dict[str, Any], id_column: str, db_path: str = None) -> int:
    """
    Generic helper: insert a dict of column->value pairs into *table*
    and return the new row id.  Keys in *data* that don't correspond to
    real columns are silently ignored.
    """
    conn = get_connection(db_path)
    valid_columns = _get_table_columns(conn, table)

    # Serialize any dict/list values to JSON strings, skip unknown columns
    cleaned = {}
    for k, v in data.items():
        if k not in valid_columns:
            continue
        if isinstance(v, (dict, list)):
            cleaned[k] = json.dumps(v)
        else:
            cleaned[k] = v

    if not cleaned:
        return -1

    columns = ", ".join(cleaned.keys())
    placeholders = ", ".join(["?"] * len(cleaned))
    values = list(cleaned.values())

    sql = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
    cur = conn.execute(sql, values)
    conn.commit()
    return cur.lastrowid


# =========================================================================
# Insert helpers
# =========================================================================

def insert_facility(data: Dict[str, Any], db_path: str = None) -> int:
    """Insert a facility record and return its location_id."""
    return _insert_row("facilities", data, "location_id", db_path)


def insert_source_record(data: Dict[str, Any], db_path: str = None) -> int:
    """Insert a source record and return its source_record_id."""
    return _insert_row("source_records", data, "source_record_id", db_path)


def insert_organization(data: Dict[str, Any], db_path: str = None) -> int:
    """Insert an organization record and return its org_id."""
    return _insert_row("organizations", data, "org_id", db_path)


def insert_crawl_result(data: Dict[str, Any], db_path: str = None) -> int:
    """Insert a crawl result and return its crawl_id."""
    return _insert_row("crawl_results", data, "crawl_id", db_path)


def insert_discovery_job(data: Dict[str, Any], db_path: str = None) -> int:
    """Insert a discovery job and return its job_id."""
    return _insert_row("discovery_jobs", data, "job_id", db_path)


# =========================================================================
# Update helpers
# =========================================================================

def update_job_status(
    job_id: int,
    status: str,
    results_count: Optional[int] = None,
    error_message: Optional[str] = None,
    db_path: str = None,
) -> None:
    """
    Update the status of a discovery job.  Automatically sets
    started_at when status becomes 'running' and completed_at
    when status becomes 'completed' or 'failed'.
    """
    conn = get_connection(db_path)
    now = datetime.utcnow().isoformat()

    sets: List[str] = ["status = ?"]
    params: List[Any] = [status]

    if results_count is not None:
        sets.append("results_count = ?")
        params.append(results_count)

    if error_message is not None:
        sets.append("error_message = ?")
        params.append(error_message)

    if status == "running":
        sets.append("started_at = ?")
        params.append(now)
    elif status in ("completed", "failed"):
        sets.append("completed_at = ?")
        params.append(now)

    params.append(job_id)
    sql = f"UPDATE discovery_jobs SET {', '.join(sets)} WHERE job_id = ?"
    conn.execute(sql, params)
    conn.commit()


def update_facility(location_id: int, data: Dict[str, Any], db_path: str = None) -> None:
    """
    Update arbitrary columns on a facility row.
    Automatically sets updated_at to now.
    """
    conn = get_connection(db_path)
    valid_columns = _get_table_columns(conn, "facilities")
    cleaned = {}
    for k, v in data.items():
        if k not in valid_columns:
            continue
        if isinstance(v, (dict, list)):
            cleaned[k] = json.dumps(v)
        else:
            cleaned[k] = v
    cleaned["updated_at"] = datetime.utcnow().isoformat()

    set_clause = ", ".join(f"{k} = ?" for k in cleaned.keys())
    params = list(cleaned.values()) + [location_id]
    sql = f"UPDATE facilities SET {set_clause} WHERE location_id = ?"
    conn.execute(sql, params)
    conn.commit()


# =========================================================================
# Query / lookup helpers
# =========================================================================

def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    """Convert a sqlite3.Row to a plain dict."""
    return dict(row)


def find_facility_by_name_and_address(
    name: str, city: str, state: str, db_path: str = None
) -> Optional[Dict[str, Any]]:
    """
    Look up a facility by its normalized name, city, and state.
    Returns the first match or None.
    """
    conn = get_connection(db_path)
    # Try normalized_name first, fall back to facility_name LIKE
    normalized = name.strip().lower()
    cur = conn.execute(
        """
        SELECT * FROM facilities
        WHERE (normalized_name = ? OR LOWER(facility_name) = ?)
          AND LOWER(city) = ?
          AND UPPER(state) = ?
        LIMIT 1
        """,
        (normalized, normalized, city.strip().lower(), state.strip().upper()),
    )
    row = cur.fetchone()
    return _row_to_dict(row) if row else None


def find_facility_by_phone(phone: str, db_path: str = None) -> Optional[Dict[str, Any]]:
    """
    Look up a facility by its normalized phone number.
    Accepts either raw or already-normalized phone strings.
    """
    import re
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10:
        normalized = f"+1{digits}"
    else:
        normalized = phone.strip()

    conn = get_connection(db_path)
    cur = conn.execute(
        "SELECT * FROM facilities WHERE phone_normalized = ? LIMIT 1",
        (normalized,),
    )
    row = cur.fetchone()
    return _row_to_dict(row) if row else None


def find_facility_by_domain(domain: str, db_path: str = None) -> List[Dict[str, Any]]:
    """
    Return all facilities whose website_domain matches *domain*.
    """
    conn = get_connection(db_path)
    clean_domain = domain.strip().lower()
    if clean_domain.startswith("www."):
        clean_domain = clean_domain[4:]
    cur = conn.execute(
        "SELECT * FROM facilities WHERE website_domain = ?",
        (clean_domain,),
    )
    return [_row_to_dict(r) for r in cur.fetchall()]


def get_facilities(
    filters: Optional[Dict[str, Any]] = None,
    limit: int = 100,
    offset: int = 0,
    db_path: str = None,
) -> List[Dict[str, Any]]:
    """
    Retrieve facilities with optional filters.
    Supported filter keys: state, city, facility_type, status,
    website_domain, org_id.
    """
    conn = get_connection(db_path)
    clauses: List[str] = []
    params: List[Any] = []

    if filters:
        allowed = {
            "state": "UPPER(state) = ?",
            "city": "LOWER(city) = ?",
            "facility_type": "facility_type = ?",
            "status": "status = ?",
            "website_domain": "website_domain = ?",
            "org_id": "org_id = ?",
        }
        for key, tmpl in allowed.items():
            if key in filters and filters[key] is not None:
                clauses.append(tmpl)
                val = filters[key]
                if key == "state":
                    val = str(val).strip().upper()
                elif key == "city":
                    val = str(val).strip().lower()
                params.append(val)

    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = f"SELECT * FROM facilities {where} ORDER BY location_id LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    cur = conn.execute(sql, params)
    return [_row_to_dict(r) for r in cur.fetchall()]


def get_stats(db_path: str = None) -> Dict[str, Any]:
    """
    Return a summary dict with row counts for every major table,
    plus breakdowns by state and facility_type.
    """
    conn = get_connection(db_path)

    def _count(table: str) -> int:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    stats: Dict[str, Any] = {
        "total_facilities": _count("facilities"),
        "total_organizations": _count("organizations"),
        "total_source_records": _count("source_records"),
        "total_crawl_results": _count("crawl_results"),
        "total_website_candidates": _count("website_candidates"),
        "total_discovery_jobs": _count("discovery_jobs"),
    }

    # Facilities by state
    cur = conn.execute(
        "SELECT state, COUNT(*) as cnt FROM facilities GROUP BY state ORDER BY cnt DESC"
    )
    stats["facilities_by_state"] = {(row["state"] or "Unknown"): row["cnt"] for row in cur.fetchall()}

    # Facilities by type
    cur = conn.execute(
        "SELECT facility_type, COUNT(*) as cnt FROM facilities GROUP BY facility_type ORDER BY cnt DESC"
    )
    stats["facilities_by_type"] = {(row["facility_type"] or "Unknown"): row["cnt"] for row in cur.fetchall()}

    # Jobs by status
    cur = conn.execute(
        "SELECT status, COUNT(*) as cnt FROM discovery_jobs GROUP BY status ORDER BY cnt DESC"
    )
    stats["jobs_by_status"] = {row["status"]: row["cnt"] for row in cur.fetchall()}

    # Facilities with vs without websites
    stats["facilities_with_website"] = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE website_url IS NOT NULL AND website_url != ''"
    ).fetchone()[0]
    stats["facilities_without_website"] = (
        stats["total_facilities"] - stats["facilities_with_website"]
    )

    return stats


# =========================================================================
# New helper functions (Phase A-F)
# =========================================================================

def insert_review(data: dict, db_path: str = None) -> int:
    return _insert_row("review_queue", data, "review_id", db_path)


def update_review(review_id: int, data: dict, db_path: str = None) -> None:
    conn = get_connection(db_path)
    valid_columns = _get_table_columns(conn, "review_queue")
    cleaned = {k: v for k, v in data.items() if k in valid_columns}
    if not cleaned:
        return
    set_clause = ", ".join(f"{k} = ?" for k in cleaned)
    values = list(cleaned.values()) + [review_id]
    conn.execute(f"UPDATE review_queue SET {set_clause} WHERE review_id = ?", values)
    conn.commit()


def get_pending_reviews(review_type: str = None, limit: int = 20, db_path: str = None) -> list:
    conn = get_connection(db_path)
    sql = ("SELECT r.*, f.facility_name, f.city, f.state, f.website_url, f.phone_primary "
           "FROM review_queue r LEFT JOIN facilities f ON r.location_id = f.location_id "
           "WHERE r.status = 'pending'")
    params = []
    if review_type:
        sql += " AND r.review_type = ?"
        params.append(review_type)
    sql += " ORDER BY r.priority ASC, r.created_at ASC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def insert_change_log(data: dict, db_path: str = None) -> int:
    return _insert_row("change_log", data, "change_id", db_path)


def get_changes_since(since_date: str, location_id: int = None, db_path: str = None) -> list:
    conn = get_connection(db_path)
    sql = ("SELECT cl.*, f.facility_name, f.city, f.state "
           "FROM change_log cl LEFT JOIN facilities f ON cl.location_id = f.location_id "
           "WHERE cl.detected_at >= ?")
    params = [since_date]
    if location_id:
        sql += " AND cl.location_id = ?"
        params.append(location_id)
    sql += " ORDER BY cl.detected_at DESC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def upsert_crawl_policy(domain: str, data: dict, db_path: str = None) -> None:
    conn = get_connection(db_path)
    existing = conn.execute("SELECT domain FROM crawl_policies WHERE domain = ?", (domain,)).fetchone()
    if existing:
        valid_columns = _get_table_columns(conn, "crawl_policies")
        cleaned = {k: v for k, v in data.items() if k in valid_columns and k != 'domain'}
        if cleaned:
            set_clause = ", ".join(f"{k} = ?" for k in cleaned)
            values = list(cleaned.values()) + [domain]
            conn.execute(f"UPDATE crawl_policies SET {set_clause} WHERE domain = ?", values)
            conn.commit()
    else:
        data["domain"] = domain
        _insert_row("crawl_policies", data, "domain", db_path)


def get_crawl_policy(domain: str, db_path: str = None) -> dict:
    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM crawl_policies WHERE domain = ?", (domain,)).fetchone()
    return dict(row) if row else None


def upsert_geo_cell(cell_id: str, data: dict, db_path: str = None) -> None:
    conn = get_connection(db_path)
    existing = conn.execute("SELECT cell_id FROM geo_cells WHERE cell_id = ?", (cell_id,)).fetchone()
    if existing:
        valid_columns = _get_table_columns(conn, "geo_cells")
        cleaned = {k: v for k, v in data.items() if k in valid_columns and k != 'cell_id'}
        if cleaned:
            set_clause = ", ".join(f"{k} = ?" for k in cleaned)
            values = list(cleaned.values()) + [cell_id]
            conn.execute(f"UPDATE geo_cells SET {set_clause} WHERE cell_id = ?", values)
            conn.commit()
    else:
        data["cell_id"] = cell_id
        _insert_row("geo_cells", data, "cell_id", db_path)


def rebuild_fts_index(db_path: str = None) -> None:
    conn = get_connection(db_path)
    conn.execute("DELETE FROM facilities_fts")
    conn.execute("""
        INSERT INTO facilities_fts(facility_name, normalized_name, city, state, specialties, facility_type)
        SELECT COALESCE(facility_name, ''),
               COALESCE(normalized_name, ''),
               COALESCE(city, ''),
               COALESCE(state, ''),
               COALESCE(specialties, ''),
               COALESCE(facility_type, '')
        FROM facilities WHERE status != 'merged'
    """)
    conn.commit()


def search_facilities_fts(query: str, limit: int = 50, db_path: str = None) -> list:
    conn = get_connection(db_path)
    # Search FTS table, then match back to facilities by name
    rows = conn.execute("""
        SELECT f.* FROM facilities f
        WHERE f.status != 'merged'
          AND (f.facility_name LIKE ? OR f.normalized_name LIKE ?
               OR f.city LIKE ? OR f.specialties LIKE ?)
        ORDER BY f.facility_name
        LIMIT ?
    """, (f'%{query}%', f'%{query}%', f'%{query}%', f'%{query}%', limit)).fetchall()
    if rows:
        return [dict(r) for r in rows]
    # Fallback: try FTS MATCH (for single-word queries)
    try:
        rows = conn.execute("""
            SELECT facility_name, city, state, facility_type
            FROM facilities_fts WHERE facilities_fts MATCH ?
            LIMIT ?
        """, (query, limit)).fetchall()
        if rows:
            # Re-fetch full records by matching name
            results = []
            for r in rows:
                full = conn.execute(
                    "SELECT * FROM facilities WHERE facility_name = ? LIMIT 1",
                    (r[0],)).fetchone()
                if full:
                    results.append(dict(full))
            return results
    except Exception:
        pass
    return []


def get_facilities_for_recrawl(batch_size: int = 200, db_path: str = None) -> list:
    conn = get_connection(db_path)
    rows = conn.execute("""
        SELECT * FROM facilities
        WHERE status = 'active'
        AND website_url IS NOT NULL AND website_url != ''
        AND (next_crawl_at IS NULL OR next_crawl_at <= datetime('now'))
        ORDER BY crawl_priority ASC, next_crawl_at ASC
        LIMIT ?
    """, (batch_size,)).fetchall()
    return [dict(r) for r in rows]
