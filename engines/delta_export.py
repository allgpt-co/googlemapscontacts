"""Delta/incremental export — only changed records since a date."""
import sys, os, csv, json
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection, get_changes_since
from export.exporter import export_csv, export_json, export_xlsx, EXPORTS_DIR

def _ensure_dir():
    os.makedirs(EXPORTS_DIR, exist_ok=True)

def get_new_records_since(since_date, state=None, facility_type=None):
    conn = get_connection()
    sql = "SELECT * FROM facilities WHERE created_at >= ? AND status != 'merged'"
    params = [since_date]
    if state:
        sql += " AND UPPER(state) = ?"
        params.append(state.upper())
    if facility_type:
        sql += " AND facility_type = ?"
        params.append(facility_type)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]

def get_modified_records_since(since_date, state=None, facility_type=None):
    conn = get_connection()
    sql = "SELECT * FROM facilities WHERE updated_at >= ? AND created_at < ? AND status != 'merged'"
    params = [since_date, since_date]
    if state:
        sql += " AND UPPER(state) = ?"
        params.append(state.upper())
    if facility_type:
        sql += " AND facility_type = ?"
        params.append(facility_type)
    return [dict(r) for r in conn.execute(sql, params).fetchall()]

def get_delta_records(since_date, state=None, facility_type=None):
    new = get_new_records_since(since_date, state, facility_type)
    modified = get_modified_records_since(since_date, state, facility_type)
    return {"new": new, "modified": modified, "total_new": len(new), "total_modified": len(modified)}

def export_delta(since_date, format="csv", state=None):
    _ensure_dir()
    delta = get_delta_records(since_date, state=state)
    all_records = []
    for r in delta["new"]:
        r["change_type"] = "new"
        all_records.append(r)
    for r in delta["modified"]:
        r["change_type"] = "modified"
        all_records.append(r)
    today = datetime.utcnow().strftime("%Y-%m-%d")
    filename = f"delta_{since_date}_to_{today}"
    filepath = None
    if format == "csv":
        filepath = export_csv(all_records, filename=f"{filename}.csv")
    elif format == "json":
        filepath = export_json(all_records, filename=f"{filename}.json")
    elif format == "xlsx":
        filepath = export_xlsx(all_records, filename=f"{filename}.xlsx")
    return {"filepath": filepath, "new_count": delta["total_new"],
            "modified_count": delta["total_modified"], "total": len(all_records)}

def export_changes_feed(since_date, format="json", state=None):
    _ensure_dir()
    changes = get_changes_since(since_date)
    if state:
        changes = [c for c in changes if (c.get("state") or "").upper() == state.upper()]
    today = datetime.utcnow().strftime("%Y-%m-%d")
    filepath = os.path.join(EXPORTS_DIR, f"changes_{since_date}_to_{today}.json")
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(changes, f, indent=2, default=str)
    return filepath

if __name__ == "__main__":
    delta = get_delta_records("2020-01-01")
    print(f"Delta: {delta['total_new']} new, {delta['total_modified']} modified")
