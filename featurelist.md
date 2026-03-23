# US Clinic & Hospital Discovery Platform — Detailed Feature List

## 1) Product Goal

Build a provider intelligence platform that can discover, normalize, verify, enrich, and continuously update a high-coverage list of **US clinics, hospitals, health systems, urgent care centers, ambulatory facilities, imaging centers, dental groups, behavioral health centers, rehab centers, specialty practices, and physician groups**, along with their **official websites**, location details, ownership/brand relationships, and operational metadata.

The product should not rely on a single source. The strongest production architecture is a **hybrid discovery + verification + crawl** model:

- **Discovery layer**: Google Maps / Places, Serper Maps/Places-style results, search APIs, location search grids
- **Healthcare backbone layer**: CMS provider datasets, NPPES/NPI registry, state/public registries when useful
- **Website resolution layer**: domain search, SERP matching, place details, homepage validation, entity linking
- **Crawl layer**: website scraping and deep crawling for enrichment
- **Quality layer**: deduplication, entity resolution, scoring, manual review, recrawl

This product should be positioned as a **high-coverage provider database and website intelligence system**, not as a promise to get literally 100% of every facility, because some small facilities have no usable website, stale listings, or fragmented public data.

---

## 2) Core Outcomes

The product should help a user:

1. Find **all discoverable clinics/hospitals/facilities** in the US by geography and category.
2. Resolve the **official website** for each facility.
3. Extract key fields from websites and public listings.
4. Deduplicate chains, brands, campuses, and location pages.
5. Export clean lists for sales, partnerships, research, outreach, or analytics.
6. Continuously refresh data as facilities open, close, rebrand, move, or change websites.

---

## 3) Ideal Users

### Primary users
- Healthcare sales teams
- Market research teams
- Partnership teams
- Provider network teams
- Healthcare SaaS GTM teams
- Revenue cycle vendors
- Recruiting / provider relations teams

### Secondary users
- PE / investment research teams
- Healthcare analysts
- Listing / directory companies
- Lead generation teams
- Data operations teams

---

## 4) Product Positioning

### What this product is
- A provider discovery and website enrichment engine
- A US healthcare facility search index
- A healthcare lead intelligence platform
- A multi-source entity resolution system for provider locations and organizations

### What this product is not
- Not just a generic web scraper
- Not just a Google Maps scraper
- Not just a CSV of hospitals
- Not just a crawler without quality control

---

## 5) High-Level Product Modules

1. **Source Connectors**
2. **Geo Discovery Engine**
3. **Provider Type Taxonomy Engine**
4. **Entity Resolution & Deduplication Engine**
5. **Website Resolution Engine**
6. **Crawler / Scraper Engine**
7. **Data Normalization Engine**
8. **Enrichment Engine**
9. **Quality Scoring Engine**
10. **Recrawl / Refresh Scheduler**
11. **Search, Filter, and Export UI**
12. **CRM / Workflow Integration Layer**
13. **Admin, Ops, Audit, and Monitoring Console**
14. **Compliance / Guardrail Layer**

---

## 6) Detailed Feature List

# A. Source Connectors

## A1. Google Maps / Places Connector
Purpose: discover healthcare facilities from map-based queries.

Features:
- Query by keyword, category, and geography
- Search by city, ZIP, county, metro, state, radius, bounding box, and grid cell
- Pull place-level fields:
  - place name
  - address
  - phone
  - categories
  - coordinates
  - ratings/reviews count
  - place ID / listing ID
  - website if available
  - hours if available
- Support grid-based geo search to increase coverage and avoid missing results in dense regions
- Support paginated discovery across multiple search terms
- Support category expansion for healthcare subtypes:
  - hospital
  - medical clinic
  - urgent care
  - family practice
  - internal medicine
  - cardiology clinic
  - oncology center
  - radiology center
  - surgery center
  - dialysis center
  - rehab facility
  - dental clinic
  - behavioral health clinic
  - nursing home / skilled nursing / long term care if included in scope
- Query templating by state and city
- Auto-throttling and retry logic
- Error logging for failed regions

## A2. Serper / SERP Connector
Purpose: discover map/place/search results using search APIs when needed.

Features:
- Text search by query + geo modifier
- Search patterns like:
  - `hospitals in Houston TX`
  - `cardiology clinic near Boston`
  - `urgent care in Phoenix Arizona`
  - `site:*.com pediatric clinic Dallas`
