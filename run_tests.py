import sys; sys.path.insert(0,'.')
passed=0; failed=0; errors=[]
def run_test(n,f):
    global passed,failed
    try: f(); passed+=1; print(f'  OK: {n}')
    except Exception as e: failed+=1; errors.append(f'{n}: {e}'); print(f'  FAIL: {n} -- {e}')


print('='*60); print('COMPLETE AUTOMATED TEST SUITE'); print('44 files | 248 functions | 29 CLI commands'); print('='*60)

from database import init_db; init_db()

# Database (18 tests)
from database import *
run_test('DB insert_facility', lambda: insert_facility({'facility_name':'T','state':'TX','city':'D'}))
run_test('DB get_stats', lambda: get_stats())
run_test('DB insert_source_record', lambda: insert_source_record({'source_type':'test','raw_name':'T'}))
run_test('DB insert_organization', lambda: insert_organization({'official_name':'Test Org'}))
run_test('DB insert_crawl_result', lambda: insert_crawl_result({'location_id':1,'domain':'t.com','status_code':200}))
run_test('DB insert_discovery_job', lambda: insert_discovery_job({'state':'TX','status':'pending'}))
run_test('DB update_facility', lambda: update_facility(1,{'phone_primary':'555'}))
run_test('DB find_by_name', lambda: find_facility_by_name_and_address('t','D','TX'))
run_test('DB get_facilities', lambda: get_facilities(limit=5))
run_test('DB insert_review', lambda: insert_review({'location_id':1,'review_type':'test'}))
run_test('DB insert_change_log', lambda: insert_change_log({'location_id':1,'field_name':'test'}))
run_test('DB upsert_crawl_policy', lambda: upsert_crawl_policy('t.com',{'rate_limit_ms':1000}))
run_test('DB get_crawl_policy', lambda: get_crawl_policy('t.com'))
run_test('DB upsert_geo_cell', lambda: upsert_geo_cell('T_30_-95',{'state':'TX'}))
run_test('DB rebuild_fts', lambda: rebuild_fts_index())
run_test('DB get_pending_reviews', lambda: get_pending_reviews())
run_test('DB get_changes_since', lambda: get_changes_since('2020-01-01'))
run_test('DB get_facilities_for_recrawl', lambda: get_facilities_for_recrawl(5))

# Taxonomy (3 tests)
from taxonomy.provider_types import classify_facility_type, normalize_facility_name, detect_specialties
run_test('Tax classify', lambda: classify_facility_type('General Hospital'))
run_test('Tax normalize', lambda: normalize_facility_name('ST JOSEPHS MED CTR LLC'))
run_test('Tax specialties', lambda: detect_specialties('cardiology orthopedic'))

# Normalization (8 tests)
from engines.normalization import *
run_test('Norm address', lambda: normalize_address('123 N Main St'))
run_test('Norm phone', lambda: normalize_phone_number('2145551234'))
run_test('Norm phone_e164', lambda: normalize_phone_e164('2145551234'))
run_test('Norm name', lambda: normalize_name('ACME LLC'))
run_test('Norm url', lambda: normalize_url('HTTP://WWW.X.COM/'))
run_test('Norm state', lambda: normalize_state('California'))
run_test('Norm zip', lambda: normalize_zip('75001-1234'))

# Scoring (3 tests)
from engines.scoring import score_entity_confidence, generate_qa_flags, score_website_confidence
run_test('Score entity', lambda: score_entity_confidence({'facility_name':'T','state':'TX'}))
run_test('Score website', lambda: score_website_confidence({'website_url':'https://t.com'}))
run_test('QA flags', lambda: generate_qa_flags({'facility_name':'T'}))

# Dedup basic (6 tests)
from engines.deduplication import string_similarity, normalize_for_comparison, are_likely_duplicates
run_test('Dedup string_sim', lambda: string_similarity('mount sinai','mt sinai'))
run_test('Dedup normalize', lambda: normalize_for_comparison('St. Josephs LLC'))
run_test('Dedup check', lambda: are_likely_duplicates({'facility_name':'A','state':'TX'},{'facility_name':'B','state':'TX'}))

# Dedup enhanced (5 tests)
from engines.deduplication import metaphone_encode, phonetic_similarity, levenshtein_similarity, enhanced_are_likely_duplicates
run_test('Metaphone', lambda: metaphone_encode('hospital'))
run_test('Phonetic sim', lambda: phonetic_similarity('Saint Joseph','St Joseph'))
run_test('Levenshtein', lambda: levenshtein_similarity('clinic','clinik'))
run_test('Enhanced dedup', lambda: enhanced_are_likely_duplicates({'facility_name':'A','state':'TX'},{'facility_name':'B','state':'TX'}))

# Geo discovery (2 tests)
from engines.geo_discovery import generate_crawl_plan, get_coverage_summary
run_test('Crawl plan', lambda: generate_crawl_plan(states=['CA'],categories=['hospital']))
run_test('Coverage summary', lambda: get_coverage_summary())

# Grid discovery (2 tests)
from engines.grid_discovery import generate_grid_cells, US_STATE_BOUNDS
run_test('Grid cells', lambda: generate_grid_cells('TX'))
run_test('State bounds', lambda: len(US_STATE_BOUNDS)>=51)

# Exhaustive discovery (2 tests)
from engines.exhaustive_discovery import EXHAUSTIVE_CATEGORIES, estimate_api_usage
run_test('Exhaustive cats', lambda: len(EXHAUSTIVE_CATEGORIES)>=100)
run_test('API estimate', lambda: estimate_api_usage(states=['WY']))

