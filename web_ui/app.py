"""
Complete Web UI — No terminal needed. Everything from browser.
Start: python3 run.py
"""
import sys, os, json, time, threading
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, render_template, request, jsonify, send_file
from database import (init_db, get_connection, get_stats, get_facilities,
                       search_facilities_fts, rebuild_fts_index)

app = Flask(__name__, template_folder='templates', static_folder='static')
app.secret_key = 'healthcare-discovery-2024'

# ── Pipeline State (shared across threads) ───────────────────────────────
pipeline_state = {
    "running": False, "current_step": "", "step_number": 0,
    "total_steps": 8, "progress_pct": 0, "logs": [],
    "started_at": None, "eta_seconds": 0, "error": None,
}

def _log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    pipeline_state["logs"].append(f"[{ts}] {msg}")
    if len(pipeline_state["logs"]) > 500:
        pipeline_state["logs"] = pipeline_state["logs"][-300:]

def _step(num, total, name, pct):
    pipeline_state.update(step_number=num, total_steps=total, current_step=name, progress_pct=pct)
    if pipeline_state["started_at"] and num > 1:
        elapsed = time.time() - pipeline_state["started_at"]
        avg_per_step = elapsed / (num - 1)
        pipeline_state["eta_seconds"] = int(avg_per_step * (total - num + 1))
    _log(f"Step {num}/{total}: {name}")