- Pull search result URLs, titles, snippets, knowledge/places data when available
- Use web search as fallback when map listing does not include a website
- Use branded queries to resolve official domain
- Support multiple query variants per entity

## A3. CMS Dataset Connector
Purpose: use official public healthcare datasets as authoritative backbone for many facilities. CMS publishes provider and hospital-related public datasets and APIs, which are valuable for official naming and address matching. citeturn687417search2turn687417search6turn687417search10turn687417search14

Features:
- Import hospital and provider datasets from CMS public data sources
- Pull facility identifiers and official names where available
- Use CMS data as a ground truth anchor for hospitals and regulated facility types
- Match CMS records against map/search discovered locations
- Flag records that exist in official datasets but are missing a website
- Enable delta refreshes from updated CMS files/APIs

## A4. NPPES / NPI Connector
Purpose: enrich provider organizations and practice locations using NPPES/NPI data. CMS provides both NPPES downloads and NPI Registry/API access. citeturn687417search3turn687417search7turn687417search15turn687417search27

Features:
- Import organization NPIs and practice locations
- Match entity names, alternate names, addresses, phone numbers
- Capture endpoint references when useful
- Track organization name vs DBA / alternate names
- Use NPI/NPPES as a verification source, not the sole website source
- Support monthly full refresh and incremental diff generation
- Identify providers/facilities with multiple practice locations

## A5. Public Registry / Supplemental Sources Connector
Purpose: expand coverage beyond a single source.

Features:
- State licensing boards where allowed and useful
- Health system directory pages
- Public business listings
- Common Crawl or web index sources for domain coverage
- Specialty association directories where terms permit
- Government/public datasets for ASC, FQHC, dialysis, hospice, rehab, etc.

---

# B. Geo Discovery Engine

## B1. Nationwide Crawl Planner
Features:
- Generate crawl plan for all 50 states + DC + territories if needed
- Build search partitions by:
  - state
  - county
  - city
  - ZIP cluster
  - lat/lng grid cell
- Urban density-aware partition sizing
- Rural broad-radius partitioning
- Prevent duplicate fetches in overlapping geo cells
- State-by-state progress dashboard
- Resume failed regions

## B2. Query Strategy Engine
Features:
- Category-specific query library
- Synonym expansion:
  - hospital / medical center / healthcare center
  - clinic / practice / group / center
  - urgent care / walk-in clinic
  - physician group / medical group
- Specialty expansions for 40+ provider types
- Query quality scoring
- A/B testing of query templates
- Auto-generation of long-tail local queries

## B3. Coverage Heatmap
Features:
- Map of discovered entities by region
- Coverage gaps by county/state/category
- Compare source coverage: Maps vs CMS vs NPPES vs web discovery
- Alert on under-covered geographies
- Missing website heatmaps

---

# C. Provider Taxonomy Engine

## C1. Facility Type Classification
Features:
- Normalize raw categories into a standard taxonomy
- Support hierarchical taxonomy:
  - Hospital
    - General acute care
    - Specialty hospital
    - Children’s hospital
    - Rehabilitation hospital
    - Psychiatric hospital
    - Critical access hospital
  - Clinic
    - Primary care
    - Multispecialty
    - Single specialty
    - Urgent care
    - Community health / FQHC
  - Ambulatory facility
    - ASC
    - Imaging center
    - Infusion center
    - Dialysis center
- Multi-label classification supported
- Confidence score per classification

## C2. Specialty Detection
Features:
- Detect specialties from:
  - listing category
  - website text
  - metadata
  - service pages
- Specialty normalization dictionary
- Service-line tagging

---

# D. Entity Resolution & Deduplication Engine

## D1. Duplicate Detection
Features:
- Deduplicate same facility found from multiple sources
- Match on:
  - normalized name
  - address
  - phone
  - website domain
  - coordinates
  - NPI
  - CMS identifiers
  - place IDs
- Chain-aware deduplication
- Parent brand vs local facility separation
- Prevent merging distinct departments at same campus unless configured

## D2. Parent-Child Organization Mapping
Features:
- Map health system → hospital → department → clinic location
- Identify enterprise website vs local location page
- Identify chains and MSOs
- Track brand ownership changes over time

