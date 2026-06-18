# US Healthcare Facility Discovery Platform: Technical Architecture and System Documentation

## 1. Executive Summary

The US Healthcare Facility Discovery Platform is an enterprise-grade provider intelligence system designed to autonomously discover, verify, normalize, and enrich data for every healthcare facility in the United States. By integrating federal databases with real-time web discovery engines and advanced scoring algorithms, the platform solves the critical challenge of maintaining an accurate, up-to-date registry of hospitals, clinics, and specialty practices.

The system transitions from raw data acquisition to high-fidelity intelligence through a modular 8-step pipeline. It leverages a hybrid model that combines the authoritative backbone of government records (CMS, NPPES) with the high-coverage, real-time nature of Google Maps and web search APIs. The result is a comprehensive dataset that includes not just location details, but resolved official websites, organization hierarchies, and service-line metadata.

---

## 2. Project Purpose and Business Value

### 2.1 The Data Fragmentation Problem
Healthcare data in the US is notoriously fragmented. Federal databases like the CMS Provider of Services (POS) file are authoritative but often lack critical digital identifiers such as official websites. Conversely, search engine results are plentiful but prone to noise, directory listings (Yelp, Healthgrades), and outdated information.

### 2.2 Core Objectives
- **Comprehensive Coverage**: Identify everything from 1,000-bed academic medical centers to single-provider dental clinics.
- **Website Intelligence**: Resolve the unique, official domain for each facility, bypassing directory noise.
- **Entity Resolution**: Group individual locations into parent health systems (e.g., linking a local clinic to the Mayo Clinic).
- **Automation**: Provide a "one-click" pipeline that manages the entire lifecycle from discovery to export.

---

## 3. Core Technology Stack

The platform is built on a modern, lightweight, and highly performant Python stack, optimized for scalability without the overhead of complex infrastructure.

### 3.1 Backend and Core Logic
- **Python 3.10+**: The primary programming language used for all processing engines and connectors.
- **Flask**: Serves the primary web-based dashboard and pipeline controller.
- **FastAPI & Uvicorn**: Powers the high-performance REST API layer for external integrations and programmatic access.
- **Playwright**: Utilized for headless browser automation, enabling the crawling of modern, JavaScript-heavy healthcare websites.

### 3.2 Data Management
- **SQLite (WAL Mode)**: The primary relational database. By utilizing Write-Ahead Logging (WAL) and a robust schema, the system handles concurrent reads and writes efficiently without requiring a dedicated database server.
- **FTS5 (Full-Text Search)**: A specialized SQLite extension used for high-speed searching across facility names, specialties, and locations.
- **Pandas & OpenPyXL**: Used for high-volume data manipulation and generating formatted Excel/XLSX exports.

### 3.3 External API Integrations
- **Serper.dev (Google Search API)**: The core engine for map-based discovery and branded website resolution.
- **CMS Data API**: Provides real-time access to Medicare-certified provider datasets.
- **NPI Registry API (NPPES)**: Used to verify professional credentials and organization identifiers.

### 3.4 Frontend and Visualization
- **Leaflet.js**: An open-source JavaScript library for interactive maps, used to visualize facility clusters.
- **Chart.js**: Used for rendering coverage metrics, quality trends, and pipeline progress on the dashboard.
- **Bootstrap 5**: Provides a clean, professional, and responsive user interface.

---

## 4. System Architecture and Modular Design

The repository follows a strictly modular architecture, separating data acquisition (Connectors) from business logic (Engines).

### 4.1 Connectors (`/connectors`)
Connectors are stateless modules responsible for interfacing with external data sources.
- **`serper_connector.py`**: Handles Google Maps searches, local discovery, and branded SERP (Search Engine Results Page) queries.
- **`cms_connector.py`**: Automates the retrieval and parsing of CMS hospital and provider files.
- **`nppes_connector.py`**: Interfaces with the National Plan and Provider Enumeration System for NPI verification.
- **`supplemental.py`**: Manages secondary government sources for dialysis, hospice, and home health agencies.

