#!/usr/bin/env python3
"""
US Healthcare Facility Discovery Platform
==========================================
Discovers, verifies, enriches, and exports US healthcare facility data.

Usage:
    python main.py discover --states CA TX NY --categories hospital urgent_care
    python main.py import-cms
    python main.py import-nppes --states CA TX
    python main.py resolve-websites --limit 100
    python main.py crawl --limit 50
    python main.py deduplicate --dry-run
    python main.py normalize
    python main.py score
    python main.py export --state CA --format csv xlsx json
    python main.py export --preset hospitals_california
    python main.py stats
    python main.py full-pipeline --states CA TX
    python main.py demo
"""

import argparse
import sys
import os
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import init_db, get_stats, get_connection

# ---------------------------------------------------------------------------
# Banner
# ---------------------------------------------------------------------------

BANNER = r"""
============================================
  US Healthcare Facility Discovery Platform
============================================
"""

# ---------------------------------------------------------------------------
# Lazy imports for engine modules
# ---------------------------------------------------------------------------
# We import inside functions so that missing engine modules (not yet
# implemented) only raise errors when the user actually invokes that
# subcommand, rather than on every startup.

def _import_geo_discovery():
    from engines.geo_discovery import (
        run_serper_discovery, run_cms_import, run_nppes_import,
        run_full_discovery, get_coverage_summary,
    )
    return {
        "run_serper_discovery": run_serper_discovery,
        "run_cms_import": run_cms_import,
        "run_nppes_import": run_nppes_import,
        "run_full_discovery": run_full_discovery,
        "get_coverage_summary": get_coverage_summary,
    }


def _import_website_resolution():
    from engines.website_resolution import resolve_all_missing_websites
    return {"resolve_all_missing_websites": resolve_all_missing_websites}


def _import_crawler():
    from engines.crawler import crawl_all_facilities
    return {"crawl_all_facilities": crawl_all_facilities}


def _import_deduplication():
    from engines.deduplication import run_deduplication
    return {"run_deduplication": run_deduplication}


def _import_normalization():
    from engines.normalization import normalize_all_facilities
    return {"normalize_all_facilities": normalize_all_facilities}


def _import_scoring():
    from engines.scoring import score_all_facilities, get_quality_report
    return {
        "score_all_facilities": score_all_facilities,
        "get_quality_report": get_quality_report,
    }


def _import_exporter():
    from export.exporter import (
        export_csv, export_xlsx, export_json, export_all_formats,
        get_export_data, export_preset, get_summary_stats, export_by_state,
        EXPORT_PRESETS,
    )
    return {
        "export_csv": export_csv,
        "export_xlsx": export_xlsx,
        "export_json": export_json,
        "export_all_formats": export_all_formats,
        "get_export_data": get_export_data,
        "export_preset": export_preset,
        "get_summary_stats": get_summary_stats,
        "export_by_state": export_by_state,
        "EXPORT_PRESETS": EXPORT_PRESETS,
    }


def _import_grid_discovery():
    from engines.grid_discovery import (
        run_grid_discovery, get_grid_stats, get_coverage_gaps, generate_grid_cells,
    )
    return {
        "run_grid_discovery": run_grid_discovery,
        "get_grid_stats": get_grid_stats,
        "get_coverage_gaps": get_coverage_gaps,
        "generate_grid_cells": generate_grid_cells,
    }


def _import_org_resolution():
    from engines.org_resolution import resolve_organizations, get_org_summary
    return {
        "resolve_organizations": resolve_organizations,
        "get_org_summary": get_org_summary,
    }


def _import_scheduler():
    from engines.scheduler import (
        schedule_recrawls, get_recrawl_queue, get_schedule_summary,
        mark_crawl_success, mark_crawl_failure,
    )
    return {
        "schedule_recrawls": schedule_recrawls,
        "get_recrawl_queue": get_recrawl_queue,
        "get_schedule_summary": get_schedule_summary,
        "mark_crawl_success": mark_crawl_success,
        "mark_crawl_failure": mark_crawl_failure,
    }


def _import_change_detection():
    from engines.change_detection import get_change_summary, get_change_feed, detect_closures
    return {
        "get_change_summary": get_change_summary,
        "get_change_feed": get_change_feed,
        "detect_closures": detect_closures,
    }


def _import_review_queue():
    from engines.review_queue import (
        auto_populate_review_queue, interactive_review, get_review_stats,
    )
    return {
        "auto_populate_review_queue": auto_populate_review_queue,
        "interactive_review": interactive_review,
        "get_review_stats": get_review_stats,
    }


def _import_compliance():
    from engines.compliance import get_compliance_report
    return {"get_compliance_report": get_compliance_report}


# ---------------------------------------------------------------------------
# Timing helper
# ---------------------------------------------------------------------------