## D3. Alias & Name Normalization
Features:
- Strip suffix noise: LLC, PC, PLLC, Inc., Health, Medical Group variations
- Handle abbreviations:
  - St. / Saint
  - Med Ctr / Medical Center
  - Hosp / Hospital
- Store official name + normalized name + aliases + historical names

---

# E. Website Resolution Engine

## E1. Official Website Finder
Purpose: determine the most likely official website for each facility.

Features:
- Use website directly from Maps/Places when present
- If missing, run branded search queries:
  - facility name + city + state
  - phone + name
  - address fragment + name
- Extract top candidate domains
- Score candidates using:
  - name-domain similarity
  - address match
  - phone match
  - facility name on homepage
  - about/contact page evidence
  - structured data match
  - social/contact consistency
- Support multiple candidates and final winner selection
- Track confidence score and reason codes

## E2. Website Canonicalization
Features:
- Normalize domains:
  - http/https
  - www/non-www
  - trailing slash
  - subdomain to root domain
- Detect canonical homepage URL
- Detect if location belongs to enterprise domain location page
- Track root domain and facility URL separately

## E3. Broken/Redirected Site Handling
Features:
- Detect redirects, parked domains, expired domains, “coming soon” pages
- Flag social-only presence
- Flag directory-only presence with no official domain
- Retry with alternate candidates

---

# F. Crawler / Scraper Engine

## F1. Site Crawl Engine
Features:
- Homepage fetch
- Deep crawl with configurable depth
- Respect crawl scope rules
- Crawl likely high-value pages:
  - About
  - Contact
  - Locations
  - Providers
  - Services
  - Insurance
  - Careers
  - Book Appointment
  - Patient Portal
- JavaScript rendering for modern frontends
- HTML snapshot storage
- Rendered DOM storage if needed
- Crawl budget per domain
- Queue management

## F2. Robots / Compliance Aware Fetching
Features:
- robots.txt awareness
- user-agent control
- rate limiting per domain
- crawl politeness settings
- legal/compliance rule engine by source type
- opt-out / suppression list
- domain exclusion list

## F3. Document & Structured Data Parsing
Features:
- Parse JSON-LD
- Parse schema.org entities
- Parse Open Graph metadata
- Parse contact cards / location blocks
- Parse PDFs if permitted and necessary
- Parse sitemaps and internal link structures

---

# G. Website Data Extraction Engine

## G1. Core Business Information Extraction
Extract:
- facility name
- parent organization name
- official website
- contact phone(s)
- email(s) if publicly listed
- address(es)
- hours
- contact forms / booking links
- patient portal links
- careers page link
- appointment request link

## G2. Healthcare-Specific Extraction
Extract:
- specialties
- service lines
- accepted insurance/payers if listed
- EMR/patient portal hints
- providers/doctors count if inferable
- telehealth availability
- urgent care / same day / walk-in indicators
- language support indicators
- hospital departments / clinic subpages
- referral/contact workflows if public

## G3. Technology Stack Detection
Extract:
- CMS/platform (WordPress, Drupal, custom, etc.)
- forms/chat tools
- analytics tags
- scheduling vendors
- patient portal vendors if visible
- call tracking numbers
- CRM/chat widgets

## G4. Lead / GTM Signals Extraction
Extract:
- location count
- multi-state presence
- new locations / expansions
- careers hiring velocity signals
- service expansion signals
- digital maturity score
- outdated website score
- mobile friendliness indicators

---

# H. Data Normalization Engine

## H1. Address Normalization
Features:
- USPS-style standardization where possible
- Parse suite / building / floor
- Normalize directional terms and road suffixes
- Geocode normalization
- rooftop vs approximate confidence

## H2. Phone Normalization
Features:
- Normalize to E.164 and national display formats
- Remove tracking/format noise
- Match website phone to listing phone

## H3. Domain & URL Normalization
Features:
- Root domain extraction
- path-level canonicalization
- duplicate URL collapse

## H4. Text Normalization
Features:
- normalize title casing
- strip punctuation noise
- standardize specialty labels
- standardize organization suffixes

---

# I. Enrichment Engine

## I1. Provider / Organization Enrichment
Features:
- NPI/NPPES linkage
- CMS linkage
- health system affiliation
- bed count or facility scale if available from public sources
- ownership type where inferable
- facility type confidence

