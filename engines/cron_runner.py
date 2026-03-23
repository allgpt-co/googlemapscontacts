"""Automated task scheduler for pipeline steps."""
import sys, os, time, json, signal
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import init_db, get_connection, rebuild_fts_index

SCHEDULE_CONFIG = {
    "cms_refresh": {"interval_hours": 168, "enabled": True, "description": "Weekly CMS hospital refresh"},
    "nppes_refresh": {"interval_hours": 720, "enabled": True, "description": "Monthly NPPES refresh"},
    "website_resolution": {"interval_hours": 24, "enabled": True, "batch_size": 200, "description": "Daily resolve missing websites"},
    "recrawl": {"interval_hours": 24, "enabled": True, "batch_size": 100, "description": "Daily recrawl due facilities"},
    "scoring": {"interval_hours": 24, "enabled": True, "description": "Daily scoring refresh"},
    "deduplication": {"interval_hours": 168, "enabled": True, "description": "Weekly dedup scan"},
    "fts_rebuild": {"interval_hours": 6, "enabled": True, "description": "Rebuild search index every 6h"},
    "validation": {"interval_hours": 168, "enabled": False, "batch_size": 500, "description": "Weekly website validation"},
}

def _init_schedule_table():
    conn = get_connection()
    conn.execute("""CREATE TABLE IF NOT EXISTS schedule_runs (
        run_id INTEGER PRIMARY KEY AUTOINCREMENT, task_name TEXT,
        status TEXT, started_at TIMESTAMP, completed_at TIMESTAMP,
        results_json TEXT, error_message TEXT)""")
    conn.commit()

def should_run(task_name):
    config = SCHEDULE_CONFIG.get(task_name)
    if not config or not config.get("enabled"):
        return False
    conn = get_connection()
    row = conn.execute(
        "SELECT completed_at FROM schedule_runs WHERE task_name = ? AND status = 'completed' ORDER BY completed_at DESC LIMIT 1",
        (task_name,)).fetchone()
    if not row or not row[0]:
        return True
    last = datetime.fromisoformat(row[0])
    return datetime.utcnow() - last > timedelta(hours=config["interval_hours"])

def run_task(task_name):
    _init_schedule_table()
    conn = get_connection()
    now = datetime.utcnow().isoformat()
    conn.execute("INSERT INTO schedule_runs (task_name, status, started_at) VALUES (?, 'running', ?)",
                 (task_name, now))
    conn.commit()
    run_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    try:
        result = _execute_task(task_name)
        conn.execute("UPDATE schedule_runs SET status='completed', completed_at=?, results_json=? WHERE run_id=?",
                     (datetime.utcnow().isoformat(), json.dumps(result, default=str), run_id))
        conn.commit()
        return result
    except Exception as e:
        conn.execute("UPDATE schedule_runs SET status='failed', completed_at=?, error_message=? WHERE run_id=?",
                     (datetime.utcnow().isoformat(), str(e)[:500], run_id))
        conn.commit()
        return {"error": str(e)}

def _execute_task(task_name):
    config = SCHEDULE_CONFIG.get(task_name, {})
    batch = config.get("batch_size", 200)
    if task_name == "cms_refresh":
        from engines.geo_discovery import run_cms_import
        return run_cms_import()
    elif task_name == "nppes_refresh":
        from engines.geo_discovery import run_nppes_import
        return run_nppes_import()
    elif task_name == "website_resolution":
        from engines.website_resolution import resolve_all_missing_websites
        return resolve_all_missing_websites(limit=batch)
    elif task_name == "recrawl":
        from engines.crawler import crawl_all_facilities
        return crawl_all_facilities(limit=batch)
    elif task_name == "scoring":
        from engines.scoring import score_all_facilities
        return score_all_facilities()
    elif task_name == "deduplication":
        from engines.deduplication import run_deduplication
        return run_deduplication(dry_run=True)
    elif task_name == "fts_rebuild":
        rebuild_fts_index()
        return {"status": "ok"}
    elif task_name == "validation":
        from engines.site_validator import validate_all_websites
        return validate_all_websites(limit=batch)
    return {"error": f"Unknown task: {task_name}"}

def run_due_tasks():
    _init_schedule_table()
    results = {"ran": [], "skipped": [], "errors": {}}
    for task_name in SCHEDULE_CONFIG:
        if should_run(task_name):
            print(f"[cron] Running: {task_name}")
            try:
                run_task(task_name)
                results["ran"].append(task_name)
            except Exception as e:
                results["errors"][task_name] = str(e)
        else:
            results["skipped"].append(task_name)
    return results

def run_daemon(check_interval_seconds=300):
    _init_schedule_table()
    print(f"[cron] Daemon started. Checking every {check_interval_seconds}s. Ctrl+C to stop.")
    running = True
    def _stop(sig, frame):
        nonlocal running
        running = False
        print("\n[cron] Shutting down...")
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    while running:
        results = run_due_tasks()
        if results["ran"]:
            print(f"[cron] Ran: {results['ran']}")
        time.sleep(check_interval_seconds)

def get_schedule_status():
    _init_schedule_table()
    conn = get_connection()
    status = []
    for task_name, config in SCHEDULE_CONFIG.items():
        row = conn.execute(
            "SELECT status, completed_at FROM schedule_runs WHERE task_name = ? ORDER BY completed_at DESC LIMIT 1",
            (task_name,)).fetchone()
        status.append({
            "name": task_name, "description": config.get("description", ""),
            "enabled": config.get("enabled", False), "interval_hours": config.get("interval_hours"),
            "last_run": row[1] if row else "never", "status": row[0] if row else "never_run",
        })
    return status

if __name__ == "__main__":
    _init_schedule_table()
    status = get_schedule_status()
    for s in status:
        print(f"  {s['name']:25s} enabled={s['enabled']} last={s['last_run']} status={s['status']}")