def _format_elapsed(seconds):
    """Return a human-readable elapsed time string."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes = int(seconds // 60)
    secs = seconds % 60
    if minutes < 60:
        return f"{minutes}m {secs:.0f}s"
    hours = minutes // 60
    mins = minutes % 60
    return f"{hours}h {mins}m {secs:.0f}s"


def _print_step(step_num, total_steps, message):
    """Print a numbered step header."""
    print(f"\n[Step {step_num}/{total_steps}] {message}")
    print("-" * 50)


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def cmd_discover(args):
    """Run Serper-based facility discovery."""
    geo = _import_geo_discovery()

    states = args.states if args.states else None
    categories = args.categories if args.categories else None
    delay = args.delay

    if states:
        print(f"  States:     {', '.join(states)}")
    else:
        print("  States:     ALL (50 states + DC)")
    if categories:
        print(f"  Categories: {', '.join(categories)}")
    else:
        print("  Categories: ALL default healthcare categories")
    print(f"  Delay:      {delay}s between API calls")
    print("")

    start = time.time()
    stats = geo["run_serper_discovery"](
        states=states, categories=categories, delay=delay
    )
    elapsed = time.time() - start

    print(f"\n  -> Searched {stats.get('total_searched', 0):,} queries")
    print(f"  -> Found {stats.get('total_found', 0):,} raw results")
    print(f"  -> Inserted {stats.get('new_facilities', 0):,} new facilities")
    print(f"  -> Skipped {stats.get('duplicate_skipped', 0):,} duplicates")
    print(f"  -> Errors: {stats.get('errors', 0)}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_import_cms(args):
    """Import CMS hospital dataset."""
    geo = _import_geo_discovery()

    print("  Importing Medicare-certified hospitals from CMS...")
    print("")

    start = time.time()
    stats = geo["run_cms_import"]()
    elapsed = time.time() - start

    print(f"\n  -> Fetched {stats.get('total_fetched', 0):,} hospitals from CMS")
    print(f"  -> Inserted {stats.get('new_facilities', 0):,} new records")
    print(f"  -> Skipped {stats.get('duplicate_skipped', 0):,} duplicates")
    print(f"  -> Errors: {stats.get('errors', 0)}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_import_nppes(args):
    """Import NPPES/NPI provider data."""
    geo = _import_geo_discovery()

    states = args.states if args.states else None

    if states:
        print(f"  States: {', '.join(states)}")
    else:
        print("  States: ALL (50 states + DC)")
    print("")

    start = time.time()
    stats = geo["run_nppes_import"](states=states)
    elapsed = time.time() - start

    print(f"\n  -> States processed: {stats.get('states_processed', 0)}")
    print(f"  -> Fetched {stats.get('total_fetched', 0):,} provider records")
    print(f"  -> Inserted {stats.get('new_facilities', 0):,} new records")
    print(f"  -> Skipped {stats.get('duplicate_skipped', 0):,} duplicates")
    print(f"  -> Errors: {stats.get('errors', 0)}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_resolve_websites(args):
    """Resolve missing websites for facilities."""
    ws = _import_website_resolution()

    limit = args.limit
    min_confidence = args.min_confidence

    print(f"  Limit: {limit if limit else 'all'}")
    print(f"  Min confidence: {min_confidence}")
    print("")

    start = time.time()
    stats = ws["resolve_all_missing_websites"](
        limit=limit, min_confidence=min_confidence
    )
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Processed: {stats.get('processed', 0):,}")
        print(f"  -> Resolved:  {stats.get('resolved', 0):,}")
        print(f"  -> Failed:    {stats.get('failed', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_crawl(args):
    """Crawl facility websites for enrichment."""
    cr = _import_crawler()

    limit = args.limit
    delay = args.delay

    print(f"  Limit: {limit if limit else 'all'}")
    print(f"  Delay: {delay}s between crawls")
    print("")

    start = time.time()
    stats = cr["crawl_all_facilities"](limit=limit, delay=delay)
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Crawled:   {stats.get('crawled', 0):,}")
        print(f"  -> Succeeded: {stats.get('succeeded', 0):,}")
        print(f"  -> Failed:    {stats.get('failed', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_deduplicate(args):
    """Run deduplication on the facility database."""
    dd = _import_deduplication()

    dry_run = not args.merge

    print(f"  Mode: {'DRY RUN (show only)' if dry_run else 'MERGE duplicates'}")
    print("")

    start = time.time()
    stats = dd["run_deduplication"](dry_run=dry_run)
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Duplicate groups found: {stats.get('duplicate_groups', 0):,}")
        print(f"  -> Records affected:       {stats.get('records_affected', 0):,}")
        if not dry_run:
            print(f"  -> Merges performed:       {stats.get('merges_performed', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_normalize(args):
    """Normalize all data fields."""
    norm = _import_normalization()

    print("  Normalizing names, phones, addresses, domains...")
    print("")

    start = time.time()
    stats = norm["normalize_all_facilities"]()
    elapsed = time.time() - start

    if isinstance(stats, dict):
        total = stats.get('total_processed', 0)
        updated = sum(stats.get(k, 0) for k in [
            'names_normalized', 'addresses_normalized', 'phones_normalized',
            'urls_normalized', 'states_normalized', 'zips_normalized'])
        print(f"\n  -> Processed: {total:,}")
        print(f"  -> Fields updated: {updated:,}")
        print(f"  -> Errors: {stats.get('errors', 0)}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return stats


def cmd_score(args):
    """Score all facilities for confidence and quality."""
    sc = _import_scoring()

    print("  Scoring entity confidence and website confidence...")
    print("")

    start = time.time()
    stats = sc["score_all_facilities"]()
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Scored:    {stats.get('scored', 0):,}")
        print(f"  -> Avg entity confidence:  {stats.get('avg_entity_confidence', 0):.3f}")
        print(f"  -> Avg website confidence: {stats.get('avg_website_confidence', 0):.3f}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    # Print quality report
    print("\n  Quality Report:")
    print("  " + "-" * 40)
    report = sc["get_quality_report"]()
    if isinstance(report, dict):
        for key, value in report.items():
            label = key.replace("_", " ").title()
            if isinstance(value, float):
                print(f"    {label:30s}  {value:.3f}")
            else:
                print(f"    {label:30s}  {value}")

    return stats


def cmd_export(args):
    """Export facility data in various formats."""
    exp = _import_exporter()

    # Handle preset exports
    if args.preset:
        print(f"  Preset: {args.preset}")
        start = time.time()
        results = exp["export_preset"](args.preset)
        elapsed = time.time() - start
        print(f"  -> Elapsed: {_format_elapsed(elapsed)}")
        return results

    # Build filters from arguments
    filters = {}
    if args.state:
        filters["state"] = args.state
    if args.type:
        filters["facility_type"] = args.type
    if args.has_website:
        filters["has_website"] = True
    if args.min_confidence is not None:
        filters["min_confidence"] = args.min_confidence

    # Determine output formats
    formats = args.format if args.format else ["csv"]

    filter_desc = filters if filters else "none (all records)"
    print(f"  Filters: {filter_desc}")
    print(f"  Formats: {', '.join(formats)}")
    print("")

    start = time.time()

    # Fetch data
    data = exp["get_export_data"](filters=filters if filters else None)

    if not data:
        print("  -> No records match the given filters.")
        return {}

    print(f"  -> Retrieved {len(data):,} records")

    # Determine base filename
    if args.output:
        base_name = os.path.splitext(args.output)[0]
    elif args.state:
        base_name = f"{args.state.upper()}_facilities"
    else:
        base_name = "healthcare_facilities"

    results = {}

    for fmt in formats:
        fmt = fmt.lower().strip()
        filename = f"{base_name}.{fmt}"
        if fmt == "csv":
            results["csv"] = exp["export_csv"](data, filename=filename)
        elif fmt == "xlsx":
            results["xlsx"] = exp["export_xlsx"](data, filename=filename)
        elif fmt == "json":
            results["json"] = exp["export_json"](data, filename=filename)
        else:
            print(f"  -> Unknown format: {fmt}")

    elapsed = time.time() - start

    print(f"\n  -> Exported {len(data):,} records")
    for fmt, path in results.items():
        if path:
            try:
                size = os.path.getsize(path)
                size_str = f"{size / 1024:.1f} KB" if size < 1048576 else f"{size / 1048576:.1f} MB"
            except Exception:
                size_str = "?"
            print(f"     {fmt.upper():5s} -> {path}  ({size_str})")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    return results


def cmd_stats(args):
    """Show database statistics and quality report."""
    exp = _import_exporter()

    print("  Querying database statistics...\n")

    start = time.time()

    # Database-level stats
    db_stats = get_stats()
    elapsed_db = time.time() - start

    print("  " + "=" * 50)
    print("  DATABASE OVERVIEW")
    print("  " + "=" * 50)
    print(f"  Total facilities:          {db_stats.get('total_facilities', 0):>10,}")
    print(f"  Total organizations:       {db_stats.get('total_organizations', 0):>10,}")
    print(f"  Total source records:      {db_stats.get('total_source_records', 0):>10,}")
    print(f"  Total crawl results:       {db_stats.get('total_crawl_results', 0):>10,}")
    print(f"  Total website candidates:  {db_stats.get('total_website_candidates', 0):>10,}")
    print(f"  Total discovery jobs:      {db_stats.get('total_discovery_jobs', 0):>10,}")
    print(f"  With website:              {db_stats.get('facilities_with_website', 0):>10,}")
    print(f"  Without website:           {db_stats.get('facilities_without_website', 0):>10,}")

    # Facilities by state
    by_state = db_stats.get("facilities_by_state", {})
    if by_state:
        print("\n  Facilities by State (top 15):")
        for i, (state, count) in enumerate(by_state.items()):
            if i >= 15:
                break
            print(f"    {state:4s}  {count:>8,}")
        if len(by_state) > 15:
            print(f"    ... and {len(by_state) - 15} more states")

    # Facilities by type
    by_type = db_stats.get("facilities_by_type", {})
    if by_type:
        print("\n  Facilities by Type:")
        for ftype, count in by_type.items():
            label = ftype if ftype else "(unknown)"
            print(f"    {label:35s}  {count:>8,}")

    # Jobs by status
    by_job_status = db_stats.get("jobs_by_status", {})
    if by_job_status:
        print("\n  Discovery Jobs by Status:")
        for status, count in by_job_status.items():
            print(f"    {status:20s}  {count:>8,}")

    # Export-level summary stats
    print("")
    exp["get_summary_stats"]()

    elapsed = time.time() - start
    print(f"\n  -> Stats computed in {_format_elapsed(elapsed)}")

    return db_stats


def cmd_full_pipeline(args):
    """Run the complete discovery-to-export pipeline."""
    states = args.states if args.states else None
    categories = args.categories if args.categories else None

    if states:
        print(f"  States:     {', '.join(states)}")
    else:
        print("  States:     ALL (50 states + DC)")
    if categories:
        print(f"  Categories: {', '.join(categories)}")
    else:
        print("  Categories: ALL default healthcare categories")

    total_steps = 9
    pipeline_start = time.time()
    results = {}

    # Step 1: CMS Import
    _print_step(1, total_steps, "Importing CMS hospitals...")
    try:
        geo = _import_geo_discovery()
        stats = geo["run_cms_import"]()
        results["cms"] = stats
        print(f"  -> Found {stats.get('total_fetched', 0):,} hospitals")
        print(f"  -> Inserted {stats.get('new_facilities', 0):,} new records")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        traceback.print_exc()
        results["cms"] = {"error": str(exc)}

    # Step 2: NPPES Import
    _print_step(2, total_steps, "Importing NPPES data" +
                (f" for {', '.join(states)}..." if states else "..."))
    try:
        geo = _import_geo_discovery()
        stats = geo["run_nppes_import"](states=states)
        results["nppes"] = stats
        print(f"  -> Fetched {stats.get('total_fetched', 0):,} provider records")
        print(f"  -> Inserted {stats.get('new_facilities', 0):,} new records")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        traceback.print_exc()
        results["nppes"] = {"error": str(exc)}

    # Step 3: Serper Discovery
    _print_step(3, total_steps, "Running Serper geo discovery...")
    try:
        geo = _import_geo_discovery()
        stats = geo["run_serper_discovery"](states=states, categories=categories)
        results["serper"] = stats
        print(f"  -> Found {stats.get('total_found', 0):,} results")
        print(f"  -> Inserted {stats.get('new_facilities', 0):,} new facilities")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        traceback.print_exc()
        results["serper"] = {"error": str(exc)}

    # Step 4: Normalize
    _print_step(4, total_steps, "Normalizing data fields...")
    try:
        norm = _import_normalization()
        stats = norm["normalize_all_facilities"]()
        results["normalize"] = stats
        if isinstance(stats, dict):
            print(f"  -> Updated {stats.get('updated', 0):,} records")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        print("  -> (normalization engine not yet implemented, skipping)")
        results["normalize"] = {"error": str(exc)}

    # Step 5: Deduplicate
    _print_step(5, total_steps, "Running deduplication (dry run)...")
    try:
        dd = _import_deduplication()
        stats = dd["run_deduplication"](dry_run=True)
        results["deduplicate"] = stats
        if isinstance(stats, dict):
            print(f"  -> Found {stats.get('duplicate_groups', 0):,} duplicate groups")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        print("  -> (deduplication engine not yet implemented, skipping)")
        results["deduplicate"] = {"error": str(exc)}

    # Step 6: Resolve Websites
    _print_step(6, total_steps, "Resolving missing websites...")
    try:
        ws = _import_website_resolution()
        stats = ws["resolve_all_missing_websites"](limit=None, min_confidence=0.4)
        results["website_resolution"] = stats
        if isinstance(stats, dict):
            print(f"  -> Resolved {stats.get('resolved', 0):,} websites")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        print("  -> (website resolution engine not yet implemented, skipping)")
        results["website_resolution"] = {"error": str(exc)}

    # Step 7: Crawl
    _print_step(7, total_steps, "Crawling facility websites...")
    try:
        cr = _import_crawler()
        stats = cr["crawl_all_facilities"](limit=100, delay=2.0)
        results["crawl"] = stats
        if isinstance(stats, dict):
            print(f"  -> Crawled {stats.get('crawled', 0):,} sites")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        print("  -> (crawler engine not yet implemented, skipping)")
        results["crawl"] = {"error": str(exc)}

    # Step 8: Score
    _print_step(8, total_steps, "Scoring facilities...")
    try:
        sc = _import_scoring()
        stats = sc["score_all_facilities"]()
        results["scoring"] = stats
        if isinstance(stats, dict):
            print(f"  -> Scored {stats.get('scored', 0):,} facilities")
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        print("  -> (scoring engine not yet implemented, skipping)")
        results["scoring"] = {"error": str(exc)}

    # Step 9: Export
    _print_step(9, total_steps, "Exporting results...")
    try:
        exp = _import_exporter()
        data = exp["get_export_data"]()
        if data:
            export_results = exp["export_all_formats"](data, base_filename="healthcare_facilities")
            results["export"] = export_results
            print(f"  -> Exported {len(data):,} records to CSV, XLSX, and JSON")
        else:
            print("  -> No data to export.")
            results["export"] = {}
    except Exception as exc:
        print(f"  -> ERROR: {exc}")
        traceback.print_exc()
        results["export"] = {"error": str(exc)}

    # Final summary
    pipeline_elapsed = time.time() - pipeline_start

    print("\n")
    print("=" * 56)
    print("  PIPELINE COMPLETE")
    print("=" * 56)

    # Collect totals
    total_new = 0
    total_errors = 0
    for phase_name in ["cms", "nppes", "serper"]:
        phase = results.get(phase_name, {})
        if isinstance(phase, dict):
            total_new += phase.get("new_facilities", 0)
            total_errors += phase.get("errors", 0)

    db_stats = get_stats()
    print(f"  Total new facilities added: {total_new:,}")
    print(f"  Total in database:         {db_stats.get('total_facilities', 0):,}")
    print(f"  Errors encountered:        {total_errors}")
    print(f"  Total pipeline time:       {_format_elapsed(pipeline_elapsed)}")
    print("=" * 56)

    return results


def cmd_demo(args):
    """
    Quick demo: import a small batch and export results.

    - Import CMS hospitals (first batch)
    - Serper discovery for CA: 2 categories, 2 cities
    - Resolve websites for results
    - Export to CSV
    - Print summary
    """
    total_steps = 6
    demo_start = time.time()

    print("  Running quick demo with limited scope...")
    print("  CA only, 2 categories (hospital, urgent care), 2 cities")
    print("")

    # Step 1: Init DB
    _print_step(1, total_steps, "Initializing database...")
    init_db()
    print("  -> Database ready.")

    # Step 2: CMS import
    _print_step(2, total_steps, "Importing CMS hospitals...")
    try:
        geo = _import_geo_discovery()
        stats = geo["run_cms_import"]()
        print(f"  -> Fetched {stats.get('total_fetched', 0):,} hospitals")
        print(f"  -> Inserted {stats.get('new_facilities', 0):,} new records")
    except Exception as exc:
        print(f"  -> CMS import error: {exc}")
        print("  -> Continuing with demo...")

    # Step 3: Serper discovery for CA
    _print_step(3, total_steps, "Serper discovery: CA, 2 categories, 2 cities...")
    try:
        geo = _import_geo_discovery()
        demo_cities = {"CA": ["Los Angeles", "San Francisco"]}
        demo_categories = ["hospital", "urgent care"]
        stats = geo["run_serper_discovery"](
            states=["CA"],
            categories=demo_categories,
            cities=demo_cities,
            delay=1.0,
        )
        print(f"  -> Found {stats.get('total_found', 0):,} results")
        print(f"  -> Inserted {stats.get('new_facilities', 0):,} new facilities")
    except Exception as exc:
        print(f"  -> Serper discovery error: {exc}")
        print("  -> Continuing with demo...")

    # Step 4: Resolve websites
    _print_step(4, total_steps, "Resolving missing websites...")
    try:
        ws = _import_website_resolution()
        stats = ws["resolve_all_missing_websites"](limit=20, min_confidence=0.4)
        if isinstance(stats, dict):
            print(f"  -> Resolved {stats.get('resolved', 0):,} websites")
    except Exception as exc:
        print(f"  -> Website resolution not available: {exc}")
        print("  -> (engine not yet implemented, skipping)")

    # Step 5: Export to CSV
    _print_step(5, total_steps, "Exporting results to CSV...")
    try:
        exp = _import_exporter()
        data = exp["get_export_data"]()
        if data:
            csv_path = exp["export_csv"](data, filename="demo_export.csv")
            print(f"  -> Exported {len(data):,} records to {csv_path}")
        else:
            print("  -> No data to export.")
    except Exception as exc:
        print(f"  -> Export error: {exc}")

    # Step 6: Summary
    _print_step(6, total_steps, "Summary...")
    try:
        exp = _import_exporter()
        exp["get_summary_stats"]()
    except Exception as exc:
        # Fall back to basic stats
        db_stats = get_stats()
        print(f"  Total facilities: {db_stats.get('total_facilities', 0):,}")

    demo_elapsed = time.time() - demo_start
    print(f"\n  Demo completed in {_format_elapsed(demo_elapsed)}")

    return True


# ---------------------------------------------------------------------------
# New command handlers (Phase A-F improvements)
# ---------------------------------------------------------------------------

def cmd_grid_discover(args):
    """Run grid-based geo discovery for comprehensive coverage."""
    grid = _import_grid_discovery()
    states = args.states if args.states else None
    categories = args.categories if args.categories else None
    cell_size = args.cell_size

    print(f"  States:    {', '.join(states) if states else 'ALL'}")
    print(f"  Cell size: {cell_size} degrees")
    print("")

    start = time.time()
    stats = grid["run_grid_discovery"](
        states=states, categories=categories, cell_size=cell_size, delay=args.delay
    )
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Cells searched:  {stats.get('cells_searched', 0):,}")
        print(f"  -> Total found:     {stats.get('total_found', 0):,}")
        print(f"  -> New facilities:  {stats.get('new_facilities', 0):,}")
        print(f"  -> Duplicates:      {stats.get('duplicates_skipped', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")
    return stats


def cmd_resolve_orgs(args):
    """Resolve and cluster facilities into organizations."""
    org = _import_org_resolution()
    dry_run = not args.apply

    print(f"  Mode: {'DRY RUN' if dry_run else 'APPLY changes'}")
    print("")

    start = time.time()
    stats = org["resolve_organizations"](dry_run=dry_run)
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Clusters found:       {stats.get('clusters_found', 0):,}")
        print(f"  -> Organizations created: {stats.get('organizations_created', 0):,}")
        print(f"  -> Facilities linked:     {stats.get('facilities_linked', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")

    # Show org summary
    summary = org["get_org_summary"]()
    if isinstance(summary, dict) and summary.get("top_orgs"):
        print("\n  Top Organizations by Location Count:")
        for o in summary["top_orgs"][:10]:
            print(f"    {o.get('name', '?'):40s}  {o.get('count', 0):>5} locations")

    return stats


def cmd_recrawl(args):
    """Run scheduled recrawl of facilities."""
    sched = _import_scheduler()
    cr = _import_crawler()

    batch_size = args.batch_size

    # First schedule recrawls if needed
    if args.schedule:
        print("  Scheduling recrawls...")
        stats = sched["schedule_recrawls"]()
        if isinstance(stats, dict):
            print(f"  -> Scheduled {stats.get('total_scheduled', 0):,} facilities")
        print("")

    # Get recrawl queue
    queue = sched["get_recrawl_queue"](batch_size=batch_size)
    print(f"  Recrawl queue: {len(queue)} facilities due")

    if not queue:
        print("  -> Nothing to recrawl.")
        summary = sched["get_schedule_summary"]()
        if isinstance(summary, dict):
            print(f"  -> Due in 7 days:  {summary.get('due_7_days', 0):,}")
            print(f"  -> Due in 30 days: {summary.get('due_30_days', 0):,}")
        return {}

    print(f"  Processing batch of {len(queue)}...")
    start = time.time()
    stats = cr["crawl_all_facilities"](limit=batch_size, delay=args.delay)
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Crawled: {stats.get('crawled', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")
    return stats


def cmd_review(args):
    """Manage the manual review queue."""
    rq = _import_review_queue()

    if args.populate:
        print("  Auto-populating review queue...")
        stats = rq["auto_populate_review_queue"]()
        if isinstance(stats, dict):
            for rtype, count in stats.get("queued_by_type", {}).items():
                print(f"    {rtype:30s}  {count:>5}")
        return stats

    if args.stats:
        stats = rq["get_review_stats"]()
        if isinstance(stats, dict):
            print(f"  Pending:  {stats.get('total_pending', 0):,}")
            print(f"  Resolved: {stats.get('total_resolved', 0):,}")
            by_type = stats.get("by_type", {})
            if by_type:
                print("\n  By Type:")
                for rtype, count in by_type.items():
                    print(f"    {rtype:30s}  {count:>5}")
        return stats

    # Interactive review
    review_type = args.type
    limit = args.limit
    print(f"  Type:  {review_type or 'all'}")
    print(f"  Limit: {limit}")
    print("")
    rq["interactive_review"](review_type=review_type, limit=limit)


def cmd_changelog(args):
    """View change log."""
    cd = _import_change_detection()

    since = args.since
    state = args.state

    print(f"  Changes since: {since}")
    if state:
        print(f"  State filter:  {state}")
    print("")

    summary = cd["get_change_summary"](since_date=since, state=state)
    if isinstance(summary, dict):
        print(f"  Total changes: {summary.get('total_changes', 0):,}")
        by_field = summary.get("changes_by_field", {})
        if by_field:
            print("\n  Changes by Field:")
            for field, count in sorted(by_field.items(), key=lambda x: -x[1]):
                print(f"    {field:25s}  {count:>6}")

    # Show recent changes
    feed = cd["get_change_feed"](since_date=since, state=state, limit=args.limit)
    if feed:
        print(f"\n  Recent Changes (showing {len(feed)}):")
        for ch in feed[:20]:
            print(f"    [{ch.get('detected_at', '?')[:10]}] {ch.get('facility_name', '?')[:30]} "
                  f"| {ch.get('field_name', '?')}: {str(ch.get('old_value', ''))[:20]} -> {str(ch.get('new_value', ''))[:20]}")

    return summary


def cmd_coverage_report(args):
    """Show coverage analytics."""
    geo = _import_geo_discovery()

    state = args.state
    summary = geo["get_coverage_summary"]()

    if isinstance(summary, dict):
        total = summary.get("total_facilities", 0)
        with_web = summary.get("with_website", 0)
        pct = summary.get("website_coverage_pct", 0)

        print(f"  Total Facilities:    {total:,}")
        print(f"  With Website:        {with_web:,}")
        print(f"  Without Website:     {summary.get('without_website', 0):,}")
        print(f"  Website Coverage:    {pct}%")
        print(f"  With Phone:          {summary.get('with_phone', 0):,}")
        print(f"  With NPI:            {summary.get('with_npi', 0):,}")
        print(f"  With CMS ID:         {summary.get('with_cms_id', 0):,}")

        by_state = summary.get("by_state", {})
        if state:
            count = by_state.get(state.upper(), 0)
            print(f"\n  {state.upper()}: {count:,} facilities")
        elif by_state:
            print("\n  By State (top 20):")
            for i, (st, cnt) in enumerate(by_state.items()):
                if i >= 20:
                    break
                print(f"    {st:4s}  {cnt:>8,}")

        by_type = summary.get("by_facility_type", {})
        if by_type:
            print("\n  By Facility Type:")
            for ft, cnt in by_type.items():
                print(f"    {(ft or 'Unknown'):35s}  {cnt:>8,}")

    return summary


def cmd_serve(args):
    """Start the REST API server."""
    port = args.port
    host = args.host

    print(f"  Starting API server on {host}:{port}...")
    print(f"  API docs: http://{host}:{port}/docs")
    print("")

    try:
        import uvicorn
        from api_server import app
        uvicorn.run(app, host=host, port=port)
    except ImportError as exc:
        print(f"  ERROR: {exc}")
        print("  Install with: pip install fastapi uvicorn")


def cmd_enhanced_dedup(args):
    """Run enhanced deduplication with phonetic matching."""
    from engines.deduplication import run_enhanced_deduplication
    dry_run = not args.merge

    print(f"  Mode: {'DRY RUN' if dry_run else 'MERGE + QUEUE FOR REVIEW'}")
    print(f"  Phonetic matching: {'enabled' if args.phonetic else 'disabled'}")
    print("")

    start = time.time()
    stats = run_enhanced_deduplication(dry_run=dry_run, use_phonetic=args.phonetic)
    elapsed = time.time() - start

    if isinstance(stats, dict):
        print(f"\n  -> Checked:            {stats.get('checked', 0):,}")
        print(f"  -> Duplicate pairs:    {stats.get('duplicate_pairs', 0):,}")
        print(f"  -> Auto-merged:        {stats.get('auto_merged', 0):,}")
        print(f"  -> Queued for review:  {stats.get('queued_for_review', 0):,}")
        print(f"  -> Chain siblings:     {stats.get('chain_siblings_found', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")
    return stats


def cmd_validate_sites(args):
    """Validate all facility websites for broken/parked/expired domains."""
    from engines.site_validator import validate_all_websites, get_validation_report
    limit = args.limit
    print(f"  Validating websites (limit={limit or 'all'})...")
    start = time.time()
    stats = validate_all_websites(limit=limit)
    elapsed = time.time() - start
    if isinstance(stats, dict):
        print(f"\n  -> Checked:     {stats.get('total_checked', 0):,}")
        print(f"  -> Accessible:  {stats.get('accessible', 0):,}")
        print(f"  -> Broken:      {stats.get('broken', 0):,}")
        print(f"  -> Parked:      {stats.get('parked', 0):,}")
        print(f"  -> Social-only: {stats.get('social_only', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")
    return stats


def cmd_import_supplemental(args):
    """Import supplemental government healthcare datasets."""
    from connectors.supplemental import import_all_government_datasets, GOVERNMENT_DATASETS
    print(f"  Available datasets: {list(GOVERNMENT_DATASETS.keys())}")
    if args.dataset:
        from connectors.supplemental import import_government_dataset
        stats = import_government_dataset(args.dataset)
    else:
        stats = import_all_government_datasets()
    if isinstance(stats, dict):
        for key, val in stats.items():
            if isinstance(val, dict):
                print(f"  {key}: new={val.get('new_facilities', 0)}, total={val.get('total_fetched', 0)}")
    return stats


def cmd_bulk_enrich(args):
    """Bulk enrich facilities from CSV/JSON file."""
    from engines.bulk_enrichment import enrich_from_csv, enrich_from_json
    filepath = args.file
    if filepath.endswith('.csv'):
        stats = enrich_from_csv(filepath, resolve_web=not args.no_resolve)
    elif filepath.endswith('.json'):
        stats = enrich_from_json(filepath, resolve_web=not args.no_resolve)
    else:
        print(f"  Unsupported file format: {filepath}")
        return {}
    if isinstance(stats, dict):
        print(f"  -> Input:     {stats.get('total_input', 0):,}")
        print(f"  -> Enriched:  {stats.get('enriched', 0):,}")
        print(f"  -> Inserted:  {stats.get('inserted', 0):,}")
    return stats


def cmd_monitor(args):
    """Run health checks and show monitoring dashboard."""
    from engines.monitoring import run_all_health_checks
    report = run_all_health_checks()
    if isinstance(report, dict):
        overall = report.get("overall_status", "unknown")
        print(f"\n  Overall Status: {overall.upper()}")
        for check_name, check_data in report.items():
            if isinstance(check_data, dict) and "status" in check_data:
                status = check_data["status"]
                alerts = check_data.get("alerts", [])
                icon = "OK" if status == "ok" else "WARN" if status == "warning" else "CRIT"
                print(f"    [{icon:4s}] {check_name}")
                for alert in alerts:
                    print(f"           {alert}")
    return report


def cmd_cron(args):
    """Run the cron scheduler daemon or execute due tasks."""
    from engines.cron_runner import run_due_tasks, run_daemon, get_schedule_status
    if args.daemon:
        print("  Starting cron daemon (Ctrl+C to stop)...")
        run_daemon(check_interval_seconds=args.interval)
    elif args.status:
        status = get_schedule_status()
        print(f"\n  {'Task':25s} {'Enabled':8s} {'Last Run':20s} {'Status':10s}")
        print("  " + "-" * 70)
        for task in status:
            print(f"  {task.get('name','?'):25s} {str(task.get('enabled','')):8s} "
                  f"{str(task.get('last_run','never'))[:20]:20s} {task.get('status','?'):10s}")
    else:
        stats = run_due_tasks()
        if isinstance(stats, dict):
            print(f"  Ran: {stats.get('ran', [])}")
            print(f"  Skipped: {stats.get('skipped', [])}")
    return {}


def cmd_web_ui(args):
    """Start the web UI dashboard."""
    port = args.port
    print(f"  Starting web UI on http://0.0.0.0:{port}")
    print(f"  Dashboard: http://localhost:{port}/")
    from web_ui.app import app
    init_db()
    app.run(host='0.0.0.0', port=port, debug=args.debug)


def cmd_delta_export(args):
    """Export only records changed since a given date."""
    from engines.delta_export import export_delta
    since = args.since
    fmt = args.format
    state = args.state
    print(f"  Delta export since {since}, format={fmt}")
    result = export_delta(since, format=fmt, state=state)
    if isinstance(result, dict):
        print(f"  -> New: {result.get('new_count', 0):,}")
        print(f"  -> Modified: {result.get('modified_count', 0):,}")
        print(f"  -> File: {result.get('filepath', '?')}")
    return result


def cmd_exhaustive(args):
    """Run EXHAUSTIVE discovery to find every healthcare facility."""
    from engines.exhaustive_discovery import (run_exhaustive_discovery,
        estimate_api_usage, check_coverage_completeness, EXHAUSTIVE_CATEGORIES)

    if args.estimate:
        print("  API Usage Estimate:")
        estimate_api_usage(states=args.states)
        return {}

    states = args.states
    print(f"  Mode: EXHAUSTIVE — find EVERY facility")
    print(f"  States: {', '.join(states) if states else 'ALL 50 + DC'}")
    print(f"  Categories: {len(EXHAUSTIVE_CATEGORIES)}")
    print(f"  Government data: {'Yes' if not args.no_government else 'Skip'}")
    print(f"  NPPES: {'Yes' if not args.no_nppes else 'Skip'}")
    print(f"  Serper: {'Yes' if not args.no_serper else 'Skip'}")
    print("")

    start = time.time()
    stats = run_exhaustive_discovery(
        states=states,
        include_government=not args.no_government,
        include_nppes=not args.no_nppes,
        include_serper=not args.no_serper,
        serper_delay=args.delay,
    )
    elapsed = time.time() - start
    print(f"\n  Elapsed: {_format_elapsed(elapsed)}")

    # Show coverage
    check_coverage_completeness(state=states[0] if states and len(states) == 1 else None)
    return stats


def cmd_classify(args):
    """Run ML-assisted classification on all facilities."""
    from engines.ml_classifier import reclassify_all_facilities
    print("  Running ML classification...")
    start = time.time()
    stats = reclassify_all_facilities()
    elapsed = time.time() - start
    if isinstance(stats, dict):
        print(f"  -> Total: {stats.get('total', 0):,}")
        print(f"  -> Reclassified: {stats.get('reclassified', 0):,}")
    print(f"  -> Elapsed: {_format_elapsed(elapsed)}")
    return stats


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser():
    """Build the argparse parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="US Healthcare Facility Discovery Platform",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # --- discover ---
    p_discover = subparsers.add_parser(
        "discover",
        help="Run Serper-based facility discovery",
    )
    p_discover.add_argument(
        "--states", nargs="+", default=None,
        help="State codes to search (e.g., CA TX NY). Default: all states.",
    )
    p_discover.add_argument(
        "--categories", nargs="+", default=None,
        help="Healthcare categories (e.g., hospital urgent_care). Default: all.",
    )
    p_discover.add_argument(
        "--delay", type=float, default=1.0,
        help="Delay between API calls in seconds (default: 1.0).",
    )

    # --- import-cms ---
    subparsers.add_parser(
        "import-cms",
        help="Import CMS hospital dataset",
    )

    # --- import-nppes ---
    p_nppes = subparsers.add_parser(
        "import-nppes",
        help="Import NPPES/NPI provider data",
    )
    p_nppes.add_argument(
        "--states", nargs="+", default=None,
        help="State codes to import (e.g., CA TX). Default: all states.",
    )

    # --- resolve-websites ---
    p_resolve = subparsers.add_parser(
        "resolve-websites",
        help="Resolve missing websites for facilities",
    )
    p_resolve.add_argument(
        "--limit", type=int, default=None,
        help="Max number of facilities to process.",
    )
    p_resolve.add_argument(
        "--min-confidence", type=float, default=0.4,
        help="Minimum confidence threshold for resolution (default: 0.4).",
    )

    # --- crawl ---
    p_crawl = subparsers.add_parser(
        "crawl",
        help="Crawl facility websites for enrichment",
    )
    p_crawl.add_argument(
        "--limit", type=int, default=None,
        help="Max number of facilities to crawl.",
    )
    p_crawl.add_argument(
        "--delay", type=float, default=2.0,
        help="Delay between crawls in seconds (default: 2.0).",
    )

    # --- deduplicate ---
    p_dedup = subparsers.add_parser(
        "deduplicate",
        help="Run deduplication on facility database",
    )
    p_dedup.add_argument(
        "--dry-run", action="store_true", default=True,
        help="Show duplicates without merging (default: True).",
    )
    p_dedup.add_argument(
        "--merge", action="store_true", default=False,
        help="Actually merge duplicates.",
    )

    # --- normalize ---
    subparsers.add_parser(
        "normalize",
        help="Normalize all data fields",
    )

    # --- score ---
    subparsers.add_parser(
        "score",
        help="Score all facilities for confidence and QA",
    )

    # --- export ---
    p_export = subparsers.add_parser(
        "export",
        help="Export facility data",
    )
    p_export.add_argument(
        "--state",
        help="Filter by state code (e.g., CA).",
    )
    p_export.add_argument(
        "--type",
        help="Filter by facility type (e.g., Hospital).",
    )
    p_export.add_argument(
        "--format", nargs="+", default=["csv"],
        help="Output formats: csv, xlsx, json (default: csv).",
    )
    p_export.add_argument(
        "--preset",
        help="Use a predefined export (e.g., hospitals_california).",
    )
    p_export.add_argument(
        "--output",
        help="Output filename (without extension).",
    )
    p_export.add_argument(
        "--has-website", action="store_true", default=False,
        help="Only include facilities with websites.",
    )
    p_export.add_argument(
        "--min-confidence", type=float, default=None,
        help="Minimum entity confidence filter.",
    )

    # --- stats ---
    subparsers.add_parser(
        "stats",
        help="Show database statistics and quality report",
    )

    # --- full-pipeline ---
    p_full = subparsers.add_parser(
        "full-pipeline",
        help="Run complete discovery-to-export pipeline",
    )
    p_full.add_argument(
        "--states", nargs="+", default=None,
        help="State codes (default: all).",
    )
    p_full.add_argument(
        "--categories", nargs="+", default=None,
        help="Healthcare categories (default: all).",
    )

    # --- demo ---
    subparsers.add_parser(
        "demo",
        help="Run a quick demo (CA, 2 categories, 2 cities)",
    )

    # --- grid-discover ---
    p_grid = subparsers.add_parser(
        "grid-discover",
        help="Run grid-based geo discovery for comprehensive coverage",
    )
    p_grid.add_argument("--states", nargs="+", default=None)
    p_grid.add_argument("--categories", nargs="+", default=None)
    p_grid.add_argument("--cell-size", type=float, default=0.5,
                         help="Grid cell size in degrees (default: 0.5)")
    p_grid.add_argument("--delay", type=float, default=1.0)

    # --- resolve-orgs ---
    p_orgs = subparsers.add_parser(
        "resolve-orgs",
        help="Cluster facilities into organizations",
    )
    p_orgs.add_argument("--apply", action="store_true", default=False,
                         help="Apply changes (default: dry run)")

    # --- recrawl ---
    p_recrawl = subparsers.add_parser(
        "recrawl",
        help="Run scheduled recrawl of facilities",
    )
    p_recrawl.add_argument("--batch-size", type=int, default=200)
    p_recrawl.add_argument("--delay", type=float, default=2.0)
    p_recrawl.add_argument("--schedule", action="store_true", default=False,
                            help="Schedule recrawls before processing")

    # --- review ---
    p_review = subparsers.add_parser(
        "review",
        help="Manage manual review queue",
    )
    p_review.add_argument("--type", default=None,
                           help="Review type filter (e.g., website_ambiguous)")
    p_review.add_argument("--limit", type=int, default=20)
    p_review.add_argument("--populate", action="store_true", default=False,
                           help="Auto-populate review queue from scoring")
    p_review.add_argument("--stats", action="store_true", default=False,
                           help="Show review queue statistics")

    # --- changelog ---
    p_changelog = subparsers.add_parser(
        "changelog",
        help="View change log",
    )
    p_changelog.add_argument("--since", required=True,
                              help="ISO date (e.g., 2025-03-01)")
    p_changelog.add_argument("--state", default=None)
    p_changelog.add_argument("--limit", type=int, default=100)

    # --- coverage-report ---
    p_coverage = subparsers.add_parser(
        "coverage-report",
        help="Show coverage analytics",
    )
    p_coverage.add_argument("--state", default=None)

    # --- serve ---
    p_serve = subparsers.add_parser(
        "serve",
        help="Start REST API server",
    )
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--host", default="0.0.0.0")

    # --- enhanced-dedup ---
    p_ededup = subparsers.add_parser(
        "enhanced-dedup",
        help="Run enhanced dedup with phonetic matching",
    )
    p_ededup.add_argument("--merge", action="store_true", default=False)
    p_ededup.add_argument("--phonetic", action="store_true", default=True)

    # --- validate-sites ---
    p_validate = subparsers.add_parser("validate-sites", help="Validate facility websites")
    p_validate.add_argument("--limit", type=int, default=None)

    # --- import-supplemental ---
    p_supp = subparsers.add_parser("import-supplemental", help="Import government healthcare datasets")
    p_supp.add_argument("--dataset", default=None, help="Specific dataset key (fqhc, asc, dialysis, hospice, home_health, nursing_homes)")

    # --- bulk-enrich ---
    p_bulk = subparsers.add_parser("bulk-enrich", help="Bulk enrich from CSV/JSON file")
    p_bulk.add_argument("file", help="Path to CSV or JSON file")
    p_bulk.add_argument("--no-resolve", action="store_true", default=False, help="Skip website resolution")

    # --- monitor ---
    subparsers.add_parser("monitor", help="Run health checks and show status")

    # --- cron ---
    p_cron = subparsers.add_parser("cron", help="Cron scheduler daemon")
    p_cron.add_argument("--daemon", action="store_true", default=False, help="Run as daemon")
    p_cron.add_argument("--interval", type=int, default=300, help="Check interval in seconds")
    p_cron.add_argument("--status", action="store_true", default=False, help="Show schedule status")

    # --- web ---
    p_web = subparsers.add_parser("web", help="Start web UI dashboard")
    p_web.add_argument("--port", type=int, default=5000)
    p_web.add_argument("--debug", action="store_true", default=False)

    # --- delta-export ---
    p_delta = subparsers.add_parser("delta-export", help="Export changes since a date")
    p_delta.add_argument("--since", required=True, help="ISO date (e.g., 2025-03-01)")
    p_delta.add_argument("--format", default="csv", choices=["csv", "json", "xlsx"])
    p_delta.add_argument("--state", default=None)

    # --- classify ---
    subparsers.add_parser("classify", help="Run ML-assisted facility classification")

    # --- exhaustive ---
    p_exhaust = subparsers.add_parser("exhaustive", help="Run EXHAUSTIVE discovery (every facility)")
    p_exhaust.add_argument("--states", nargs="+", default=None)
    p_exhaust.add_argument("--delay", type=float, default=1.0)
    p_exhaust.add_argument("--estimate", action="store_true", default=False, help="Just estimate API usage")
    p_exhaust.add_argument("--no-government", action="store_true", default=False)
    p_exhaust.add_argument("--no-nppes", action="store_true", default=False)
    p_exhaust.add_argument("--no-serper", action="store_true", default=False)

    return parser


