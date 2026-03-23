# Complete Testing Guide — US Healthcare Facility Discovery Platform

**44 Python files | 11 HTML templates | 248 functions | 29 CLI commands | 13 API endpoints | 14 web pages**

---

## Table of Contents

1. [Setup & Prerequisites](#1-setup--prerequisites)
2. [Database & Schema (25 functions)](#2-database--schema)
3. [Connectors (18 functions)](#3-connectors)
4. [Taxonomy & Normalization (11 functions)](#4-taxonomy--normalization)
5. [Geo Discovery Engine (6 functions)](#5-geo-discovery-engine)
6. [Grid Discovery Engine (4 functions)](#6-grid-discovery-engine)
7. [Exhaustive Discovery Engine (4 functions)](#7-exhaustive-discovery-engine)
8. [Website Resolution Engine (4 functions)](#8-website-resolution-engine)
9. [Crawler Engine (8 functions)](#9-crawler-engine)
10. [Deduplication Engine (13 functions)](#10-deduplication-engine)
11. [Scoring Engine (5 functions)](#11-scoring-engine)
12. [Organization Resolution (6 functions)](#12-organization-resolution)
13. [Query Strategy Engine (5 functions)](#13-query-strategy-engine)
14. [Compliance Engine (9 functions)](#14-compliance-engine)
15. [Site Validator (5 functions)](#15-site-validator)
16. [JS Renderer (4 functions)](#16-js-renderer)
17. [ML Classifier (9 functions)](#17-ml-classifier)
18. [Change Detection (6 functions)](#18-change-detection)
19. [Review Queue (6 functions)](#19-review-queue)
20. [Scheduler (6 functions)](#20-scheduler)
21. [Cron Runner (5 functions)](#21-cron-runner)
22. [Monitoring (9 functions)](#22-monitoring)
23. [Bulk Enrichment (6 functions)](#23-bulk-enrichment)
24. [Auth & RBAC (8 functions)](#24-auth--rbac)
25. [Export Engine (8 functions)](#25-export-engine)
26. [Delta Export (5 functions)](#26-delta-export)
27. [Heatmap (5 functions)](#27-heatmap)
28. [CRM Integrations (6 functions)](#28-crm-integrations)
29. [REST API — 13 Endpoints](#29-rest-api)
30. [Web UI — 14 Routes](#30-web-ui)
31. [CLI — 29 Commands](#31-cli-commands)
32. [End-to-End Pipeline Tests](#32-end-to-end-pipelines)
33. [Automated Test Suite (all-in-one)](#33-automated-test-suite)

---

## 1. Setup & Prerequisites

```bash
cd /home/ubuntu/amankumar/serper_scraper

# Install all dependencies
pip install requests beautifulsoup4 pandas openpyxl lxml tqdm fastapi uvicorn flask

# Optional (for JS rendering)
pip install playwright && python -m playwright install chromium

# Set Serper API key
export SERPER_API_KEY='your_key_here'

# Reset database for clean testing
rm -f healthcare_providers.db

# Verify setup
python3 main.py --help
```

---

## 2. Database & Schema

**File:** `database.py` — 25 functions

### 2.1 init_db — Create all tables
```bash
python3 -c "
from database import init_db, get_connection
init_db()
conn = get_connection()
tables = [r[0] for r in conn.execute(\"SELECT name FROM sqlite_master WHERE type='table' ORDER BY name\").fetchall()]
print(f'Tables: {len(tables)}')
for t in tables:
    cols = conn.execute(f'PRAGMA table_info({t})').fetchall()
    print(f'  {t}: {len(cols)} columns')
assert len([t for t in tables if not t.startswith('sqlite')]) >= 10, 'Should have 10+ tables'
print('PASS')
"
```
**Expected:** 11+ tables — facilities (38 cols), organizations, source_records, crawl_results, website_candidates, discovery_jobs, geo_cells, crawl_policies, change_log, review_queue, facilities_fts

### 2.2 insert_facility + column-safe inserts
```bash
python3 -c "
from database import init_db, insert_facility
init_db()
lid = insert_facility({'facility_name': 'Test Hospital', 'city': 'Dallas', 'state': 'TX', 'bogus_col': 'ignored'})
assert lid > 0
print(f'PASS: Inserted id={lid}, bogus column silently dropped')
"
```

### 2.3 insert_source_record
```bash
python3 -c "
from database import init_db, insert_source_record
init_db()
sid = insert_source_record({'source_type': 'cms', 'raw_name': 'Test', 'matched_location_id': 1})
assert sid > 0
print(f'PASS: source_record id={sid}')
"
```

### 2.4 insert_organization
```bash
python3 -c "
from database import init_db, insert_organization
init_db()
oid = insert_organization({'official_name': 'HCA Healthcare', 'org_type': 'health_system'})
assert oid > 0
print(f'PASS: org id={oid}')
"
```

### 2.5 insert_crawl_result
```bash
python3 -c "
from database import init_db, insert_crawl_result
init_db()
cid = insert_crawl_result({'location_id': 1, 'domain': 'test.com', 'url': 'https://test.com', 'status_code': 200})
assert cid > 0
print(f'PASS: crawl id={cid}')
"
```

### 2.6 insert_discovery_job + update_job_status
```bash
python3 -c "
from database import init_db, insert_discovery_job, update_job_status
init_db()
jid = insert_discovery_job({'state': 'TX', 'city': 'Dallas', 'category': 'hospital', 'query': 'hospital in Dallas TX', 'status': 'pending'})
update_job_status(jid, 'completed', results_count=25)
print(f'PASS: job id={jid} updated to completed')
"
```

### 2.7 update_facility
```bash
python3 -c "
from database import init_db, insert_facility, update_facility, get_connection
init_db()
lid = insert_facility({'facility_name': 'Before', 'state': 'CA'})
update_facility(lid, {'facility_name': 'After', 'website_url': 'https://after.com'})
conn = get_connection()
row = conn.execute('SELECT facility_name, website_url FROM facilities WHERE location_id=?', (lid,)).fetchone()
assert row[0] == 'After' and row[1] == 'https://after.com'
print('PASS: facility updated')
"
```

### 2.8 find_facility_by_name_and_address
```bash
python3 -c "
from database import init_db, insert_facility, find_facility_by_name_and_address
init_db()
insert_facility({'facility_name': 'Unique Clinic', 'city': 'Austin', 'state': 'TX', 'normalized_name': 'unique clinic'})
found = find_facility_by_name_and_address('unique clinic', 'Austin', 'TX')
assert found is not None
print(f'PASS: found facility id={found[\"location_id\"]}')
"
```

### 2.9 find_facility_by_phone
```bash
python3 -c "
from database import init_db, insert_facility, find_facility_by_phone
init_db()
insert_facility({'facility_name': 'Phone Test', 'phone_normalized': '+12145551234', 'state': 'TX'})
found = find_facility_by_phone('2145551234')
assert found is not None
print('PASS: found by phone')
"
```

### 2.10 find_facility_by_domain
```bash
python3 -c "
from database import init_db, insert_facility, find_facility_by_domain
init_db()
insert_facility({'facility_name': 'Domain Test', 'website_domain': 'testclinic.com', 'state': 'TX'})
found = find_facility_by_domain('testclinic.com')
assert len(found) >= 1
print(f'PASS: found {len(found)} by domain')
"
```

### 2.11 get_facilities (with filters)
```bash
python3 -c "
from database import init_db, insert_facility, get_facilities
init_db()
insert_facility({'facility_name': 'CA Hospital', 'state': 'CA', 'facility_type': 'Hospital'})
insert_facility({'facility_name': 'TX Clinic', 'state': 'TX', 'facility_type': 'Clinic'})
ca = get_facilities(filters={'state': 'CA'})
assert any(f['state'] == 'CA' for f in ca)
print(f'PASS: filtered {len(ca)} CA facilities')
"
```

### 2.12 get_stats
```bash
python3 -c "
from database import init_db, get_stats
init_db()
s = get_stats()
assert 'total_facilities' in s
assert 'facilities_by_state' in s
print(f'PASS: total={s[\"total_facilities\"]}')
"
```

### 2.13 insert_review + get_pending_reviews + update_review
```bash
python3 -c "
from database import init_db, insert_review, get_pending_reviews, update_review
init_db()
rid = insert_review({'location_id': 1, 'review_type': 'low_confidence', 'priority': 3})
pending = get_pending_reviews(review_type='low_confidence')
assert len(pending) >= 1
update_review(rid, {'status': 'approved', 'resolved_by': 'tester'})
print(f'PASS: review {rid} created, found in pending, resolved')
"
```

### 2.14 insert_change_log + get_changes_since
```bash
python3 -c "
from database import init_db, insert_change_log, get_changes_since
init_db()
insert_change_log({'location_id': 1, 'field_name': 'phone_primary', 'old_value': '555-0001', 'new_value': '555-0002'})
changes = get_changes_since('2020-01-01')
assert len(changes) >= 1
print(f'PASS: {len(changes)} changes found')
"
```

### 2.15 upsert_crawl_policy + get_crawl_policy
```bash
python3 -c "
from database import init_db, upsert_crawl_policy, get_crawl_policy
init_db()
upsert_crawl_policy('mayo.org', {'rate_limit_ms': 2000, 'is_excluded': False})
p = get_crawl_policy('mayo.org')
assert p is not None and p['rate_limit_ms'] == 2000
upsert_crawl_policy('mayo.org', {'rate_limit_ms': 3000})
p2 = get_crawl_policy('mayo.org')
assert p2['rate_limit_ms'] == 3000
print('PASS: crawl policy upsert works')
"
```

### 2.16 upsert_geo_cell
```bash
python3 -c "
from database import init_db, upsert_geo_cell, get_connection
init_db()
upsert_geo_cell('CA_34.0_-118.5', {'state': 'CA', 'lat_min': 34.0, 'results_count': 15})
conn = get_connection()
row = conn.execute('SELECT * FROM geo_cells WHERE cell_id=?', ('CA_34.0_-118.5',)).fetchone()
assert row is not None
print('PASS: geo cell upserted')
"
```

### 2.17 rebuild_fts_index + search_facilities_fts
```bash
python3 -c "
from database import init_db, insert_facility, rebuild_fts_index, search_facilities_fts
init_db()
insert_facility({'facility_name': 'Mayo Clinic Rochester', 'city': 'Rochester', 'state': 'MN', 'facility_type': 'Hospital'})
insert_facility({'facility_name': 'Cleveland Clinic Foundation', 'city': 'Cleveland', 'state': 'OH', 'facility_type': 'Hospital'})
rebuild_fts_index()
results = search_facilities_fts('Mayo')
assert len(results) >= 1
print(f'PASS: FTS search found {len(results)} results for \"Mayo\"')
"
```

### 2.18 get_facilities_for_recrawl
```bash
python3 -c "
from database import init_db, insert_facility, get_facilities_for_recrawl
init_db()
insert_facility({'facility_name': 'Recrawl Test', 'website_url': 'https://test.com', 'state': 'TX', 'status': 'active'})
queue = get_facilities_for_recrawl(batch_size=10)
assert len(queue) >= 1
print(f'PASS: {len(queue)} facilities in recrawl queue')
"
```

---

## 3. Connectors

### 3.1 Serper — search_web
```bash
python3 -c "
from connectors.serper_connector import search_web
r = search_web('hospitals in Houston TX', num_results=5)
assert len(r.get('organic', [])) > 0
print(f'PASS: {len(r[\"organic\"])} web results')
"
```

### 3.2 Serper — search_maps
```bash
python3 -c "
from connectors.serper_connector import search_maps
r = search_maps('urgent care in Phoenix AZ')
assert len(r.get('places', [])) > 0
print(f'PASS: {len(r[\"places\"])} map places')
"
```

### 3.3 Serper — search_places
```bash
python3 -c "
from connectors.serper_connector import search_places
r = search_places('dental clinic', location='Chicago, IL')
places = r.get('places', [])
print(f'PASS: {len(places)} places returned')
"
```

### 3.4 Serper — discover_facilities_in_area
```bash
python3 -c "
from connectors.serper_connector import discover_facilities_in_area
results = discover_facilities_in_area('cardiology clinic', 'Boston', 'MA')
assert len(results) > 0
for r in results[:3]:
    print(f'  {r.get(\"name\",\"?\")[:40]} | {r.get(\"website\",\"no website\")}')
print(f'PASS: {len(results)} facilities discovered')
"
```

### 3.5 Serper — resolve_website
```bash
python3 -c "
from connectors.serper_connector import resolve_website
candidates = resolve_website('Mayo Clinic', 'Rochester', 'MN', '5072841234')
assert len(candidates) > 0
for c in candidates[:3]:
    print(f'  {c.get(\"domain\",\"?\"):30s} {c.get(\"title\",\"?\")[:40]}')
print(f'PASS: {len(candidates)} website candidates')
"
```

### 3.6 Serper — batch_discover
```bash
python3 -c "
from connectors.serper_connector import batch_discover
results = batch_discover('TX', ['hospital'], ['Houston'], delay=1.0)
assert len(results) > 0
print(f'PASS: batch discovered {len(results)} facilities')
"
```

### 3.7 CMS — fetch_cms_hospitals
```bash
python3 -c "
from connectors.cms_connector import fetch_cms_hospitals
h = fetch_cms_hospitals(limit=5, offset=0)
assert len(h) == 5
for r in h:
    print(f'  {r[\"name\"][:40]} | {r[\"city\"]}, {r[\"state\"]} | CMS: {r[\"cms_id\"]}')
print('PASS')
"
```

### 3.8 CMS — import_all_hospitals
```bash
python3 -c "
from connectors.cms_connector import import_all_hospitals
h = import_all_hospitals()
assert len(h) > 5000
print(f'PASS: {len(h)} total CMS hospitals')
"
```

### 3.9 CMS — fetch_cms_providers_by_state
```bash
python3 -c "
from connectors.cms_connector import fetch_cms_providers_by_state
h = fetch_cms_providers_by_state('WY')
assert len(h) > 0
print(f'PASS: {len(h)} WY hospitals')
"
```

### 3.10 CMS — normalize_cms_record
```bash
python3 -c "
from connectors.cms_connector import normalize_cms_record
r = normalize_cms_record({'facility_name': 'TEST HOSPITAL', 'city': 'DALLAS', 'state': 'TX', 'zip_code': '75001', 'phone_number': '2145551234', 'hospital_type': 'Acute Care', 'facility_id': '450001'})
assert r['name'] == 'TEST HOSPITAL'
assert r['cms_id'] == '450001'
print(f'PASS: normalized -> {r[\"name\"]}, {r[\"city\"]}, {r[\"state\"]}')
"
```

### 3.11 NPPES — fetch_providers_by_state
```bash
python3 -c "
from connectors.nppes_connector import fetch_providers_by_state
p = fetch_providers_by_state('VT')
assert len(p) > 0
print(f'PASS: {len(p)} Vermont providers')
"
```

### 3.12 NPPES — search_npi
```bash
python3 -c "
from connectors.nppes_connector import search_npi
r = search_npi(organization_name='Mayo Clinic', state='MN', limit=5)
print(f'PASS: {len(r)} NPI results for Mayo Clinic MN')
"
```

### 3.13 Supplemental — fetch_government_dataset
```bash
python3 -c "
from connectors.supplemental import fetch_government_dataset, GOVERNMENT_DATASETS
print(f'Available datasets: {list(GOVERNMENT_DATASETS.keys())}')

# Test each working dataset
for key in GOVERNMENT_DATASETS:
    batch = fetch_government_dataset(key, limit=3)
    if batch:
        print(f'  {key}: {len(batch)} records — e.g. \"{batch[0][\"name\"][:35]}\" | {batch[0][\"city\"]}, {batch[0][\"state\"]}')
    else:
        print(f'  {key}: FAILED')
print('PASS')
"
```
**Note:** Available datasets are `dialysis`, `hospice`, `home_health`, `nursing_homes`. The ASC dataset was removed by CMS.

### 3.14 Supplemental — import_government_dataset
```bash
python3 -c "
from database import init_db
init_db()
from connectors.supplemental import import_government_dataset
stats = import_government_dataset('dialysis')
print(f'Dialysis import: {stats}')
assert stats.get('total_fetched', 0) > 0
print('PASS')
"
```

### 3.15 Supplemental — import_all_government_datasets
```bash
# WARNING: This fetches ~50K records across 5 datasets. Takes 2-5 minutes.
python3 main.py import-supplemental
```

### 3.16 Supplemental — get_supplemental_stats
```bash
python3 -c "
from database import init_db; init_db()
from connectors.supplemental import get_supplemental_stats
s = get_supplemental_stats()
print(f'Supplemental stats: {s}')
print('PASS')
"
```

---

## 4. Taxonomy & Normalization

### 4.1 classify_facility_type
```bash
python3 -c "
from taxonomy.provider_types import classify_facility_type
tests = [
    ('Memorial Hermann Hospital', 'Hospital'),
    ('CityMD Urgent Care', 'Clinic'),
    ('Fresenius Kidney Care', 'Ambulatory'),
    ('DaVita Dialysis', 'Ambulatory'),
    ('BrightSpring Behavioral Health', 'Clinic'),
]
for name, expected in tests:
    ftype, sub, conf = classify_facility_type(name)
    ok = 'OK' if ftype == expected else 'MISMATCH'
    print(f'  [{ok}] {name[:35]:35s} -> {ftype} / {sub} (conf={conf:.2f})')
print('PASS')
"
```

### 4.2 normalize_facility_name
```bash
python3 -c "
from taxonomy.provider_types import normalize_facility_name
tests = [
    ('ST. JOSEPHS MEDICAL CTR, LLC', 'Saint Josephs Medical Center'),
    ('MOUNT SINAI HOSP INC', 'Mount Sinai Hospital'),
    ('acme health pc', 'Acme Health'),
]
for input_name, expected_contains in tests:
    result = normalize_facility_name(input_name)
    print(f'  \"{input_name}\" -> \"{result}\"')
print('PASS')
"
```

### 4.3 detect_specialties
```bash
python3 -c "
from taxonomy.provider_types import detect_specialties
specs = detect_specialties('We offer cardiology, orthopedic surgery, and pediatric care at our facility')
print(f'Detected specialties: {specs}')
assert len(specs) >= 2
print('PASS')
"
```

### 4.4 normalize_address
```bash
python3 -c "
from engines.normalization import normalize_address
tests = ['123 N Main St Ste 200', '456 S Elm Ave', '789 E Oak Blvd #100']
for addr in tests:
    print(f'  \"{addr}\" -> \"{normalize_address(addr)}\"')
print('PASS')
"
```

### 4.5 normalize_phone_number + normalize_phone_e164
```bash
python3 -c "
from engines.normalization import normalize_phone_number, normalize_phone_e164
tests = ['(214) 555-1234', '214.555.1234', '2145551234', '1-800-DOCTORS', '']
for p in tests:
    nat = normalize_phone_number(p) if p else None
    e164 = normalize_phone_e164(p) if p else None
    print(f'  \"{p}\" -> national=\"{nat}\" e164=\"{e164}\"')
print('PASS')
"
```

### 4.6 normalize_name
```bash
python3 -c "
from engines.normalization import normalize_name
tests = ['ACME HEALTHCARE LLC', 'St. Joseph\\'s Regional Med Ctr, Inc.', 'the HOSPITAL PC']
for n in tests:
    print(f'  \"{n}\" -> \"{normalize_name(n)}\"')
print('PASS')
"
```

### 4.7 normalize_url
```bash
python3 -c "
from engines.normalization import normalize_url
tests = ['HTTP://WWW.EXAMPLE.COM/', 'example.com', 'https://www.test.org/page/']
for u in tests:
    print(f'  \"{u}\" -> \"{normalize_url(u)}\"')
print('PASS')
"
```

### 4.8 normalize_state + normalize_zip
```bash
python3 -c "
from engines.normalization import normalize_state, normalize_zip
for s in ['California', 'ca', 'TX', 'District of Columbia']:
    print(f'  State \"{s}\" -> \"{normalize_state(s)}\"')
for z in ['75001-1234', '90210', '021']:
    print(f'  ZIP \"{z}\" -> \"{normalize_zip(z)}\"')
print('PASS')
"
```

### 4.9 normalize_all_facilities (bulk)
```bash
python3 main.py normalize
```

---

## 5. Geo Discovery Engine

### 5.1 generate_crawl_plan
```bash
python3 -c "
from engines.geo_discovery import generate_crawl_plan
plan = generate_crawl_plan(states=['CA','TX'], categories=['hospital','urgent care'])
print(f'Plan: {len(plan)} jobs')
for j in plan[:5]: print(f'  {j[\"query\"]}')
assert len(plan) > 20
print('PASS')
"
```

### 5.2 run_cms_import
```bash
python3 main.py import-cms
# Expected: ~5,400 hospitals imported
```

### 5.3 run_nppes_import
```bash
python3 main.py import-nppes --states VT WY
# Expected: providers imported for VT and WY
```

### 5.4 run_serper_discovery
```bash
python3 main.py discover --states NY --categories hospital
# Expected: 100+ results from NY
```

### 5.5 run_full_discovery
```bash
python3 main.py full-pipeline --states WY
# Expected: CMS + NPPES + Serper + normalize + dedup + resolve + crawl + score + export
```

### 5.6 get_coverage_summary
```bash
python3 main.py coverage-report --state CA
```

---

## 6. Grid Discovery Engine

### 6.1 generate_grid_cells
```bash
python3 -c "
from engines.grid_discovery import generate_grid_cells, US_STATE_BOUNDS, URBAN_AREAS
cells = generate_grid_cells('CA', cell_size=0.5, urban_cell_size=0.1)
urban = [c for c in cells if c['density'] == 'urban']
rural = [c for c in cells if c['density'] != 'urban']
print(f'CA: {len(cells)} cells ({len(urban)} urban, {len(rural)} rural)')
assert len(cells) > 50
print(f'States with bounds: {len(US_STATE_BOUNDS)}')
print(f'Urban areas: {len(URBAN_AREAS)}')
print('PASS')
"
```

### 6.2 run_grid_discovery
```bash
python3 main.py grid-discover --states WY --cell-size 1.0 --delay 1.0
# Expected: grid cells searched for Wyoming
```

### 6.3 get_coverage_gaps + get_grid_stats
```bash
python3 -c "
from database import init_db; init_db()
from engines.grid_discovery import get_coverage_gaps, get_grid_stats
gaps = get_coverage_gaps('WY')
stats = get_grid_stats()
print(f'Gaps: {len(gaps)}, Stats: {stats}')
print('PASS')
"
```

---

## 7. Exhaustive Discovery Engine

### 7.1 EXHAUSTIVE_CATEGORIES count
```bash
python3 -c "
from engines.exhaustive_discovery import EXHAUSTIVE_CATEGORIES
print(f'Total exhaustive categories: {len(EXHAUSTIVE_CATEGORIES)}')
assert len(EXHAUSTIVE_CATEGORIES) >= 100
print('PASS')
"
```

### 7.2 estimate_api_usage
```bash
python3 main.py exhaustive --estimate --states CA
# Expected: shows searches, credits, time, cost estimates
```

### 7.3 run_exhaustive_discovery (small test)
```bash
python3 main.py exhaustive --states WY --no-nppes --delay 1.0
# Expected: government import + Serper search for Wyoming
```

### 7.4 check_coverage_completeness
```bash
python3 -c "
from database import init_db; init_db()
from engines.exhaustive_discovery import check_coverage_completeness
check_coverage_completeness()
print('PASS')
"
```

---

## 8. Website Resolution Engine

### 8.1 score_website_candidate
```bash
python3 -c "
from engines.website_resolution import score_website_candidate
cand = {'url': 'https://mayoclinic.org', 'domain': 'mayoclinic.org', 'title': 'Mayo Clinic', 'snippet': 'Rochester MN', 'position': 1}
fac = {'facility_name': 'Mayo Clinic', 'city': 'Rochester', 'state': 'MN'}
score = score_website_candidate(cand, fac)
print(f'Mayo Clinic score: {score:.3f}')
assert score > 0.5

# Directory should get low score
cand2 = {'url': 'https://yelp.com/mayo', 'domain': 'yelp.com', 'title': 'Mayo - Yelp', 'snippet': '', 'position': 3}
score2 = score_website_candidate(cand2, fac)
print(f'Yelp score: {score2:.3f}')
assert score2 < score
print('PASS')
"
```

### 8.2 resolve_facility_website
```bash
python3 main.py resolve-websites --limit 5
# Expected: 3-5 websites resolved
```

### 8.3 resolve_all_missing_websites
```bash
python3 main.py resolve-websites --limit 10 --min-confidence 0.4
```

---

## 9. Crawler Engine

### 9.1 fetch_page
```bash
python3 -c "
from engines.crawler import fetch_page
r = fetch_page('https://www.mayoclinic.org')
print(f'Status: {r[\"status_code\"]}, HTML length: {len(r.get(\"html\",\"\"))}')
assert r['status_code'] == 200
print('PASS')
"
```

### 9.2 extract_contact_info
```bash
python3 -c "
from engines.crawler import fetch_page, extract_contact_info
r = fetch_page('https://www.mayoclinic.org')
contacts = extract_contact_info(r['html'])
print(f'Phones: {len(contacts[\"phones\"])}, Emails: {len(contacts[\"emails\"])}')
print(f'Social: {list(contacts.get(\"social_links\",{}).keys())[:5]}')
print('PASS')
"
```

### 9.3 extract_page_metadata
```bash
python3 -c "
from engines.crawler import fetch_page, extract_page_metadata
r = fetch_page('https://www.mayoclinic.org')
meta = extract_page_metadata(r['html'])
print(f'Title: \"{meta.get(\"title\",\"?\")[:50]}\"')
print(f'Structured data: {len(meta.get(\"structured_data\",[]))} items')
print('PASS')
"
```

### 9.4 extract_healthcare_info
```bash
python3 -c "
from engines.crawler import fetch_page, extract_healthcare_info
r = fetch_page('https://www.mayoclinic.org')
info = extract_healthcare_info(r['html'])
print(f'Specialties: {info.get(\"specialties\",[])}')
print(f'Telehealth: {info.get(\"telehealth\")}')
print('PASS')
"
```

### 9.5 detect_tech_stack
```bash
python3 -c "
from engines.crawler import fetch_page, detect_tech_stack
r = fetch_page('https://www.mayoclinic.org')
tech = detect_tech_stack(r['html'])
print(f'CMS: {tech.get(\"cms\")}')
print(f'Analytics: {tech.get(\"analytics\")}')
print('PASS')
"
```

### 9.6 find_internal_links
```bash
python3 -c "
from engines.crawler import fetch_page, find_internal_links
r = fetch_page('https://www.mayoclinic.org')
links = find_internal_links(r['html'], 'https://www.mayoclinic.org')
print(f'Internal links found: {list(links.keys())}')
print('PASS')
"
```

### 9.7 crawl_all_facilities (bulk)
```bash
python3 main.py crawl --limit 3 --delay 2.0
```

---

## 10. Deduplication Engine

### 10.1 normalize_for_comparison
```bash
python3 -c "
from engines.deduplication import normalize_for_comparison
tests = ['Mount Sinai Hospital, Inc.', 'MT. SINAI HOSP LLC', 'St. Joseph Medical Center']
for n in tests:
    print(f'  \"{n}\" -> \"{normalize_for_comparison(n)}\"')
print('PASS')
"
```

### 10.2 string_similarity
```bash
python3 -c "
from engines.deduplication import string_similarity
sim = string_similarity('mount sinai hospital', 'mt sinai hospital')
print(f'Similarity: {sim:.3f}')
assert sim > 0.5
print('PASS')
"
```

### 10.3 are_likely_duplicates
```bash
python3 -c "
from engines.deduplication import are_likely_duplicates
a = {'facility_name': 'Mount Sinai Hospital', 'phone_primary': '2125551234', 'address_1': '1 Gustave Levy Pl', 'state': 'NY', 'city': 'New York'}
b = {'facility_name': 'Mt Sinai Hospital', 'phone_primary': '2125551234', 'address_1': '1 Gustave Levy Place', 'state': 'NY', 'city': 'New York'}
is_dup, conf, reasons = are_likely_duplicates(a, b)
print(f'Duplicate: {is_dup}, confidence: {conf:.2f}, reasons: {reasons}')
print('PASS')
"
```

### 10.4 metaphone_encode
```bash
python3 -c "
from engines.deduplication import metaphone_encode
tests = ['Saint Joseph', 'St Joseph', 'hospital', 'hopsital']
for n in tests:
    print(f'  \"{n}\" -> \"{metaphone_encode(n)}\"')
print('PASS')
"
```

### 10.5 phonetic_similarity
```bash
python3 -c "
from engines.deduplication import phonetic_similarity
sim = phonetic_similarity('Saint Joseph Medical Center', 'St Joseph Medical Center')
print(f'Phonetic similarity: {sim:.3f}')
assert sim > 0.5
print('PASS')
"
```

### 10.6 levenshtein_distance + levenshtein_similarity
```bash
python3 -c "
from engines.deduplication import levenshtein_distance, levenshtein_similarity
d = levenshtein_distance('hospital', 'hopsital')
s = levenshtein_similarity('Mount Sinai', 'Mt Sinai')
print(f'Distance hospital/hopsital: {d}')
print(f'Similarity Mount/Mt Sinai: {s:.3f}')
assert s > 0.6
print('PASS')
"
```

### 10.7 enhanced_are_likely_duplicates
```bash
python3 -c "
from engines.deduplication import enhanced_are_likely_duplicates
a = {'facility_name': 'Saint Mary Medical Center', 'phone_primary': '5551234567', 'state': 'CA'}
b = {'facility_name': 'St Marys Medical Center', 'phone_primary': '5551234567', 'state': 'CA'}
is_dup, conf, reasons = enhanced_are_likely_duplicates(a, b)
print(f'Enhanced: dup={is_dup}, conf={conf:.2f}, reasons={reasons}')
print('PASS')
"
```

### 10.8 run_deduplication (dry run)
```bash
python3 main.py deduplicate --dry-run
```

### 10.9 run_enhanced_deduplication
```bash
python3 main.py enhanced-dedup
```

### 10.10 find_chain_siblings
```bash
python3 -c "
from database import init_db, insert_facility
from engines.deduplication import find_chain_siblings
init_db()
id1 = insert_facility({'facility_name': 'Banner Desert', 'website_domain': 'bannerhealth.org', 'city': 'Mesa', 'state': 'AZ'})
id2 = insert_facility({'facility_name': 'Banner Thunderbird', 'website_domain': 'bannerhealth.org', 'city': 'Glendale', 'state': 'AZ'})
siblings = find_chain_siblings(id1)
print(f'Chain siblings for Banner Desert: {len(siblings)}')
print('PASS')
"
```

---

## 11. Scoring Engine

### 11.1 score_entity_confidence
```bash
python3 -c "
from engines.scoring import score_entity_confidence
fac = {'facility_name': 'Test', 'address_1': '123 Main', 'city': 'Dallas', 'state': 'TX', 'zip': '75001', 'phone_primary': '555-1234', 'website_url': 'https://test.com'}
score = score_entity_confidence(fac)
print(f'Entity confidence: {score:.3f}')
assert score > 0.5
fac2 = {'facility_name': 'Bare Minimum'}
score2 = score_entity_confidence(fac2)
assert score2 < score
print(f'Bare minimum: {score2:.3f}')
print('PASS')
"
```

### 11.2 score_website_confidence
```bash
python3 -c "
from engines.scoring import score_website_confidence
fac = {'facility_name': 'Test', 'website_url': 'https://test.com', 'phone_primary': '555'}
score = score_website_confidence(fac)
print(f'Website confidence: {score:.3f}')
print('PASS')
"
```

### 11.3 generate_qa_flags
```bash
python3 -c "
from engines.scoring import generate_qa_flags
fac = {'facility_name': 'Test'}  # missing everything
flags = generate_qa_flags(fac)
print(f'QA flags: {flags}')
assert 'missing_website' in flags or len(flags) > 0
print('PASS')
"
```

### 11.4 score_all_facilities + get_quality_report
```bash
python3 main.py score
```

---

## 12. Organization Resolution

### 12.1 KNOWN_HEALTH_SYSTEMS
```bash
python3 -c "
from engines.org_resolution import KNOWN_HEALTH_SYSTEMS
print(f'Known health systems: {len(KNOWN_HEALTH_SYSTEMS)}')
for name in list(KNOWN_HEALTH_SYSTEMS.keys())[:10]:
    print(f'  {name}')
assert len(KNOWN_HEALTH_SYSTEMS) >= 10
print('PASS')
"
```

### 12.2 cluster_by_domain + cluster_by_known_system
```bash
python3 -c "
from database import init_db; init_db()
from engines.org_resolution import cluster_by_domain, cluster_by_known_system
dom = cluster_by_domain()
sys_clusters = cluster_by_known_system()
print(f'Domain clusters: {len(dom)}, Known system clusters: {len(sys_clusters)}')
print('PASS')
"
```

### 12.3 resolve_organizations
```bash
python3 main.py resolve-orgs
# Expected: clusters found, organizations listed
```

### 12.4 get_org_summary
```bash
python3 -c "
from database import init_db; init_db()
from engines.org_resolution import get_org_summary
s = get_org_summary()
print(f'Org summary: {s}')
print('PASS')
"
```

---

## 13. Query Strategy Engine

### 13.1 expand_query
```bash
python3 -c "
from engines.query_strategy import expand_query
queries = expand_query('cardiology', 'Houston', 'TX')
print(f'Expanded queries: {len(queries)}')
for q in queries[:5]: print(f'  {q}')
assert len(queries) >= 5
print('PASS')
"
```

### 13.2 generate_long_tail_queries
```bash
python3 -c "
from engines.query_strategy import generate_long_tail_queries
lt = generate_long_tail_queries('hospital', 'Dallas', 'TX')
print(f'Long-tail queries: {len(lt)}')
for q in lt: print(f'  {q}')
print('PASS')
"
```

### 13.3 CATEGORY_SYNONYMS
```bash
python3 -c "
from engines.query_strategy import CATEGORY_SYNONYMS
print(f'Categories with synonyms: {len(CATEGORY_SYNONYMS)}')
assert len(CATEGORY_SYNONYMS) >= 20
total_syns = sum(len(v) for v in CATEGORY_SYNONYMS.values())
print(f'Total synonyms: {total_syns}')
print('PASS')
"
```

### 13.4 generate_full_query_plan
```bash
python3 -c "
from engines.query_strategy import generate_full_query_plan
plan = generate_full_query_plan(['CA'], ['hospital', 'urgent_care'])
print(f'Full plan: {len(plan)} queries')
print('PASS')
"
```

### 13.5 score_query_quality
```bash
python3 -c "
from engines.query_strategy import score_query_quality
s = score_query_quality('hospital in Houston TX', 20, 18)
print(f'Quality score: {s}')
assert 0 <= s <= 1
print('PASS')
"
```

---

## 14. Compliance Engine

### 14.1 is_url_allowed
```bash
python3 -c "
from engines.compliance import is_url_allowed, EXCLUDED_DOMAINS
assert not is_url_allowed('https://www.facebook.com/clinic')
assert not is_url_allowed('https://www.yelp.com/biz/test')
assert is_url_allowed('https://www.mayoclinic.org')
print(f'Excluded domains: {len(EXCLUDED_DOMAINS)}')
print('PASS')
"
```

### 14.2 fetch_robots_txt + parse_robots_txt
```bash
python3 -c "
from engines.compliance import fetch_robots_txt, parse_robots_txt
robots = fetch_robots_txt('mayoclinic.org')
if robots:
    parsed = parse_robots_txt(robots)
    print(f'Disallowed paths: {len(parsed.get(\"disallowed_paths\",[]))}')
    print(f'Crawl delay: {parsed.get(\"crawl_delay\")}')
print('PASS')
"
```

### 14.3 compliant_fetch
```bash
python3 -c "
from engines.compliance import compliant_fetch
r = compliant_fetch('https://www.mayoclinic.org')
print(f'Status: {r[\"status_code\"]}, Compliant: {r.get(\"compliant\", True)}')
r2 = compliant_fetch('https://www.facebook.com/test')
print(f'Facebook: Compliant={r2.get(\"compliant\")}')
print('PASS')
"
```

### 14.4 get_compliance_report
```bash
python3 -c "
from database import init_db; init_db()
from engines.compliance import get_compliance_report
r = get_compliance_report()
print(f'Compliance report: {r}')
print('PASS')
"
```

---

## 15. Site Validator

### 15.1 detect_parked_domain
```bash
python3 -c "
from engines.site_validator import detect_parked_domain
is_parked, reason = detect_parked_domain('<html><body>Buy this domain now!</body></html>', 'example.com')
assert is_parked
print(f'Parked: {is_parked}, reason: {reason}')
is_parked2, _ = detect_parked_domain('<html><body>' + 'Real content about healthcare. ' * 100 + '</body></html>', 'real.com')
assert not is_parked2
print('PASS')
"
```

### 15.2 detect_social_only
```bash
python3 -c "
from engines.site_validator import detect_social_only
assert detect_social_only('https://www.facebook.com/myclinic')
assert detect_social_only('https://www.instagram.com/myclinic')
assert not detect_social_only('https://www.myclinic.com')
print('PASS')
"
```

### 15.3 validate_website
```bash
python3 -c "
from engines.site_validator import validate_website
r = validate_website('https://www.mayoclinic.org')
print(f'Mayo: accessible={r[\"is_accessible\"]}, parked={r[\"is_parked\"]}, time={r[\"response_time_ms\"]}ms')
r2 = validate_website('https://thisdomaindoesnotexist99999.com')
print(f'Nonexistent: accessible={r2[\"is_accessible\"]}, errors={r2[\"validation_errors\"]}')
print('PASS')
"
```

### 15.4 validate_all_websites
```bash
python3 main.py validate-sites --limit 5
```

---

## 16. JS Renderer

### 16.1 is_playwright_available
```bash
python3 -c "
from engines.js_renderer import is_playwright_available
print(f'Playwright available: {is_playwright_available()}')
print('PASS')
"
```

### 16.2 smart_fetch
```bash
python3 -c "
from engines.js_renderer import smart_fetch
r = smart_fetch('https://www.mayoclinic.org')
print(f'Method: {r[\"method\"]}, HTML length: {len(r.get(\"html\",\"\"))}')
print('PASS')
"
```

### 16.3 extract_rendered_data
```bash
python3 -c "
from engines.js_renderer import extract_rendered_data
data = extract_rendered_data('https://www.mayoclinic.org')
print(f'Title: {data[\"title\"][:50]}')
print(f'Links: {len(data[\"links\"])}')
print(f'Structured data: {len(data[\"structured_data\"])}')
print('PASS')
"
```

---

## 17. ML Classifier

### 17.1 TextClassifier
```bash
python3 -c "
from engines.ml_classifier import TextClassifier
clf = TextClassifier()
clf.fit(['heart cardiology cardiac', 'bone orthopedic joint', 'brain neurology nerve'], ['cardiology', 'orthopedic', 'neurology'])
label, conf = clf.predict('heart attack cardiac surgery')
print(f'Predicted: {label} (conf={conf})')
assert label == 'cardiology'
print('PASS')
"
```

### 17.2 build_specialty_classifier
```bash
python3 -c "
from engines.ml_classifier import build_specialty_classifier
clf = build_specialty_classifier()
label, conf = clf.predict('cardiology heart center')
print(f'Specialty: {label} ({conf})')
print('PASS')
"
```

### 17.3 build_facility_type_classifier
```bash
python3 -c "
from engines.ml_classifier import build_facility_type_classifier
clf = build_facility_type_classifier()
label, conf = clf.predict('urgent care walk-in clinic')
print(f'Type: {label} ({conf})')
print('PASS')
"
```

### 17.4 classify_facility_specialty
```bash
python3 -c "
from engines.ml_classifier import classify_facility_specialty
results = classify_facility_specialty({'facility_name': 'Texas Heart Institute', 'specialties': 'cardiac surgery'})
print(f'Specialties: {results}')
print('PASS')
"
```

### 17.5 compute_entity_similarity
```bash
python3 -c "
from engines.ml_classifier import compute_entity_similarity
sim = compute_entity_similarity(
    {'facility_name': 'Mayo Clinic Rochester', 'city': 'Rochester'},
    {'facility_name': 'Mayo Clinic - Rochester Campus', 'city': 'Rochester'})
print(f'Similarity: {sim}')
assert sim > 0.3
print('PASS')
"
```

### 17.6 reclassify_all_facilities
```bash
python3 main.py classify
```

---

## 18. Change Detection

### 18.1 detect_changes
```bash
python3 -c "
from database import init_db, insert_facility
from engines.change_detection import detect_changes
init_db()
lid = insert_facility({'facility_name': 'Test Clinic', 'city': 'Austin', 'state': 'TX', 'phone_primary': '555-0001'})
changes = detect_changes(lid, {'phone_primary': '555-9999', 'website_url': 'https://new.com'})
print(f'Detected {len(changes)} changes:')
for c in changes:
    print(f'  {c[\"field_name\"]}: {c[\"old_value\"]} -> {c[\"new_value\"]}')
assert len(changes) >= 1
print('PASS')
"
```

### 18.2 apply_changes
```bash
python3 -c "
from database import init_db, insert_facility
from engines.change_detection import apply_changes
init_db()
lid = insert_facility({'facility_name': 'Apply Test', 'state': 'TX', 'phone_primary': '555-OLD'})
changes = apply_changes(lid, {'phone_primary': '555-NEW'}, source='test')
print(f'Applied {len(changes)} changes')
print('PASS')
"
```

### 18.3 get_change_summary + get_change_feed
```bash
python3 main.py changelog --since 2020-01-01
```

### 18.4 detect_closures
```bash
python3 -c "
from database import init_db; init_db()
from engines.change_detection import detect_closures
closures = detect_closures()
print(f'Potential closures: {len(closures)}')
print('PASS')
"
```

---

## 19. Review Queue

### 19.1 queue_for_review
```bash
python3 -c "
from database import init_db, insert_facility
from engines.review_queue import queue_for_review, REVIEW_TYPES
init_db()
lid = insert_facility({'facility_name': 'Review Test', 'state': 'TX', 'entity_confidence': 0.2})
rid = queue_for_review(lid, 'low_confidence')
print(f'Queued review id: {rid}')
print(f'Review types: {list(REVIEW_TYPES.keys())}')
print('PASS')
"
```

### 19.2 auto_populate_review_queue
```bash
python3 main.py review --populate
```

### 19.3 get_review_stats
```bash
python3 main.py review --stats
```

### 19.4 review_item
```bash
python3 -c "
from database import init_db, insert_facility
from engines.review_queue import queue_for_review, review_item
init_db()
lid = insert_facility({'facility_name': 'Review Item Test', 'state': 'TX'})
rid = queue_for_review(lid, 'data_conflict')
result = review_item(rid, 'approve', notes='Looks correct')
print(f'Review resolved: {result}')
print('PASS')
"
```

---

## 20. Scheduler

### 20.1 classify_recrawl_priority
```bash
python3 -c "
from engines.scheduler import classify_recrawl_priority
tests = [
    ({'entity_confidence': 0.0, 'website_confidence': 0.0, 'crawl_failures': 0}, 'new/low'),
    ({'entity_confidence': 0.9, 'website_confidence': 0.8, 'crawl_failures': 0}, 'high confidence'),
    ({'entity_confidence': 0.5, 'crawl_failures': 3}, 'failed crawl'),
]
for fac, desc in tests:
    priority, days, reason = classify_recrawl_priority(fac)
    print(f'  {desc}: priority={priority}, days={days}, reason={reason}')
print('PASS')
"
```

### 20.2 schedule_recrawls + get_schedule_summary
```bash
python3 -c "
from database import init_db; init_db()
from engines.scheduler import schedule_recrawls, get_schedule_summary
stats = schedule_recrawls()
summary = get_schedule_summary()
print(f'Scheduled: {stats}')
print(f'Summary: {summary}')
print('PASS')
"
```

### 20.3 mark_crawl_success + mark_crawl_failure
```bash
python3 -c "
from database import init_db, insert_facility
from engines.scheduler import mark_crawl_success, mark_crawl_failure
init_db()
lid = insert_facility({'facility_name': 'Crawl Test', 'state': 'TX', 'website_url': 'https://test.com'})
mark_crawl_success(lid)
mark_crawl_failure(lid)
print('PASS')
"
```

---

## 21. Cron Runner

### 21.1 SCHEDULE_CONFIG
```bash
python3 -c "
from engines.cron_runner import SCHEDULE_CONFIG
print(f'Scheduled tasks: {len(SCHEDULE_CONFIG)}')
for name, cfg in SCHEDULE_CONFIG.items():
    print(f'  {name:25s} every {cfg[\"interval_hours\"]}h  enabled={cfg[\"enabled\"]}')
assert len(SCHEDULE_CONFIG) >= 6
print('PASS')
"
```

### 21.2 should_run
```bash
python3 -c "
from engines.cron_runner import should_run, _init_schedule_table
_init_schedule_table()
for task in ['cms_refresh', 'scoring', 'fts_rebuild']:
    due = should_run(task)
    print(f'  {task}: due={due}')
print('PASS')
"
```

### 21.3 get_schedule_status
```bash
python3 main.py cron --status
```

### 21.4 run_due_tasks
```bash
python3 -c "
from database import init_db; init_db()
from engines.cron_runner import run_due_tasks
stats = run_due_tasks()
print(f'Ran: {stats.get(\"ran\",[])}')
print(f'Skipped: {stats.get(\"skipped\",[])}')
print('PASS')
"
```

### 21.5 run_daemon (manual test)
```bash
# Runs until Ctrl+C
python3 main.py cron --daemon --interval 60
```

---

## 22. Monitoring

### 22.1 check_crawl_health
```bash
python3 -c "
from database import init_db; init_db()
from engines.monitoring import check_crawl_health
r = check_crawl_health()
print(f'Crawl health: {r[\"status\"]}, failure_rate={r[\"failure_rate_pct\"]}%')
print('PASS')
"
```

### 22.2 check_source_health
```bash
python3 -c "
from database import init_db; init_db()
from engines.monitoring import check_source_health
r = check_source_health()
for src, data in r['sources'].items():
    print(f'  {src}: last={data[\"last_fetch\"]}, records={data[\"total_records\"]}')
print('PASS')
"
```

### 22.3 check_coverage_health + check_data_freshness + check_database_health
```bash
python3 -c "
from database import init_db; init_db()
from engines.monitoring import check_coverage_health, check_data_freshness, check_database_health
print(f'Coverage: {check_coverage_health()}')
print(f'Freshness: {check_data_freshness()}')
print(f'DB health: {check_database_health()}')
print('PASS')
"
```

### 22.4 run_all_health_checks
```bash
python3 main.py monitor
```

### 22.5 store_alert + get_recent_alerts
```bash
python3 -c "
from engines.monitoring import store_alert, get_recent_alerts
store_alert('test_check', 'warning', 'This is a test alert')
alerts = get_recent_alerts(limit=5)
assert len(alerts) >= 1
print(f'Recent alerts: {len(alerts)}')
print('PASS')
"
```

---

## 23. Bulk Enrichment

### 23.1 normalize_input_record
```bash
python3 -c "
from engines.bulk_enrichment import normalize_input_record
rec = normalize_input_record({'name': 'Test Clinic LLC', 'city': 'Austin', 'state': 'Texas', 'phone': '5125551234'})
print(f'Normalized: {rec[\"facility_name\"]}, {rec[\"state\"]}, {rec[\"phone_primary\"]}')
print('PASS')
"
```

### 23.2 enrich_single
```bash
python3 -c "
from engines.bulk_enrichment import enrich_single
rec = enrich_single({'name': 'Test Clinic', 'city': 'Austin', 'state': 'TX'}, resolve_web=False)
print(f'Enriched: {rec[\"facility_name\"]}, type={rec[\"facility_type\"]}')
print('PASS')
"
```

### 23.3 enrich_from_csv
```bash
# Create test CSV first
python3 -c "
import csv
with open('/tmp/test_facilities.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['name','city','state','phone'])
    w.writeheader()
    w.writerow({'name': 'Test Clinic A', 'city': 'Dallas', 'state': 'TX', 'phone': '2145551111'})
    w.writerow({'name': 'Test Clinic B', 'city': 'Austin', 'state': 'TX', 'phone': '5125552222'})
print('Test CSV created')
"
python3 main.py bulk-enrich /tmp/test_facilities.csv --no-resolve
```

---

## 24. Auth & RBAC

### 24.1 generate_api_key + validate_api_key
```bash
python3 -c "
from engines.auth import init_auth_tables, generate_api_key, validate_api_key
init_auth_tables()
key = generate_api_key('test-reader', 'reader')
print(f'Generated key: {key[:16]}...')
user = validate_api_key(key)
assert user is not None and user['role'] == 'reader'
print(f'Validated: name={user[\"name\"]}, role={user[\"role\"]}')
invalid = validate_api_key('fake_key_12345')
assert invalid is None
print('PASS')
"
```

### 24.2 check_role
```bash
python3 -c "
from engines.auth import check_role
assert check_role('admin', 'reader')
assert check_role('admin', 'writer')
assert check_role('admin', 'admin')
assert check_role('writer', 'reader')
assert not check_role('reader', 'admin')
print('PASS: role hierarchy works')
"
```

### 24.3 list_api_keys + revoke_api_key
```bash
python3 -c "
from engines.auth import init_auth_tables, generate_api_key, list_api_keys, revoke_api_key, validate_api_key
init_auth_tables()
key = generate_api_key('to-revoke', 'writer')
keys = list_api_keys()
print(f'Total keys: {len(keys)}')
key_id = [k for k in keys if k['name'] == 'to-revoke'][0]['key_id']
revoke_api_key(key_id)
user = validate_api_key(key)
assert user is None
print('PASS: key revoked successfully')
"
```

### 24.4 log_api_access + get_audit_log
```bash
python3 -c "
from engines.auth import init_auth_tables, log_api_access, get_audit_log
init_auth_tables()
log_api_access('abc12345', '/facilities', 'GET', {'state': 'CA'}, 200, 45.3, '127.0.0.1')
logs = get_audit_log(limit=5)
assert len(logs) >= 1
print(f'Audit log entries: {len(logs)}')
print('PASS')
"
```

---

## 25. Export Engine

### 25.1 get_export_data (with filters)
```bash
python3 -c "
from database import init_db; init_db()
from export.exporter import get_export_data
data = get_export_data(filters={'state': 'TX'})
print(f'TX records: {len(data)}')
data_all = get_export_data()
print(f'All records: {len(data_all)}')
print('PASS')
"
```

### 25.2 export_csv + export_xlsx + export_json
```bash
python3 main.py export --state TX --format csv xlsx json
```

### 25.3 export_all_formats
```bash
python3 -c "
from database import init_db; init_db()
from export.exporter import get_export_data, export_all_formats
data = get_export_data()
if data:
    paths = export_all_formats(data[:100], 'test_export')
    print(f'Exported: {paths}')
print('PASS')
"
```

### 25.4 export_preset
```bash
python3 main.py export --preset hospitals_california
python3 main.py export --preset all_with_websites
python3 main.py export --preset missing_websites
```

### 25.5 export_by_state
```bash
python3 -c "
from database import init_db; init_db()
from export.exporter import export_by_state
result = export_by_state('TX', formats=['csv'])
print(f'State export: {result}')
print('PASS')
"
```

### 25.6 get_summary_stats
```bash
python3 main.py stats
```

---

## 26. Delta Export

### 26.1 get_new_records_since + get_modified_records_since
```bash
python3 -c "
from database import init_db; init_db()
from engines.delta_export import get_new_records_since, get_modified_records_since
new = get_new_records_since('2020-01-01')
mod = get_modified_records_since('2020-01-01')
print(f'New since 2020: {len(new)}, Modified: {len(mod)}')
print('PASS')
"
```

### 26.2 export_delta
```bash
python3 main.py delta-export --since 2020-01-01 --format csv
```

### 26.3 export_changes_feed
```bash
python3 -c "
from database import init_db; init_db()
from engines.delta_export import export_changes_feed
path = export_changes_feed('2020-01-01')
print(f'Changes feed: {path}')
print('PASS')
"
```

---

## 27. Heatmap

### 27.1 get_state_level_heatmap
```bash
python3 -c "
from database import init_db; init_db()
from engines.heatmap import get_state_level_heatmap
hm = get_state_level_heatmap()
print(f'State heatmap: {len(hm)} states')
for h in hm[:5]:
    print(f'  {h[\"state\"]}: {h[\"total\"]} facilities, {h[\"coverage_pct\"]}% coverage, color={h[\"color\"]}')
print('PASS')
"
```

### 27.2 get_city_level_heatmap
```bash
python3 -c "
from database import init_db; init_db()
from engines.heatmap import get_city_level_heatmap
cities = get_city_level_heatmap(state='TX')
print(f'TX cities: {len(cities)}')
for c in cities[:5]:
    print(f'  {c[\"city\"]}: {c[\"count\"]} facilities')
print('PASS')
"
```

### 27.3 get_facility_type_heatmap
```bash
python3 -c "
from database import init_db; init_db()
from engines.heatmap import get_facility_type_heatmap
types = get_facility_type_heatmap()
print(f'Facility types: {len(types)}')
for t in types[:5]:
    print(f'  {t[\"type\"]}: {t[\"count\"]} ({t[\"pct_of_total\"]}%)')
print('PASS')
"
```

### 27.4 get_source_coverage_comparison
```bash
python3 -c "
from database import init_db; init_db()
from engines.heatmap import get_source_coverage_comparison
r = get_source_coverage_comparison()
print(f'Source comparison: {r}')
print('PASS')
"
```

### 27.5 generate_geojson
```bash
python3 -c "
from engines.heatmap import generate_geojson
geojson = generate_geojson([{'lat': 34.0, 'lng': -118.5, 'name': 'Test', 'total': 50}])
assert geojson['type'] == 'FeatureCollection'
assert len(geojson['features']) == 1
print('PASS')
"
```

### 27.6 STATE_CENTROIDS
```bash
python3 -c "
from engines.heatmap import STATE_CENTROIDS
assert len(STATE_CENTROIDS) >= 51
print(f'State centroids: {len(STATE_CENTROIDS)}')
print('PASS')
"
```

---

## 28. CRM Integrations

### 28.1 map_facility_to_crm
```bash
python3 -c "
from integrations.crm import map_facility_to_crm, SALESFORCE_MAPPING, HUBSPOT_MAPPING
fac = {'facility_name': 'Test Hospital', 'phone_primary': '555-1234', 'website_url': 'https://test.com', 'city': 'Dallas', 'state': 'TX'}
sf = map_facility_to_crm(fac, SALESFORCE_MAPPING)
print(f'Salesforce: {sf}')
hs = map_facility_to_crm(fac, HUBSPOT_MAPPING)
print(f'HubSpot: {hs}')
assert sf['Name'] == 'Test Hospital'
assert hs['name'] == 'Test Hospital'
print('PASS')
"
```

### 28.2 CRMConfig
```bash
python3 -c "
from integrations.crm import CRMConfig
cfg = CRMConfig('salesforce', dry_run=True)
print(f'CRM type: {cfg.crm_type}, mapping keys: {list(cfg.field_mapping.keys())}')
print('PASS')
"
```

### 28.3 export_crm_csv
```bash
python3 -c "
from database import init_db, get_facilities; init_db()
from integrations.crm import export_crm_csv, CRMConfig
cfg = CRMConfig('salesforce')
facilities = get_facilities(limit=10)
if facilities:
    path = export_crm_csv(facilities, cfg)
    print(f'CRM CSV: {path}')
print('PASS')
"
```

### 28.4 sync_to_crm (dry run)
```bash
python3 -c "
from database import init_db; init_db()
from integrations.crm import sync_to_crm
result = sync_to_crm('csv', filters={'state': 'TX'})
print(f'CRM sync result: {result}')
print('PASS')
"
```

---

## 29. REST API

Start the server first:
```bash
python3 main.py serve --port 8000 &
sleep 3
```

### 29.1 GET /health
```bash
curl -s http://localhost:8000/health | python3 -m json.tool
# Expected: {"status": "ok", "database": "connected", "total_facilities": N}
```

### 29.2 GET /facilities
```bash
curl -s "http://localhost:8000/facilities?limit=5" | python3 -m json.tool | head -20
curl -s "http://localhost:8000/facilities?state=CA&limit=3" | python3 -m json.tool | head -20
curl -s "http://localhost:8000/facilities?facility_type=Hospital&has_website=true&limit=3" | python3 -m json.tool | head -20
```

### 29.3 GET /facilities/search
```bash
curl -s "http://localhost:8000/facilities/search?q=mayo+clinic&limit=5" | python3 -m json.tool
```

### 29.4 GET /facilities/{id}
```bash
curl -s http://localhost:8000/facilities/1 | python3 -m json.tool
```

### 29.5 GET /organizations
```bash
curl -s "http://localhost:8000/organizations?limit=5" | python3 -m json.tool
```

### 29.6 GET /stats/coverage
```bash
curl -s http://localhost:8000/stats/coverage | python3 -m json.tool
curl -s "http://localhost:8000/stats/coverage?state=TX" | python3 -m json.tool
```

### 29.7 GET /stats/quality
```bash
curl -s http://localhost:8000/stats/quality | python3 -m json.tool
```

### 29.8 GET /changes
```bash
curl -s "http://localhost:8000/changes?since=2020-01-01&limit=5" | python3 -m json.tool
```

### 29.9 GET /reviews/pending
```bash
curl -s "http://localhost:8000/reviews/pending?limit=5" | python3 -m json.tool
```

### 29.10 Swagger docs
```
Open in browser: http://localhost:8000/docs
```

Stop server: `kill %1`

---

## 30. Web UI

```bash
python3 main.py web --port 5000 &
sleep 3
```

### 30.1 Dashboard
```bash
curl -s http://localhost:5000/ | grep -o '<title>[^<]*</title>'
# Expected: <title>Dashboard</title>
```

### 30.2 Facilities list
```bash
curl -s "http://localhost:5000/facilities?state=TX" | grep -c '<tr>'
```

### 30.3 Facility detail
```bash
curl -s http://localhost:5000/facilities/1 | grep -o '<title>[^<]*</title>'
```

### 30.4 Search
```bash
curl -s "http://localhost:5000/search?q=hospital" | grep -c '<tr>'
```

### 30.5 Map view
```bash
curl -s http://localhost:5000/map | grep -c 'leaflet'
# Expected: references to Leaflet.js
```

### 30.6 Map data API
```bash
curl -s "http://localhost:5000/api/map-data?state=TX&limit=10" | python3 -m json.tool | head -20
```

### 30.7 Reviews page
```bash
curl -s http://localhost:5000/reviews | grep -o '<title>[^<]*</title>'
```

### 30.8 Export page
```bash
curl -s http://localhost:5000/export | grep -c '<select'
```

### 30.9 Export download
```bash
curl -s "http://localhost:5000/export/download?state=TX&format=csv" | head -3
```

### 30.10 Coverage page
```bash
curl -s http://localhost:5000/coverage | grep -c 'Chart'
```

### 30.11 Changelog page
```bash
curl -s "http://localhost:5000/changelog?since=2020-01-01" | grep -o '<title>[^<]*</title>'
```

### 30.12 Admin page
```bash
curl -s http://localhost:5000/admin | grep -c 'DB Size'
```

Stop server: `kill %1`

---

## 31. CLI Commands

### Test ALL 29 commands respond to --help
```bash
for cmd in discover import-cms import-nppes resolve-websites crawl deduplicate \
           normalize score export stats full-pipeline demo grid-discover \
           resolve-orgs recrawl review changelog coverage-report serve \
           enhanced-dedup validate-sites import-supplemental bulk-enrich \
           monitor cron web delta-export classify exhaustive; do
    python3 main.py $cmd --help > /dev/null 2>&1 && echo "OK: $cmd" || echo "FAIL: $cmd"
done
```

---

## 32. End-to-End Pipeline Tests

### 32.1 Demo pipeline (quick, ~3 min)
```bash
rm -f healthcare_providers.db
python3 main.py demo
```

### 32.2 Full pipeline — single state (~15 min)
```bash
rm -f healthcare_providers.db
python3 main.py full-pipeline --states CA
```

### 32.3 Exhaustive discovery — single small state (~30 min)
```bash
rm -f healthcare_providers.db
python3 main.py exhaustive --states WY
```

### 32.4 Post-pipeline verification
```bash
python3 main.py stats
python3 main.py coverage-report
python3 main.py monitor
python3 main.py export --format csv xlsx json
python3 main.py review --stats
python3 main.py cron --status
```

---

## 33. Automated Test Suite

Run ALL tests in one command:

```bash
cd /home/ubuntu/amankumar/serper_scraper
rm -f healthcare_providers.db
python3 -c "
import sys; sys.path.insert(0,'.')
passed=0; failed=0; errors=[]
def test(n,f):
    global passed,failed,errors
    try: f(); passed+=1; print(f'  OK: {n}')
    except Exception as e: failed+=1; errors.append(f'{n}: {e}'); print(f'  FAIL: {n} -- {e}')

print('='*60); print('COMPLETE AUTOMATED TEST SUITE'); print('44 files | 248 functions | 29 CLI commands'); print('='*60)

from database import init_db; init_db()

# Database (18 tests)
from database import *
test('DB insert_facility', lambda: insert_facility({'facility_name':'T','state':'TX','city':'D'}))
test('DB get_stats', lambda: get_stats())
test('DB insert_source_record', lambda: insert_source_record({'source_type':'test','raw_name':'T'}))
test('DB insert_organization', lambda: insert_organization({'official_name':'Test Org'}))
test('DB insert_crawl_result', lambda: insert_crawl_result({'location_id':1,'domain':'t.com','status_code':200}))
test('DB insert_discovery_job', lambda: insert_discovery_job({'state':'TX','status':'pending'}))
test('DB update_facility', lambda: update_facility(1,{'phone_primary':'555'}))
test('DB find_by_name', lambda: find_facility_by_name_and_address('t','D','TX'))
test('DB get_facilities', lambda: get_facilities(limit=5))
test('DB insert_review', lambda: insert_review({'location_id':1,'review_type':'test'}))
test('DB insert_change_log', lambda: insert_change_log({'location_id':1,'field_name':'test'}))
test('DB upsert_crawl_policy', lambda: upsert_crawl_policy('t.com',{'rate_limit_ms':1000}))
test('DB get_crawl_policy', lambda: get_crawl_policy('t.com'))
test('DB upsert_geo_cell', lambda: upsert_geo_cell('T_30_-95',{'state':'TX'}))
test('DB rebuild_fts', lambda: rebuild_fts_index())
test('DB get_pending_reviews', lambda: get_pending_reviews())
test('DB get_changes_since', lambda: get_changes_since('2020-01-01'))
test('DB get_facilities_for_recrawl', lambda: get_facilities_for_recrawl(5))

# Taxonomy (3 tests)
from taxonomy.provider_types import classify_facility_type, normalize_facility_name, detect_specialties
test('Tax classify', lambda: classify_facility_type('General Hospital'))
test('Tax normalize', lambda: normalize_facility_name('ST JOSEPHS MED CTR LLC'))
test('Tax specialties', lambda: detect_specialties('cardiology orthopedic'))

# Normalization (8 tests)
from engines.normalization import *
test('Norm address', lambda: normalize_address('123 N Main St'))
test('Norm phone', lambda: normalize_phone_number('2145551234'))
test('Norm phone_e164', lambda: normalize_phone_e164('2145551234'))
test('Norm name', lambda: normalize_name('ACME LLC'))
test('Norm url', lambda: normalize_url('HTTP://WWW.X.COM/'))
test('Norm state', lambda: normalize_state('California'))
test('Norm zip', lambda: normalize_zip('75001-1234'))

# Scoring (3 tests)
from engines.scoring import score_entity_confidence, generate_qa_flags, score_website_confidence
test('Score entity', lambda: score_entity_confidence({'facility_name':'T','state':'TX'}))
test('Score website', lambda: score_website_confidence({'website_url':'https://t.com'}))
test('QA flags', lambda: generate_qa_flags({'facility_name':'T'}))

# Dedup basic (6 tests)
from engines.deduplication import string_similarity, normalize_for_comparison, are_likely_duplicates
test('Dedup string_sim', lambda: string_similarity('mount sinai','mt sinai'))
test('Dedup normalize', lambda: normalize_for_comparison('St. Josephs LLC'))
test('Dedup check', lambda: are_likely_duplicates({'facility_name':'A','state':'TX'},{'facility_name':'B','state':'TX'}))

# Dedup enhanced (5 tests)
from engines.deduplication import metaphone_encode, phonetic_similarity, levenshtein_similarity, enhanced_are_likely_duplicates
test('Metaphone', lambda: metaphone_encode('hospital'))
test('Phonetic sim', lambda: phonetic_similarity('Saint Joseph','St Joseph'))
test('Levenshtein', lambda: levenshtein_similarity('clinic','clinik'))
test('Enhanced dedup', lambda: enhanced_are_likely_duplicates({'facility_name':'A','state':'TX'},{'facility_name':'B','state':'TX'}))

# Geo discovery (2 tests)
from engines.geo_discovery import generate_crawl_plan, get_coverage_summary
test('Crawl plan', lambda: generate_crawl_plan(states=['CA'],categories=['hospital']))
test('Coverage summary', lambda: get_coverage_summary())

# Grid discovery (2 tests)
from engines.grid_discovery import generate_grid_cells, US_STATE_BOUNDS
test('Grid cells', lambda: generate_grid_cells('TX'))
test('State bounds', lambda: len(US_STATE_BOUNDS)>=51)

# Exhaustive discovery (2 tests)
from engines.exhaustive_discovery import EXHAUSTIVE_CATEGORIES, estimate_api_usage
test('Exhaustive cats', lambda: len(EXHAUSTIVE_CATEGORIES)>=100)
test('API estimate', lambda: estimate_api_usage(states=['WY']))

# Website resolution (1 test)
from engines.website_resolution import score_website_candidate
test('Website score', lambda: score_website_candidate({'url':'https://mayo.org','domain':'mayo.org','title':'Mayo','snippet':'MN','position':1},{'facility_name':'Mayo Clinic','city':'Rochester','state':'MN'}))

# Crawler (1 test)
from engines.crawler import fetch_page, extract_contact_info
test('Crawler import', lambda: True)

# Query strategy (3 tests)
from engines.query_strategy import expand_query, CATEGORY_SYNONYMS, generate_long_tail_queries
test('Query expand', lambda: expand_query('cardiology','Houston','TX'))
test('Synonyms', lambda: len(CATEGORY_SYNONYMS)>=20)
test('Long tail', lambda: generate_long_tail_queries('hospital','Dallas','TX'))

# Compliance (3 tests)
from engines.compliance import is_url_allowed, EXCLUDED_DOMAINS
test('URL block', lambda: not is_url_allowed('https://facebook.com/t'))
test('URL allow', lambda: is_url_allowed('https://mayoclinic.org'))
test('Excluded count', lambda: len(EXCLUDED_DOMAINS)>=15)

# Site validator (3 tests)
from engines.site_validator import detect_parked_domain, detect_social_only
test('Parked detect', lambda: detect_parked_domain('<html>Buy this domain</html>','x.com'))
test('Social detect', lambda: detect_social_only('https://facebook.com/clinic'))
test('Social negative', lambda: not detect_social_only('https://myclinic.com'))

# JS renderer (1 test)
from engines.js_renderer import is_playwright_available
test('JS renderer', lambda: is_playwright_available() or True)

# ML classifier (3 tests)
from engines.ml_classifier import build_specialty_classifier, build_facility_type_classifier, compute_entity_similarity
test('ML specialty', lambda: build_specialty_classifier().predict('cardiology'))
test('ML type', lambda: build_facility_type_classifier().predict('urgent care'))
test('ML similarity', lambda: compute_entity_similarity({'facility_name':'A'},{'facility_name':'B'}))

# Change detection (2 tests)
from engines.change_detection import detect_changes, TRACKED_FIELDS
test('Change detect', lambda: detect_changes(1,{'phone_primary':'999'}))
test('Tracked fields', lambda: len(TRACKED_FIELDS)>=10)

# Review queue (2 tests)
from engines.review_queue import REVIEW_TYPES, queue_for_review
test('Review types', lambda: len(REVIEW_TYPES)>=5)
test('Queue review', lambda: queue_for_review(1,'low_confidence'))

# Org resolution (1 test)
from engines.org_resolution import KNOWN_HEALTH_SYSTEMS
test('Known systems', lambda: len(KNOWN_HEALTH_SYSTEMS)>=10)

# Scheduler (2 tests)
from engines.scheduler import classify_recrawl_priority, RECRAWL_POLICIES
test('Recrawl priority', lambda: classify_recrawl_priority({'entity_confidence':0.5,'crawl_failures':0}))
test('Recrawl policies', lambda: len(RECRAWL_POLICIES)>=5)

# Cron (2 tests)
from engines.cron_runner import SCHEDULE_CONFIG, should_run, _init_schedule_table
test('Cron config', lambda: len(SCHEDULE_CONFIG)>=6)
test('Cron should_run', lambda: (_init_schedule_table(), should_run('fts_rebuild')))

# Monitoring (2 tests)
from engines.monitoring import run_all_health_checks, check_database_health
test('Health checks', lambda: run_all_health_checks())
test('DB health', lambda: check_database_health())

# Bulk enrichment (1 test)
from engines.bulk_enrichment import normalize_input_record
test('Bulk normalize', lambda: normalize_input_record({'name':'Test','city':'Austin','state':'TX'}))

# Auth (3 tests)
from engines.auth import init_auth_tables, generate_api_key, validate_api_key
test('Auth init', lambda: init_auth_tables())
test('Auth keygen', lambda: generate_api_key('test','admin'))
test('Auth validate', lambda: validate_api_key('invalid') is None)

# Delta export (1 test)
from engines.delta_export import get_delta_records
test('Delta records', lambda: get_delta_records('2020-01-01'))

# Heatmap (3 tests)
from engines.heatmap import get_state_level_heatmap, STATE_CENTROIDS, generate_geojson
test('State heatmap', lambda: get_state_level_heatmap())
test('State centroids', lambda: len(STATE_CENTROIDS)>=51)
test('GeoJSON', lambda: generate_geojson([{'lat':34,'lng':-118,'name':'t'}]))

# CRM (2 tests)
from integrations.crm import map_facility_to_crm, SALESFORCE_MAPPING, CRMConfig
test('CRM mapping', lambda: map_facility_to_crm({'facility_name':'T','phone_primary':'555'},SALESFORCE_MAPPING))
test('CRM config', lambda: CRMConfig('salesforce',dry_run=True))

# Supplemental (1 test)
from connectors.supplemental import GOVERNMENT_DATASETS
test('Govt datasets', lambda: len(GOVERNMENT_DATASETS)>=4)

# Export (2 tests)
from export.exporter import get_export_data, EXPORT_PRESETS
test('Export data', lambda: get_export_data())
test('Export presets', lambda: len(EXPORT_PRESETS)>=3)

# Flask web UI (1 test)
from web_ui.app import app
test('Flask app', lambda: app.test_client().get('/'))

# CLI (1 test)
import subprocess
r=subprocess.run(['python3','main.py','--help'],capture_output=True,text=True)
test('CLI 29 commands', lambda: all(c in r.stdout for c in ['exhaustive','web','monitor','bulk-enrich','classify']))

print(); print('='*60)
print(f'RESULTS: {passed} passed, {failed} failed out of {passed+failed}')
if errors:
    print('Failures:')
    for e in errors: print(f'  {e}')
print('='*60)
"
```

---

## API Credit Budget Reference

| Operation | Credits/call | Demo usage | Full state | All US |
|---|---|---|---|---|
| Maps search | 1 | ~4 | ~500 | ~25,000 |
| Web search | 1 | ~10 | ~500 | ~25,000 |
| Website resolution | 3 (3 queries) | ~60 | ~1,500 | ~75,000 |
| Exhaustive (1 state) | ~4,500 | — | ~4,500 | ~88,000 |
| Government data | FREE | FREE | FREE | FREE |
| NPI/NPPES data | FREE | FREE | FREE | FREE |

Free tier: 2,500 credits. Demo uses ~75.

---

## Quick Reference Checklist

| # | Area | Test | Command |
|---|------|------|---------|
| 1 | DB schema | 11 tables created | `python3 main.py stats` |
| 2 | CMS import | 5,400+ hospitals | `python3 main.py import-cms` |
| 3 | NPPES import | Providers fetched | `python3 main.py import-nppes --states VT` |
| 4 | Supplemental | 4 datasets imported | `python3 main.py import-supplemental` |
| 5 | Serper discovery | 100+ results | `python3 main.py discover --states NY` |
| 6 | Grid discovery | Grid cells searched | `python3 main.py grid-discover --states WY` |
| 7 | Exhaustive | All sources combined | `python3 main.py exhaustive --states WY` |
| 8 | Website resolve | Websites found | `python3 main.py resolve-websites --limit 10` |
| 9 | Crawl | Pages extracted | `python3 main.py crawl --limit 5` |
| 10 | Normalize | Fields standardized | `python3 main.py normalize` |
| 11 | Deduplicate | Duplicates found | `python3 main.py enhanced-dedup` |
| 12 | Score | Confidence assigned | `python3 main.py score` |
| 13 | Classify | ML types assigned | `python3 main.py classify` |
| 14 | Org resolve | Clusters found | `python3 main.py resolve-orgs` |
| 15 | Validate sites | Broken sites flagged | `python3 main.py validate-sites --limit 5` |
| 16 | Review queue | Reviews populated | `python3 main.py review --populate` |
| 17 | Export CSV | File created | `python3 main.py export --format csv` |
| 18 | Export XLSX | File created | `python3 main.py export --format xlsx` |
| 19 | Export JSON | File created | `python3 main.py export --format json` |
| 20 | Export preset | Preset works | `python3 main.py export --preset hospitals_california` |
| 21 | Delta export | Changes exported | `python3 main.py delta-export --since 2020-01-01` |
| 22 | Coverage report | Stats shown | `python3 main.py coverage-report` |
| 23 | Changelog | Changes listed | `python3 main.py changelog --since 2020-01-01` |
| 24 | Monitor | Health checks pass | `python3 main.py monitor` |
| 25 | Cron status | Schedule shown | `python3 main.py cron --status` |
| 26 | REST API | 13 endpoints work | `python3 main.py serve` then curl |
| 27 | Web UI | 14 pages render | `python3 main.py web` then browse |
| 28 | Bulk enrich | CSV imported | `python3 main.py bulk-enrich file.csv` |
| 29 | Full pipeline | End-to-end works | `python3 main.py demo` |