## I2. Contact & Outreach Enrichment
Features:
- contact page parsing
- generic emails (info@, contact@, support@)
- recruiting emails
- media/partnership contacts if public
- LinkedIn / social profile discovery for org pages
- “request demo/contact us” form detection

## I3. Market Intelligence Enrichment
Features:
- count of locations under same brand
- geography footprint
- specialty footprint
- website freshness score
- domain age lookup integration if desired
- review count / rating snapshot from source listings

---

# J. Quality Scoring Engine

## J1. Record Confidence Score
Each entity should receive confidence scores for:
- entity existence
- official website correctness
- address correctness
- category correctness
- dedupe correctness
- parent-child mapping correctness

## J2. Website Confidence Scoring
Factors:
- website found directly in listing
- name match on site
- phone match on site
- address match on site
- structured data presence
- branded search rank
- redirect quality

## J3. Freshness Score
Features:
- last crawl date
- last successful verification date
- source update recency
- website modification hints
- stale listing detection

## J4. QA Flags
Flags such as:
- missing website
- suspicious domain
- parked domain
- duplicate suspected
- address mismatch
- chain mismatch
- phone mismatch
- closed/permanently closed suspected
- source conflict

---

# K. Search, Filter, and Analyst UI

## K1. Global Search
Users can search by:
- facility name
- domain
- phone
- NPI
- city/state/ZIP
- specialty
- parent organization

## K2. Advanced Filters
Filters:
- state
- county
- city
- ZIP
- facility type
- specialty
- website present yes/no
- multi-location yes/no
- chain/system yes/no
- confidence threshold
- source type
- last verified date
- ratings/review count bands
- number of locations

## K3. Record View
Each record should show:
- normalized entity profile
- raw source data
- source lineage
- matched identifiers
- website data
- extracted metadata
- confidence and QA flags
- crawl history
- related entities

## K4. Map View
Features:
- plot all entities on map
- cluster by zoom level
- heatmap by category
- filter visually by state/county
- missing-website map overlay

---

# L. Export & Delivery Features

## L1. Export Formats
- CSV
- XLSX
- JSON
- API access
- webhook delivery
- cloud storage delivery

## L2. Export Presets
Examples:
- Hospitals in California
- Urgent care centers with websites in Texas
- Cardiology clinics in Florida missing generic email
- Multi-location imaging centers in the Northeast

## L3. Custom Field Selection
Features:
- choose export schema
- include raw source fields
- include only verified fields
- include confidence scores

## L4. Scheduled Exports
Features:
- daily/weekly/monthly exports
- diff exports only
- new records only
- changed website only

---

# M. CRM / Workflow Features

## M1. CRM Integrations
- Salesforce
- HubSpot
- Pipedrive
- custom webhook
- CSV-to-CRM mapping templates

## M2. Lead Routing
Features:
- assign territories by state/ZIP
- owner assignment rules
- duplicate prevention against CRM
- suppress already-contacted entities

## M3. Outreach Readiness Signals
Features:
- website quality score
- generic email present
- contact form present
- multi-location signal
- likely enterprise buyer signal

---

# N. Admin & Ops Console

## N1. Crawl Operations Dashboard
Features:
- active jobs
- queued jobs
- failed jobs
- throughput metrics
- source error rates
- domain-level throttling dashboard
- retry queue

## N2. Source Health Dashboard
Features:
- API quota monitoring
- response anomaly detection
- coverage drop alerts
- parse failure trends

## N3. Manual Review Console
Features:
- review website candidates
- approve/reject duplicates
- correct category
- merge/split entities
- mark official domain

## N4. Audit Trail
Features:
- who changed what
- when data changed
- source lineage
- before/after diff

---

# O. Refresh, Recrawl & Change Detection

## O1. Refresh Policies
Different refresh rules for:
- hospitals: slower recrawl if stable
- urgent care chains: more frequent
- newly discovered domains: high-frequency first pass
- unresolved website records: aggressive retries

## O2. Change Detection
Track:
- website changed
- phone changed
- address changed
- status closed/open changed
- parent org changed
- specialty changed

## O3. Delta Processing
Features:
- only update changed fields
- preserve history
- generate change feeds

---

# P. API Features

## P1. Entity Search API
Endpoints for:
- search by geo
- search by type
- search by specialty
- lookup by domain
- lookup by NPI