### 4.2 Processing Engines (`/engines`)
Engines contain the core intelligence of the platform.
- **`geo_discovery.py`**: The orchestrator that manages the nationwide search strategy.
- **`website_resolution.py`**: A sophisticated scoring engine that distinguishes official domains from directories.
- **`normalization.py`**: Cleans and standardizes names, addresses, and phone numbers using complex regex patterns.
- **`deduplication.py`**: Identifies duplicate records across different sources and merges them based on confidence levels.
- **`scoring.py`**: Assigns a 0.0 to 1.0 confidence score to every entity based on data density and source reliability.
- **`org_resolution.py`**: Clusters facilities into health systems and corporate entities.

---

## 5. The 8-Step Discovery Pipeline: A Deep Dive

The platform's power lies in its automated pipeline. Each step is designed to build upon the previous one.

### Step 1: CMS Hospital Import
The system begins by importing the most authoritative list of Medicare-certified hospitals. This provides a "backbone" of approximately 5,500 facilities with official names and CMS IDs. However, these records almost never contain website URLs.

### Step 2: Supplemental Government Datasets
The pipeline expands its reach by importing specialized datasets for dialysis centers, hospices, and nursing homes. This ensures that the platform covers regulated facilities that might not have a strong presence on Google Maps but are critical for healthcare research.

### Step 3: NPPES/NPI Registry Integration
By querying the NPI registry, the system captures thousands of smaller clinics and private practices. This step is vital for ensuring "long-tail" coverage beyond major medical centers.

### Step 4: Google Maps Geo-Discovery
Using the Serper API, the system executes targeted searches (e.g., "urgent care in Cheyenne, WY"). Unlike the government databases, Google results often include websites, coordinates, and ratings. This step "seeds" the database with digital identifiers.

### Step 5: Data Normalization
Raw data from different sources is often messy (e.g., "ST JOSEPHS" vs "Saint Joseph's"). The normalization engine standardizes every field:
- **Names**: Title-cased, noise suffixes (LLC, PC) removed.
- **Phones**: Converted to E.164 format (+1XXXXXXXXXX).
- **Addresses**: USPS-style abbreviations (St, Blvd, Ste).

### Step 6: Website Resolution Engine
For the facilities found in Steps 1-3 that lack websites, the system runs three distinct branded searches on Google. It then evaluates the top 10-20 results using a weighted scoring algorithm (detailed in Section 8) to select the official domain.

### Step 7: Quality and Confidence Scoring
Every record is evaluated across multiple dimensions:
- Does it have an NPI? (+0.2)
- Is it in the CMS database? (+0.2)
- Is the website confidence > 0.8? (+0.3)
- Is the phone number verified? (+0.1)
The final "Entity Confidence" score helps users filter for high-quality leads.

### Step 8: Multi-Format Export
The pipeline concludes by generating clean, structured files in CSV, XLSX, and JSON formats. These are saved in the `/exports` directory for immediate consumption.

---

## 6. Website Resolution and Scoring Methodology

The "Website Resolution Engine" is the platform's proprietary core. It must solve the "Directory Problem"—the fact that for any given clinic, sites like Yelp or Facebook often rank higher than the clinic's own website.

### 6.1 The Scoring Algorithm
The system evaluates each candidate URL based on several signals:
1. **Domain Match (+0.30)**: Does the domain contain the keywords from the facility name? (e.g., `crenshawhospital.com` for "Crenshaw Hospital").
2. **Title Match (+0.20)**: Does the `<title>` tag of the page contain the facility name?
3. **Geographic Signal (+0.10)**: Does the search snippet mention the city or state?
4. **Trust TLD (+0.10)**: Is the site a `.com`, `.org`, or `.health` domain?
5. **Non-Directory Bonus (+0.20)**: Is the site NOT on the global blacklist?
6. **Blacklist Penalty (-0.50)**: If the domain is a known aggregator (Yelp, Facebook, LinkedIn), it is heavily penalized.

### 6.2 The Blacklist Strategy
The platform maintains an extensive list of over 50 "Digital Noise" domains. Even if a Yelp page is the #1 result on Google, the system will bypass it in favor of a lower-ranked but legitimate official domain.