# ── Full Pipeline (background thread) ───────────────────────────────────
def _run_pipeline(states, resolve_limit, skip_supplemental=False):
    pipeline_state.update(running=True, started_at=time.time(), logs=[], error=None, progress_pct=0)
    T = 8
    _log(f"Pipeline started | states={states} | resolve_limit={resolve_limit} | skip_supp={skip_supplemental}")
    try:
        _step(1, T, "Importing CMS hospitals (national backbone)...", 2)
        try:
            from connectors.cms_connector import import_all_hospitals
            from engines.geo_discovery import run_cms_import
            # Hook into CMS fetch to show download progress
            _log("  Downloading from CMS API...")
            import connectors.cms_connector as _cms
            _orig_fetch = _cms.fetch_cms_hospitals
            def _cms_progress_fetch(limit=500, offset=0):
                result = _orig_fetch(limit, offset)
                pipeline_state.update(current_step=f"CMS: downloaded {offset + len(result):,} hospitals...")
                return result
            _cms.fetch_cms_hospitals = _cms_progress_fetch
            s = run_cms_import()
            _cms.fetch_cms_hospitals = _orig_fetch  # restore
            pipeline_state["progress_pct"] = 6
            _log(f"  -> {s.get('new_facilities',0):,} new / {s.get('total_fetched',0):,} total hospitals")
        except Exception as e:
            _log(f"  CMS error: {e}")

        state_label = ', '.join(states) if states else 'all states'
        if skip_supplemental:
            _step(2, T, "Supplemental datasets — SKIPPED (checkbox)", 15)
            _log("  -> Skipped (faster mode)")
        else:
            # Known approximate record counts per dataset for progress estimation
            DATASET_SIZES = {"dialysis": 7600, "hospice": 5500, "home_health": 11000, "nursing_homes": 15000}
            try:
                from connectors.supplemental import import_government_dataset, GOVERNMENT_DATASETS
                datasets = list(GOVERNMENT_DATASETS.keys())
                total_supp_new = 0
                total_expected = sum(DATASET_SIZES.get(k, 5000) for k in datasets)
                cumulative_fetched = 0

                for di, ds_key in enumerate(datasets):
                    ds_name = GOVERNMENT_DATASETS[ds_key]["name"]
                    expected = DATASET_SIZES.get(ds_key, 5000)
                    _log(f"  [{di+1}/{len(datasets)}] Downloading {ds_name} (~{expected:,} records)...")

                    def _progress(fetched, new, name):
                        nonlocal cumulative_fetched
                        total_so_far = cumulative_fetched + fetched
                        pct = 7 + int(8 * total_so_far / max(total_expected, 1))
                        pipeline_state.update(
                            progress_pct=min(pct, 15),
                            current_step=f"Govt data: {name} — {fetched:,} downloaded, {new} new for your state"
                        )

                    try:
                        s = import_government_dataset(ds_key, states=states, progress_callback=_progress)
                        cumulative_fetched += s.get("total_fetched", 0)
                        new = s.get("new_facilities", 0)
                        skipped = s.get("skipped_state", 0)
                        total_supp_new += new
                        _log(f"    -> {new} new, {skipped:,} skipped (wrong state), {s.get('total_fetched',0):,} downloaded")
                    except Exception as e:
                        _log(f"    -> ERROR: {e}")
                        cumulative_fetched += DATASET_SIZES.get(ds_key, 0)

                _log(f"  Supplemental total: {total_supp_new} new facilities")
            except Exception as e:
                _log(f"  Supplemental error: {e}")

        state_label = ', '.join(states) if states else 'all'
        _step(3, T, f"Importing NPPES providers ({state_label})...", 16)
        try:
            from connectors.nppes_connector import fetch_providers_by_state
            import connectors.nppes_connector as _npi
            _orig_search = _npi.search_npi
            _npi_calls = [0]
            def _npi_progress(*args, **kwargs):
                _npi_calls[0] += 1
                tax = kwargs.get('taxonomy_description', '')
                skip = kwargs.get('skip', 0)
                pipeline_state.update(current_step=f"NPPES: {tax} (page {skip//200 + 1})... [{_npi_calls[0]} API calls]")
                return _orig_search(*args, **kwargs)
            _npi.search_npi = _npi_progress
            from engines.geo_discovery import run_nppes_import
            s = run_nppes_import(states=states)
            _npi.search_npi = _orig_search
            pipeline_state["progress_pct"] = 24
            _log(f"  -> {s.get('new_facilities',0):,} new / {s.get('total_fetched',0):,} fetched")
        except Exception as e:
            _log(f"  NPPES error: {e}")

        _step(4, T, "Discovering facilities via Google...", 25)
        try:
            from engines.geo_discovery import generate_crawl_plan, run_serper_discovery
            # Pre-calculate total jobs for progress
            plan = generate_crawl_plan(states=states)
            total_jobs = len(plan)
            _log(f"  {total_jobs} searches planned")

            # Hook into discover to show per-job progress
            import connectors.serper_connector as _serp
            _orig_discover = _serp.discover_facilities_in_area
            _serp_count = [0, 0]  # [jobs_done, facilities_found]
            def _serp_progress(category, city, state, num_results=100):
                result = _orig_discover(category, city, state, num_results)
                _serp_count[0] += 1
                _serp_count[1] += len(result) if result else 0
                pct = 25 + int(25 * _serp_count[0] / max(total_jobs, 1))
                pipeline_state.update(
                    progress_pct=min(pct, 50),
                    current_step=f"Google: {category} in {city}, {state} ({_serp_count[0]}/{total_jobs}) — {_serp_count[1]:,} found"
                )
                return result
            _serp.discover_facilities_in_area = _serp_progress
            s = run_serper_discovery(states=states, delay=1.0)
            _serp.discover_facilities_in_area = _orig_discover
            pipeline_state["progress_pct"] = 50
            _log(f"  -> {s.get('new_facilities',0):,} new / {s.get('total_found',0):,} found in {total_jobs} searches")
        except Exception as e:
            _log(f"  Serper error: {e}")

        _step(5, T, "Normalizing data...", 52)
        try:
            from engines.normalization import normalize_all_facilities
            # Get total count for progress
            conn = get_connection()
            total_fac = conn.execute("SELECT COUNT(*) FROM facilities WHERE status != 'merged'").fetchone()[0]
            _log(f"  Normalizing {total_fac:,} facilities...")
            # Hook into update_facility for progress
            from database import update_facility as _orig_update
            _norm_count = [0]
            import database as _db
            _real_update = _db.update_facility
            def _norm_progress(lid, data, db_path=None):
                _real_update(lid, data, db_path)
                _norm_count[0] += 1
                if _norm_count[0] % 500 == 0:
                    pct = 52 + int(8 * _norm_count[0] / max(total_fac, 1))
                    pipeline_state.update(progress_pct=min(pct, 60), current_step=f"Normalizing: {_norm_count[0]:,}/{total_fac:,} facilities...")
            _db.update_facility = _norm_progress
            s = normalize_all_facilities()
            _db.update_facility = _real_update
            pipeline_state["progress_pct"] = 60
            total_fields = sum(s.get(k, 0) for k in ['names_normalized','addresses_normalized','phones_normalized','urls_normalized'])
            _log(f"  -> {s.get('total_processed',0):,} processed, {total_fields:,} fields updated")
        except Exception as e:
            _log(f"  Normalize error: {e}")

        _step(6, T, f"Finding official websites (limit={resolve_limit})...", 62)
        try:
            from connectors.serper_connector import resolve_website
            from engines.website_resolution import score_website_candidate
            from database import update_facility
            from utils.helpers import extract_domain, normalize_domain

            # Find facilities needing websites
            conn = get_connection()
            sql = "SELECT location_id, facility_name, city, state, phone_primary FROM facilities WHERE status != 'merged' AND (website_url IS NULL OR website_url = '') ORDER BY entity_confidence DESC"
            if resolve_limit and resolve_limit > 0:
                sql += f" LIMIT {resolve_limit}"
            rows = conn.execute(sql).fetchall()
            to_resolve = [dict(r) for r in rows]
            total_r = len(to_resolve)
            _log(f"  {total_r} facilities need websites")

            resolved = 0
            for ri, fac in enumerate(to_resolve):
                try:
                    cands = resolve_website(fac["facility_name"], fac.get("city",""), fac.get("state",""), fac.get("phone_primary",""))
                    if cands:
                        scored = sorted([(c, score_website_candidate(c, fac)) for c in cands], key=lambda x: -x[1])
                        best, best_s = scored[0]
                        if best_s > 0.4:
                            url = best.get("url","") or best.get("link","")
                            dom = best.get("domain","") or extract_domain(url) or normalize_domain(url)
                            update_facility(fac["location_id"], {"website_url": url, "website_domain": dom, "website_confidence": round(best_s, 4)})
                            resolved += 1
                            _log(f"  [{ri+1}/{total_r}] {fac['facility_name'][:30]} -> {dom} ({best_s:.2f})")
                        else:
                            _log(f"  [{ri+1}/{total_r}] {fac['facility_name'][:30]} -> no match ({best_s:.2f})")
                    else:
                        _log(f"  [{ri+1}/{total_r}] {fac['facility_name'][:30]} -> no candidates")
                except Exception as e:
                    _log(f"  [{ri+1}/{total_r}] ERROR: {e}")
                pct = 62 + int(18 * (ri+1) / max(total_r, 1))
                pipeline_state.update(progress_pct=min(pct, 80), current_step=f"Websites: {ri+1}/{total_r} ({resolved} found)")
                import time as _t; _t.sleep(0.3)
            _log(f"  -> {resolved}/{total_r} websites found")
        except Exception as e:
            _log(f"  Website resolution error: {e}")

        _step(7, T, "Scoring confidence...", 82)
        try:
            from engines.scoring import score_all_facilities
            s = score_all_facilities()
            pipeline_state["progress_pct"] = 90
            _log(f"  -> {s.get('scored',0):,} scored")
        except Exception as e:
            _log(f"  Scoring error: {e}")

        _step(8, T, "Exporting...", 95)
        try:
            from export.exporter import get_export_data, export_all_formats
            data = get_export_data()
            if data:
                export_all_formats(data, "healthcare_facilities")
                _log(f"  -> {len(data)} records exported")
        except Exception as e:
            _log(f"  Export error: {e}")

        try:
            rebuild_fts_index()
        except Exception:
            pass

        pipeline_state["progress_pct"] = 100
        pipeline_state["current_step"] = "Complete!"
        db = get_stats()
        _log(f"\n{'='*50}")
        _log(f"DONE! {db.get('total_facilities',0):,} facilities | "
             f"{db.get('facilities_with_website',0):,} with website | "
             f"{int(time.time()-pipeline_state['started_at'])}s")
        _log(f"{'='*50}")

    except Exception as e:
        pipeline_state["error"] = str(e)
        _log(f"FATAL: {e}")
    finally:
        pipeline_state["running"] = False