## P2. Bulk Import / Bulk Enrichment API
Features:
- upload names + addresses
- resolve website + enrich
- return normalized entity profiles

## P3. Change Feed API
Features:
- pull records updated since timestamp
- filter by state/type/source

---

# Q. Analytics & Reporting

## Q1. Coverage Reports
- discovered entities by state
- website match rate
- unresolved entity count
- source contribution share
- category coverage

## Q2. Quality Reports
- duplicate rate
- website false-positive rate
- invalid domain rate
- stale record rate
- manual review rate

## Q3. Business Reports
- total hospitals indexed
- total clinics indexed
- new facilities added last 30 days
- website coverage by segment
- chain/system counts

---

# R. Security, Governance & Compliance Features

## R1. Access Control
- RBAC
- team/workspace permissions
- field-level permissions if needed

## R2. Data Governance
- source lineage retention
- field provenance
- suppression lists
- export audit logs

## R3. Crawl Guardrails
- robots awareness
- source TOS compliance review workflow
- domain opt-out process
- configurable user agents and rate limits
- no scraping of private patient data
- no collection of protected health information

## R4. Legal / Risk Features
- compliance notes per source connector
- allowed-source policy engine
- blocked-source registry
- regional/source-specific restrictions

---

## 7) Suggested Data Model

### Entity: Organization
Fields:
- org_id
- official_name
- normalized_name
- aliases[]
- parent_org_id
- org_type
- website_root_domain
- npi_ids[]
- cms_ids[]
- state_footprint[]
- location_count
- confidence_score

### Entity: Facility Location
Fields:
- location_id
- org_id
- facility_name
- facility_type
- specialties[]
- address_1
- address_2
- city
- state
- zip
- county
- lat
- lng
- phone_primary
- website_url
- booking_url
- contact_url
- patient_portal_url
- hours_json
- place_id
- source_ids[]
- npi_ids[]
- cms_ids[]
- status
- website_confidence
- entity_confidence
- last_verified_at

### Entity: Source Record
Fields:
- source_record_id
- source_type
- raw_name
- raw_address
- raw_phone
- raw_website
- raw_payload_json
- fetched_at

### Entity: Crawl Result
Fields:
- crawl_id
- domain
- url
- status_code
- rendered
- crawl_depth
- extracted_json
- html_snapshot_path
- crawled_at

### Entity: Match / Resolution
Fields:
- match_id
- location_id
- candidate_domain
- score
- reasons_json
- approved_flag

---

## 8) User Stories

### Discovery user stories
- As a user, I want to find all hospitals in Ohio with official websites.
- As a user, I want to pull all cardiology clinics in New Jersey and export their websites and phone numbers.
- As a user, I want to identify health systems with more than 20 locations across multiple states.

### Data ops user stories
- As an analyst, I want to review records with conflicting websites.
- As an ops user, I want to rerun crawl jobs for Texas urgent care centers only.
- As an admin, I want to see which source connector is failing.

### GTM user stories
- As a sales team, I want a list of multi-location outpatient groups with modern websites and contact forms.
- As a partner team, I want to find health systems with centralized enterprise sites.

---

## 9) Scoring & Ranking Ideas

### Entity priority score
Can combine:
- facility type importance
- multi-location scale
- source confidence
- website availability
- review volume
- digital maturity
- geography priority

### Website quality score
Can combine:
- site accessible
- mobile friendly inferred
- SSL active
- recent content signals
- multiple useful pages found
- contact + location + services pages present

### Outreach value score
Can combine:
- organization size
- likely central decision maker
- contactability
- tech maturity
- specialty relevance

---

## 10) Recommended Crawl Strategy

### Phase 1: Backbone import
- Import CMS provider/hospital datasets
- Import NPPES/NPI organization and practice location data
- Build normalization dictionaries

### Phase 2: Geo discovery
- Run Maps/Places/Serper discovery by state and category
- Gather place IDs, names, addresses, phones, websites when available

### Phase 3: Website resolution
- Resolve missing websites using search/SERP and scoring
- Canonicalize domains

### Phase 4: Deep crawl and extraction
- Crawl resolved domains
- Extract contact, specialty, service, booking, portal, and org signals

### Phase 5: Deduplication and scoring
- Merge duplicates
- assign confidence
- send low-confidence records to manual review