# ---------------------------------------------------------------------------
# Command router
# ---------------------------------------------------------------------------

COMMAND_MAP = {
    "discover": cmd_discover,
    "import-cms": cmd_import_cms,
    "import-nppes": cmd_import_nppes,
    "resolve-websites": cmd_resolve_websites,
    "crawl": cmd_crawl,
    "deduplicate": cmd_deduplicate,
    "normalize": cmd_normalize,
    "score": cmd_score,
    "export": cmd_export,
    "stats": cmd_stats,
    "full-pipeline": cmd_full_pipeline,
    "demo": cmd_demo,
    # Phase A-F improvements
    "grid-discover": cmd_grid_discover,
    "resolve-orgs": cmd_resolve_orgs,
    "recrawl": cmd_recrawl,
    "review": cmd_review,
    "changelog": cmd_changelog,
    "coverage-report": cmd_coverage_report,
    "serve": cmd_serve,
    "enhanced-dedup": cmd_enhanced_dedup,
    # Full feature set
    "validate-sites": cmd_validate_sites,
    "import-supplemental": cmd_import_supplemental,
    "bulk-enrich": cmd_bulk_enrich,
    "monitor": cmd_monitor,
    "cron": cmd_cron,
    "web": cmd_web_ui,
    "delta-export": cmd_delta_export,
    "classify": cmd_classify,
    "exhaustive": cmd_exhaustive,
}