# ── Resolve Only (background thread) ─────────────────────────────────────
def _run_resolve_only(state, limit):
    pipeline_state.update(running=True, started_at=time.time(), logs=[], error=None, progress_pct=0)
    state_label = state if state else "all states"
    _log(f"Website resolution started | state={state_label} | limit={limit}")
    try:
        _step(1, 3, f"Finding facilities without websites ({state_label}, limit={'ALL' if limit==0 else limit})...", 10)
        conn = get_connection()
        base_sql = ("SELECT location_id, facility_name, city, state, phone_primary "
                     "FROM facilities WHERE status != 'merged' "
                     "AND (website_url IS NULL OR website_url = '') ")
        params = []
        if state:
            base_sql += "AND UPPER(state) = ? "
            params.append(state.upper())
        base_sql += "ORDER BY entity_confidence DESC"
        if limit and limit > 0:
            base_sql += " LIMIT ?"
            params.append(limit)
        rows = conn.execute(base_sql, params).fetchall()

        facilities = [dict(r) for r in rows]
        total = len(facilities)
        _log(f"  -> {total} facilities need websites")

        if total == 0:
            _step(3, 3, "No facilities need websites!", 100)
            _log("All facilities already have websites or none found for this state.")
            pipeline_state["running"] = False
            return

        _step(2, 3, f"Resolving websites (0/{total})...", 20)
        resolved = 0
        errors = 0

        from connectors.serper_connector import resolve_website
        from engines.website_resolution import score_website_candidate
        from database import update_facility
        from utils.helpers import extract_domain, normalize_domain

        for i, fac in enumerate(facilities):
            loc_id = fac["location_id"]
            name = fac.get("facility_name", "")
            city = fac.get("city", "")
            fac_state = fac.get("state", "")
            phone = fac.get("phone_primary", "")

            try:
                candidates = resolve_website(name, city, fac_state, phone)
                if candidates:
                    scored = []
                    for c in candidates:
                        s = score_website_candidate(c, fac)
                        scored.append((c, s))
                    scored.sort(key=lambda x: x[1], reverse=True)
                    best, best_score = scored[0]

                    if best_score > 0.4:
                        best_url = best.get("url", "") or best.get("link", "")
                        best_domain = best.get("domain", "") or extract_domain(best_url) or normalize_domain(best_url)
                        update_facility(loc_id, {
                            "website_url": best_url,
                            "website_domain": best_domain,
                            "website_confidence": round(best_score, 4),
                        })
                        resolved += 1
                        _log(f"  [{i+1}/{total}] {name[:30]} -> {best_domain} (score={best_score:.2f})")
                    else:
                        _log(f"  [{i+1}/{total}] {name[:30]} -> no good match (best={best_score:.2f})")
                else:
                    _log(f"  [{i+1}/{total}] {name[:30]} -> no candidates")
            except Exception as e:
                errors += 1
                _log(f"  [{i+1}/{total}] {name[:30]} -> ERROR: {e}")

            pct = 20 + int(70 * (i + 1) / total)
            pipeline_state["progress_pct"] = pct
            pipeline_state["current_step"] = f"Resolving websites ({i+1}/{total})..."
            time.sleep(0.5)

        _step(3, 3, "Scoring updated facilities...", 95)
        try:
            from engines.scoring import score_all_facilities
            score_all_facilities()
        except Exception:
            pass

        pipeline_state["progress_pct"] = 100
        pipeline_state["current_step"] = "Complete!"
        _log(f"\n{'='*50}")
        _log(f"DONE! Resolved {resolved}/{total} websites | Errors: {errors}")
        _log(f"Time: {int(time.time()-pipeline_state['started_at'])}s")
        _log(f"{'='*50}")

    except Exception as e:
        pipeline_state["error"] = str(e)
        _log(f"FATAL: {e}")
    finally:
        pipeline_state["running"] = False