---

## 7. Data Model and Schema Design

The SQLite database is structured to support both rapid ingestion and complex analytical queries.

### 7.1 Key Tables
- **`facilities`**: The central repository for all location data. Includes fields for normalized contact info, coordinates, and scores.
- **`organizations`**: Stores parent-child relationships, allowing the system to track health systems like "HCA Healthcare" or "Ascension."
- **`source_records`**: A lineage table that stores the raw payload for every record. This allows for "auditable data," where a user can see exactly where a phone number or address originated.
- **`crawl_results`**: Stores the metadata and extracted text from the Playwright-based website crawler.
- **`discovery_jobs`**: A tracking table for the state of the pipeline, allowing for resumable searches and error logging.

### 7.2 Full-Text Search (FTS)
The system uses an FTS5 virtual table to enable near-instant searching across millions of records. This allows the Web UI to provide a responsive "search-as-you-type" experience for facility names and specialties.

---

## 8. Web Interface and User Experience

The platform is designed to be accessible to non-technical users while providing deep insights for data analysts.

### 8.1 Dashboard and Pipeline Control
The main dashboard provides real-time metrics on coverage:
- **Total Facilities vs. Facilities with Website**.
- **Coverage Heatmap**: A visual representation of which states have the most complete data.
- **Pipeline Controls**: Buttons to start the full pipeline, run website resolution only, or clear the database.

### 8.2 Facility Explorer
A searchable grid that allows users to filter by state, facility type, and confidence score. Clicking a facility opens a "Deep Dive" view showing:
- The resolved official website.
- Map location (via Leaflet).
- The raw source data (CMS vs. Google vs. NPPES).
- Quality flags (e.g., "Duplicate Suspected" or "Broken URL").

### 8.3 Geographic Visualization
The `/map` view plots facilities across the US. Color-coding (Green for resolved websites, Red for missing) allows analysts to quickly identify "data deserts" where more discovery is needed.

---

## 9. Performance and Scalability

Despite its lightweight stack, the platform is built for high throughput.

### 9.1 Rate Limiting and Compliance
- **Throttling**: The system includes configurable delays between API calls to prevent IP blocking and respect Serper API limits.
- **Robots.txt Awareness**: The crawler engine checks for `robots.txt` before scraping, ensuring compliance with website owners' policies.

### 9.2 Concurrency
The use of SQLite's WAL mode allows the web server (Flask) to remain responsive even while background processing engines (engines/) are performing thousands of database writes.

---

## 10. Operational Guide

### 10.1 Installation and Setup
The platform requires Python 3.10+ and a Serper API key.
1. Install dependencies: `pip install -r requirements.txt`.
2. Configure API Key: Set `SERPER_API_KEY` in `config.py`.
3. Initialize: `python run.py`.

### 10.2 Running the Pipeline
Users can trigger the pipeline via the Web UI or the CLI (`main.py`). The CLI supports granular control:
- `python main.py discover --states WY --categories hospital`
- `python main.py resolve-websites --limit 500`
- `python main.py export --state WY --format xlsx`

---

## 11. Future Roadmap and Extensibility

The platform's modular nature allows for significant future expansion:
- **AI-Assisted Classification**: Implementing Large Language Models (LLMs) to categorize facilities based on website content.
- **CRM Sync**: Native integrations with Salesforce and HubSpot to push verified healthcare leads directly to sales teams.
- **Deeper Extraction**: Using Playwright to extract "Service Lines" (e.g., "Does this hospital offer robotic surgery?") from deep sub-pages.
- **Change Detection**: A cron-based monitoring system that alerts users when a facility closes, rebrands, or changes its website.

---

## 12. Conclusion

The US Healthcare Facility Discovery Platform represents a shift from static lists to dynamic, intelligent provider registries. By combining the authority of government data with the scale of the open web, it provides a high-fidelity "Map of Healthcare" that is essential for sales, research, and network development. Its modular Python architecture ensures it can grow alongside the evolving needs of healthcare data operations.