# ---------------------------------------------------------------------------
# Quick demo function (importable)
# ---------------------------------------------------------------------------

def quick_demo():
    """
    Run a quick demo of the platform. Importable from other modules.

    - Imports CMS hospitals (first batch)
    - Runs Serper discovery for CA (2 categories, 2 cities)
    - Resolves websites
    - Exports to CSV
    - Prints summary
    """
    print(BANNER)
    print("  MODE: Quick Demo\n")

    # Create a namespace-like object for cmd_demo
    class Args:
        pass

    args = Args()
    init_db()
    return cmd_demo(args)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main():
    """Main entry point. Parse args, init DB, and route to the correct subcommand."""
    print(BANNER)

    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        print("\nAvailable commands:")
        print("  discover         Run Serper-based facility discovery")
        print("  import-cms       Import CMS hospital dataset")
        print("  import-nppes     Import NPPES/NPI provider data")
        print("  resolve-websites Resolve missing websites")
        print("  crawl            Crawl facility websites")
        print("  deduplicate      Run deduplication")
        print("  normalize        Normalize data fields")
        print("  score            Score facilities")
        print("  export           Export facility data")
        print("  stats            Show database statistics")
        print("  full-pipeline    Run complete pipeline")
        print("  demo             Run quick demo")
        sys.exit(0)

    # Initialize the database schema
    print(f"  Command: {args.command}")
    print(f"  Database: initializing...")
    init_db()
    print(f"  Database: ready\n")

    # Route to the correct handler
    handler = COMMAND_MAP.get(args.command)
    if handler is None:
        print(f"  Unknown command: {args.command}")
        parser.print_help()
        sys.exit(1)

    try:
        result = handler(args)
    except KeyboardInterrupt:
        print("\n\n  Interrupted by user.")
        sys.exit(130)
    except ImportError as exc:
        print(f"\n  Import error: {exc}")
        print("  This engine module may not be implemented yet.")
        print("  Check that all required files exist in the engines/ directory.")
        sys.exit(1)
    except Exception as exc:
        print(f"\n  Unexpected error: {exc}")
        traceback.print_exc()
        sys.exit(1)

    return result


if __name__ == "__main__":
    main()