### Phase 6: Continuous refresh
- State/category recrawl scheduler
- delta updates
- change detection

---

## 11) MVP Feature Set

If building fast, the MVP should include:

1. Google Maps / Places + Serper discovery
2. CMS + NPPES import
3. State/city/category search jobs
4. Website resolution engine
5. Basic crawler for homepage + contact/about/locations pages
6. Deduplication by name/address/phone/domain
7. Search/filter/export UI
8. CSV/XLSX export
9. Confidence scoring
10. Manual review queue for unresolved domains

### MVP output fields
- facility name
- parent org if known
- facility type
- specialty tags
- address
- city/state/ZIP
- phone
- website
- source(s)
- NPI/CMS identifiers where matched
- last verified date
- confidence score

---

## 12) Advanced / V2 Feature Set

1. Nationwide heatmap coverage analytics
2. Multi-source change detection
3. AI-assisted website matching
4. AI-assisted page classification and specialty extraction
5. Enterprise parent-child hierarchy mapping
6. CRM sync and enrichment workflows
7. Contact-finding enhancements from public website signals
8. Tech stack and patient portal detection
9. Review/reputation intelligence
10. Predictive “likely buyer” scoring

---

## 13) Important Engineering Considerations

### Scalability
- millions of source records
- hundreds of thousands to millions of crawl jobs
- dedupe at national scale
- queue-based distributed workers

### Accuracy
- same-name facilities in different cities
- chain subdomains vs local pages
- hospital campus vs department page confusion
- stale and redirected domains

### Cost control
- source API query budgets
- crawl depth budgets
- render only when necessary
- prioritize high-value pages

### Reliability
- retries
- idempotent jobs
- resumable state-by-state processing
- source outage fallbacks

---

## 14) Key KPIs

### Coverage KPIs
- total unique facilities indexed
- total unique hospitals indexed
- total unique clinics indexed
- percentage with resolved website
- percentage with matched public identifier

### Quality KPIs
- official website precision
- duplicate rate
- stale record rate
- false merge rate
- manual correction rate

### Operations KPIs
- crawl success rate
- average cost per verified facility
- average time to verify new facility
- refresh latency by segment

---

## 15) Suggested Tech/Platform Building Blocks

### Source ingestion
- connector framework for APIs and datasets
- queue-based ETL jobs

### Crawl infrastructure
- headless browser support for JS-heavy sites
- lightweight HTTP fetcher for non-JS sites
- sitemap-first strategy where possible

### Data layer
- relational DB for normalized entities
- search index for fast filtering
- object storage for raw payloads and snapshots

### ML/AI support
- domain match scoring
- specialty classification
- duplicate resolution assistance
- low-confidence review assistance

---

## 16) Suggested Guardrails

- Do not rely on a single source for nationwide coverage.
- Treat map listings as discovery, not final truth.
- Treat official healthcare datasets as identity anchors, not guaranteed website sources.
- Keep raw source lineage for every normalized field.
- Never overwrite verified data blindly from a lower-confidence source.
- Separate parent organization website from local facility URL.
- Respect source permissions, robots, rate limits, and public-data boundaries.

---

## 17) Final Product Summary

The ideal product is a **US healthcare facility discovery and website intelligence platform** that combines:

- **Maps/Places-based discovery** for finding facilities at scale
- **CMS/NPPES and public datasets** for identity verification and coverage expansion
- **SERP/domain resolution** for finding official websites
- **website crawling and extraction** for enrichment
- **deduplication and hierarchy mapping** for clean records
- **QA and refresh infrastructure** for production reliability

The best moat is not “we scrape Google Maps.”
The moat is:

1. better nationwide coverage,
2. more accurate official website matching,
3. cleaner deduplication,
4. stronger healthcare-specific normalization,
5. better refresh and quality workflows.

---

## 18) Practical Build Recommendation

If you are actually implementing this, build in this order:

### Step 1
Start with:
- Maps/Places or Serper discovery
- CMS hospital/provider backbone
- NPPES backbone

### Step 2
Add:
- website resolution scoring
- basic crawl/extraction
- deduplication

### Step 3
Add:
- analyst review console
- continuous refresh
- CRM/export integrations

### Step 4
Add:
- AI-assisted classification and entity matching
- advanced hierarchy mapping
- GTM intelligence scoring

That order gives the fastest path to a commercially useful database.