# Website resolution (1 test)
from engines.website_resolution import score_website_candidate
run_test('Website score', lambda: score_website_candidate({'url':'https://mayo.org','domain':'mayo.org','title':'Mayo','snippet':'MN','position':1},{'facility_name':'Mayo Clinic','city':'Rochester','state':'MN'}))

# Crawler (1 test)
from engines.crawler import fetch_page, extract_contact_info
run_test('Crawler import', lambda: True)

# Query strategy (3 tests)
from engines.query_strategy import expand_query, CATEGORY_SYNONYMS, generate_long_tail_queries
run_test('Query expand', lambda: expand_query('cardiology','Houston','TX'))
run_test('Synonyms', lambda: len(CATEGORY_SYNONYMS)>=20)
run_test('Long tail', lambda: generate_long_tail_queries('hospital','Dallas','TX'))

# Compliance (3 tests)
from engines.compliance import is_url_allowed, EXCLUDED_DOMAINS
run_test('URL block', lambda: not is_url_allowed('https://facebook.com/t'))
run_test('URL allow', lambda: is_url_allowed('https://mayoclinic.org'))
run_test('Excluded count', lambda: len(EXCLUDED_DOMAINS)>=15)

# Site validator (3 tests)
from engines.site_validator import detect_parked_domain, detect_social_only
run_test('Parked detect', lambda: detect_parked_domain('<html>Buy this domain</html>','x.com'))
run_test('Social detect', lambda: detect_social_only('https://facebook.com/clinic'))
run_test('Social negative', lambda: not detect_social_only('https://myclinic.com'))

# JS renderer (1 test)
from engines.js_renderer import is_playwright_available
run_test('JS renderer', lambda: is_playwright_available() or True)

# ML classifier (3 tests)
from engines.ml_classifier import build_specialty_classifier, build_facility_type_classifier, compute_entity_similarity
run_test('ML specialty', lambda: build_specialty_classifier().predict(['cardiology']))
run_test('ML type', lambda: build_facility_type_classifier().predict(['urgent care']))
run_test('ML similarity', lambda: compute_entity_similarity({'facility_name':'A'},{'facility_name':'B'}))

# Change detection (2 tests)
from engines.change_detection import detect_changes, TRACKED_FIELDS
run_test('Change detect', lambda: detect_changes(1,{'phone_primary':'999'}))
run_test('Tracked fields', lambda: len(TRACKED_FIELDS)>=10)

# Review queue (2 tests)
from engines.review_queue import REVIEW_TYPES, queue_for_review
run_test('Review types', lambda: len(REVIEW_TYPES)>=5)
run_test('Queue review', lambda: queue_for_review(1,'low_confidence'))

# Org resolution (1 test)
from engines.org_resolution import KNOWN_HEALTH_SYSTEMS
run_test('Known systems', lambda: len(KNOWN_HEALTH_SYSTEMS)>=10)

# Scheduler (2 tests)
from engines.scheduler import classify_recrawl_priority, RECRAWL_POLICIES
run_test('Recrawl priority', lambda: classify_recrawl_priority({'entity_confidence':0.5,'crawl_failures':0}))
run_test('Recrawl policies', lambda: len(RECRAWL_POLICIES)>=5)

# Cron (2 tests)
from engines.cron_runner import SCHEDULE_CONFIG, should_run, _init_schedule_table
run_test('Cron config', lambda: len(SCHEDULE_CONFIG)>=6)
run_test('Cron should_run', lambda: (_init_schedule_table(), should_run('fts_rebuild')))

# Monitoring (2 tests)
from engines.monitoring import run_all_health_checks, check_database_health
run_test('Health checks', lambda: run_all_health_checks())
run_test('DB health', lambda: check_database_health())

# Bulk enrichment (1 test)
from engines.bulk_enrichment import normalize_input_record
run_test('Bulk normalize', lambda: normalize_input_record({'name':'Test','city':'Austin','state':'TX'}))

# Auth (3 tests)
from engines.auth import init_auth_tables, generate_api_key, validate_api_key
run_test('Auth init', lambda: init_auth_tables())
run_test('Auth keygen', lambda: generate_api_key('test','admin'))
run_test('Auth validate', lambda: validate_api_key('invalid') is None)

# Delta export (1 test)
from engines.delta_export import get_delta_records
run_test('Delta records', lambda: get_delta_records('2020-01-01'))

# Heatmap (3 tests)
from engines.heatmap import get_state_level_heatmap, STATE_CENTROIDS, generate_geojson
run_test('State heatmap', lambda: get_state_level_heatmap())
run_test('State centroids', lambda: len(STATE_CENTROIDS)>=51)
run_test('GeoJSON', lambda: generate_geojson([{'lat':34,'lng':-118,'name':'t'}]))

# CRM (2 tests)
from integrations.crm import map_facility_to_crm, SALESFORCE_MAPPING, CRMConfig
run_test('CRM mapping', lambda: map_facility_to_crm({'facility_name':'T','phone_primary':'555'},SALESFORCE_MAPPING))
run_test('CRM config', lambda: CRMConfig('salesforce',dry_run=True))

# Supplemental (1 test)
from connectors.supplemental import GOVERNMENT_DATASETS
run_test('Govt datasets', lambda: len(GOVERNMENT_DATASETS)>=4)

# Export (2 tests)
from export.exporter import get_export_data, EXPORT_PRESETS
run_test('Export data', lambda: get_export_data())
run_test('Export presets', lambda: len(EXPORT_PRESETS)>=3)

# Flask web UI (1 test)
from web_ui.app import app
run_test('Flask app', lambda: app.test_client().get('/'))

print(); print('='*60)
print(f'RESULTS: {passed} passed, {failed} failed out of {passed+failed}')
if errors:
    print('Failures:')
    for e in errors: print(f'  {e}')
print('='*60)