# ── Routes ───────────────────────────────────────────────────────────────

@app.route('/')
def index():
    init_db()
    stats = get_stats()
    total = stats.get('total_facilities', 0)
    with_web = stats.get('facilities_with_website', 0)
    return render_template('index.html',
        total=total, with_website=with_web, without_website=total - with_web,
        coverage=round(with_web/total*100, 1) if total else 0,
        organizations=stats.get('total_organizations', 0),
        source_records=stats.get('total_source_records', 0),
        by_state=dict(list(stats.get('facilities_by_state', {}).items())[:20]),
        by_type=stats.get('facilities_by_type', {}),
        pipeline=pipeline_state)

@app.route('/pipeline/start', methods=['POST'])
def start_pipeline():
    if pipeline_state["running"]:
        return jsonify({"error": "Already running"}), 400
    data = request.json or {}
    raw_states = data.get('states')
    states = None
    if raw_states:
        if isinstance(raw_states, str):
            states = [s.strip().upper() for s in raw_states.split(',') if s.strip()]
        elif isinstance(raw_states, list):
            states = [s.strip().upper() for s in raw_states if s and s.strip()]
        if states:
            print(f"[pipeline] States filter: {states}")
        else:
            states = None
            print(f"[pipeline] No states filter — running for ALL states")
    else:
        print(f"[pipeline] No states provided — running for ALL states")
    resolve_limit = int(data.get('resolve_limit', 50))
    skip_supp = data.get('skip_supplemental', False)
    threading.Thread(target=_run_pipeline, args=(states, resolve_limit, skip_supp), daemon=True).start()
    return jsonify({"status": "started"})

@app.route('/pipeline/resolve-only', methods=['POST'])
def resolve_only():
    if pipeline_state["running"]:
        return jsonify({"error": "Already running"}), 400
    data = request.json or {}
    state = data.get('state')  # single state or None
    limit = int(data.get('limit', 50))
    threading.Thread(target=_run_resolve_only, args=(state, limit), daemon=True).start()
    return jsonify({"status": "started"})

