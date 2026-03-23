"""Monitoring and alerting for source health, crawl failures, coverage."""
import sys, os, json, time
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection, get_stats

ALERT_THRESHOLDS = {
    "crawl_failure_rate_pct": 20, "coverage_drop_pct": 5,
    "stale_records_pct": 30, "error_rate_per_hour": 50,
}

def _init_alerts_table():
    conn = get_connection()
    conn.execute("""CREATE TABLE IF NOT EXISTS monitoring_alerts (
        alert_id INTEGER PRIMARY KEY AUTOINCREMENT, check_type TEXT, severity TEXT,
        message TEXT, details_json TEXT, acknowledged BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.commit()

def store_alert(check_type, severity, message, details=None):
    _init_alerts_table()
    conn = get_connection()
    conn.execute("INSERT INTO monitoring_alerts (check_type, severity, message, details_json) VALUES (?, ?, ?, ?)",
                 (check_type, severity, message, json.dumps(details, default=str) if details else None))
    conn.commit()

def get_recent_alerts(limit=50, unacknowledged_only=False):
    _init_alerts_table()
    conn = get_connection()
    sql = "SELECT * FROM monitoring_alerts"
    if unacknowledged_only:
        sql += " WHERE acknowledged = FALSE"
    sql += " ORDER BY created_at DESC LIMIT ?"
    return [dict(r) for r in conn.execute(sql, (limit,)).fetchall()]

def check_crawl_health():
    conn = get_connection()
    since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
    total = conn.execute("SELECT COUNT(*) FROM crawl_results WHERE crawled_at >= ?", (since,)).fetchone()[0]
    failed = conn.execute("SELECT COUNT(*) FROM crawl_results WHERE crawled_at >= ? AND (status_code >= 400 OR status_code = 0)", (since,)).fetchone()[0]
    rate = (failed / total * 100) if total > 0 else 0
    status = "ok" if rate < ALERT_THRESHOLDS["crawl_failure_rate_pct"] else "warning" if rate < 50 else "critical"
    alerts = []
    if rate >= ALERT_THRESHOLDS["crawl_failure_rate_pct"]:
        alerts.append(f"Crawl failure rate: {rate:.1f}% (threshold: {ALERT_THRESHOLDS['crawl_failure_rate_pct']}%)")
    return {"status": status, "total_crawls_24h": total, "failed_24h": failed, "failure_rate_pct": round(rate, 1), "alerts": alerts}

def check_source_health():
    conn = get_connection()
    sources = {}
    for src in ["cms", "nppes", "serper"]:
        row = conn.execute("SELECT MAX(fetched_at) FROM source_records WHERE source_type = ?", (src,)).fetchone()
        count = conn.execute("SELECT COUNT(*) FROM source_records WHERE source_type = ?", (src,)).fetchone()[0]
        sources[src] = {"last_fetch": row[0] if row else "never", "total_records": count}
    return {"sources": sources, "overall_status": "ok"}

def check_coverage_health(state=None):
    conn = get_connection()
    sql = "SELECT COUNT(*) FROM facilities WHERE status != 'merged'"
    params = []
    if state:
        sql += " AND UPPER(state) = ?"
        params.append(state.upper())
    total = conn.execute(sql, params).fetchone()[0]
    web_sql = sql + " AND website_url IS NOT NULL AND website_url != ''"
    with_web = conn.execute(web_sql, params).fetchone()[0]
    pct = round(with_web / total * 100, 1) if total else 0
    return {"total": total, "with_website": with_web, "coverage_pct": pct, "alerts": []}

def check_data_freshness():
    conn = get_connection()
    now = datetime.utcnow()
    buckets = {"<7d": 0, "7-30d": 0, "30-90d": 0, ">90d": 0, "never": 0}
    rows = conn.execute("SELECT last_verified_at FROM facilities WHERE status = 'active'").fetchall()
    for row in rows:
        if not row[0]:
            buckets["never"] += 1
        else:
            try:
                dt = datetime.fromisoformat(row[0])
                age = (now - dt).days
                if age < 7: buckets["<7d"] += 1
                elif age < 30: buckets["7-30d"] += 1
                elif age < 90: buckets["30-90d"] += 1
                else: buckets[">90d"] += 1
            except Exception:
                buckets["never"] += 1
    total = sum(buckets.values())
    stale_pct = round((buckets[">90d"] + buckets["never"]) / total * 100, 1) if total else 0
    return {"freshness_buckets": buckets, "stale_pct": stale_pct, "alerts": []}

def check_database_health():
    conn = get_connection()
    stats = get_stats()
    db_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'healthcare_providers.db')
    db_size = round(os.path.getsize(db_path) / 1024 / 1024, 2) if os.path.exists(db_path) else 0
    return {"db_size_mb": db_size, "table_counts": {k: v for k, v in stats.items() if k.startswith("total_")}, "status": "ok"}

def run_all_health_checks():
    _init_alerts_table()
    return {
        "crawl": check_crawl_health(),
        "sources": check_source_health(),
        "coverage": check_coverage_health(),
        "freshness": check_data_freshness(),
        "database": check_database_health(),
        "overall_status": "ok",
    }

def get_monitoring_dashboard_data():
    report = run_all_health_checks()
    report["recent_alerts"] = get_recent_alerts(limit=20)
    return report

if __name__ == "__main__":
    report = run_all_health_checks()
    for k, v in report.items():
        if isinstance(v, dict):
            print(f"\n{k}: {v.get('status', 'n/a')}")
            for k2, v2 in v.items():
                if k2 != 'status':
                    print(f"  {k2}: {v2}")