@app.route('/pipeline/status')
def pipeline_status():
    elapsed = int(time.time() - pipeline_state["started_at"]) if pipeline_state["started_at"] and pipeline_state["running"] else 0
    return jsonify({
        "running": pipeline_state["running"],
        "step": pipeline_state["current_step"],
        "step_number": pipeline_state["step_number"],
        "total_steps": pipeline_state["total_steps"],
        "progress": pipeline_state["progress_pct"],
        "elapsed": elapsed,
        "eta": pipeline_state.get("eta_seconds", 0),
        "logs": pipeline_state["logs"][-50:],
        "error": pipeline_state["error"],
    })

@app.route('/facilities')
def facilities_page():
    state = request.args.get('state', '')
    ftype = request.args.get('type', '')
    website = request.args.get('website', '')
    q = request.args.get('q', '')
    page = int(request.args.get('page', 1))
    per_page = 50
    conn = get_connection()

    if q:
        results = search_facilities_fts(q, limit=500)
        # Apply website filter on search results too
        if website == 'yes':
            results = [r for r in results if r.get('website_url')]
        elif website == 'no':
            results = [r for r in results if not r.get('website_url')]
        total = len(results)
        facilities = results[(page-1)*per_page:page*per_page]
    else:
        where = ["status != 'merged'"]
        params = []
        if state:
            where.append("UPPER(state) = ?"); params.append(state.upper())
        if ftype:
            where.append("facility_type = ?"); params.append(ftype)
        if website == 'yes':
            where.append("website_url IS NOT NULL AND website_url != ''")
        elif website == 'no':
            where.append("(website_url IS NULL OR website_url = '')")
        w = " AND ".join(where)
        total = conn.execute(f"SELECT COUNT(*) FROM facilities WHERE {w}", params).fetchone()[0]
        params += [per_page, (page-1)*per_page]
        rows = conn.execute(f"SELECT * FROM facilities WHERE {w} ORDER BY location_id LIMIT ? OFFSET ?", params).fetchall()
        facilities = [dict(r) for r in rows]

    states_list = [r[0] for r in conn.execute("SELECT DISTINCT state FROM facilities WHERE state IS NOT NULL AND state != '' ORDER BY state").fetchall()]
    types_list = [r[0] for r in conn.execute("SELECT DISTINCT facility_type FROM facilities WHERE facility_type IS NOT NULL AND facility_type != '' ORDER BY facility_type").fetchall()]
    return render_template('facilities.html', facilities=facilities, total=total, page=page,
        total_pages=max(1,(total+per_page-1)//per_page), states=states_list, types=types_list,
        current_state=state, current_type=ftype, current_website=website, search=q)

@app.route('/facilities/<int:fid>')
def facility_detail(fid):
    conn = get_connection()
    row = conn.execute("SELECT * FROM facilities WHERE location_id = ?", (fid,)).fetchone()
    if not row: return "Not found", 404
    sources = [dict(r) for r in conn.execute("SELECT * FROM source_records WHERE matched_location_id = ?", (fid,)).fetchall()]
    return render_template('detail.html', f=dict(row), sources=sources)

@app.route('/map')
def map_page():
    return render_template('map.html')

@app.route('/api/map-data')
def map_data():
    state = request.args.get('state', '')
    conn = get_connection()
    sql = "SELECT location_id, facility_name, lat, lng, facility_type, city, state, website_url FROM facilities WHERE lat IS NOT NULL AND lng IS NOT NULL AND status != 'merged'"
    params = []
    if state:
        sql += " AND UPPER(state) = ?"; params.append(state.upper())
    sql += " LIMIT 5000"
    return jsonify([{"id":r[0],"name":r[1],"lat":r[2],"lng":r[3],"type":r[4] or "","city":r[5] or "","state":r[6] or "","web":bool(r[7])} for r in conn.execute(sql, params).fetchall()])

@app.route('/export')
def export_page():
    conn = get_connection()
    states = [r[0] for r in conn.execute("SELECT DISTINCT state FROM facilities WHERE state IS NOT NULL AND state != '' ORDER BY state").fetchall()]
    return render_template('export.html', states=states)

@app.route('/export/download')
def export_download():
    state = request.args.get('state', '')
    fmt = request.args.get('format', 'csv')
    from export.exporter import get_export_data, export_csv, export_xlsx, export_json
    filters = {'state': state} if state else None
    data = get_export_data(filters=filters)
    if not data: return "No data", 404
    base = f"{state}_facilities" if state else "healthcare_facilities"
    fn = {"xlsx": export_xlsx, "json": export_json}.get(fmt, export_csv)
    path = fn(data, filename=f"{base}.{fmt}")
    return send_file(path, as_attachment=True) if path and os.path.exists(path) else ("Failed", 500)

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
