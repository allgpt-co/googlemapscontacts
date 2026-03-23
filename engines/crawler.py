"""
Basic Website Crawler for extracting information from healthcare facility
websites.

Fetches pages, extracts contact info, metadata, healthcare-specific data,
and tech stack signals.
"""

import requests
from bs4 import BeautifulSoup
import json
import re
import time
import traceback
from urllib.parse import urljoin, urlparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, insert_crawl_result, update_facility
from utils.helpers import normalize_phone, normalize_domain


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Regex patterns for US phone numbers
PHONE_PATTERNS = [
    # (XXX) XXX-XXXX
    re.compile(r'\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}'),
    # +1-XXX-XXX-XXXX
    re.compile(r'\+?1?[\s.\-]?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}'),
    # XXX.XXX.XXXX
    re.compile(r'\d{3}\.\d{3}\.\d{4}'),
]

# Email pattern
EMAIL_PATTERN = re.compile(
    r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'
)

# Common address patterns (simplified)
ADDRESS_PATTERN = re.compile(
    r'\d{1,5}\s+[\w\s.]+(?:Street|St|Avenue|Ave|Boulevard|Blvd|Drive|Dr|'
    r'Road|Rd|Lane|Ln|Court|Ct|Way|Place|Pl|Circle|Cir|Parkway|Pkwy|'
    r'Highway|Hwy|Suite|Ste)[.,]?\s*'
    r'(?:#?\s*\w+[.,]?\s*)?'
    r'[\w\s]+,?\s*[A-Z]{2}\s*\d{5}',
    re.IGNORECASE
)

# Social media domains
SOCIAL_DOMAINS = {
    "facebook.com": "facebook",
    "twitter.com": "twitter",
    "x.com": "twitter",
    "instagram.com": "instagram",
    "linkedin.com": "linkedin",
    "youtube.com": "youtube",
    "tiktok.com": "tiktok",
    "pinterest.com": "pinterest",
}

# Healthcare specialties for detection
SPECIALTY_KEYWORDS = [
    "cardiology", "cardiac", "heart",
    "oncology", "cancer",
    "orthopedic", "orthopaedic", "joint replacement",
    "neurology", "neurosurgery", "brain",
    "pediatric", "children",
    "obstetrics", "gynecology", "ob/gyn", "obgyn", "maternity", "women's health",
    "dermatology", "skin",
    "ophthalmology", "eye", "vision",
    "urology",
    "gastroenterology", "digestive",
    "pulmonology", "lung", "respiratory",
    "endocrinology", "diabetes",
    "rheumatology",
    "nephrology", "kidney", "dialysis",
    "psychiatry", "behavioral health", "mental health",
    "radiology", "imaging", "mri", "ct scan",
    "surgery", "surgical",
    "emergency", "er ", "trauma",
    "primary care", "family medicine", "internal medicine",
    "urgent care", "walk-in",
    "rehabilitation", "physical therapy", "occupational therapy",
    "dental", "dentistry",
    "pharmacy",
    "laboratory", "lab services",
    "pathology",
    "anesthesiology",
    "sports medicine",
    "pain management",
    "allergy", "immunology",
    "infectious disease",
    "geriatrics", "senior care",
    "neonatal", "nicu",
    "hospice", "palliative",
    "wound care",
    "sleep medicine",
    "bariatric", "weight loss surgery",
    "plastic surgery", "cosmetic",
    "vascular",
]

# Patient portal patterns
PORTAL_PATTERNS = [
    "patient portal", "mychart", "my chart", "patient login",
    "myhealth", "my health", "patient access", "health portal",
    "epic mychart", "cerner", "athenahealth",
    "follow my health", "healow", "nextgen",
]

# Scheduling / booking patterns
BOOKING_PATTERNS = [
    "book appointment", "schedule appointment", "make an appointment",
    "request appointment", "online scheduling", "book online",
    "schedule now", "schedule a visit", "book a visit",
    "new patient", "appointment request",
]

# Page type keywords for internal link discovery
PAGE_TYPE_KEYWORDS = {
    "about": ["about", "about-us", "about_us", "who-we-are", "our-story", "our-mission"],
    "contact": ["contact", "contact-us", "contact_us", "get-in-touch", "reach-us"],
    "services": ["services", "our-services", "service", "specialties", "specialty",
                 "what-we-do", "treatments", "procedures"],
    "locations": ["locations", "location", "find-us", "find-a-location", "our-locations",
                  "campuses", "offices", "clinics", "facilities"],
    "providers": ["providers", "doctors", "physicians", "our-team", "our-doctors",
                  "find-a-doctor", "find-a-provider", "medical-staff", "our-providers"],
    "insurance": ["insurance", "billing", "payment", "financial", "accepted-insurance",
                  "insurance-accepted", "payers"],
    "careers": ["careers", "jobs", "employment", "join-our-team", "work-with-us",
                "hiring", "openings"],
    "appointment": ["appointment", "schedule", "booking", "book", "reserve",
                    "patient-portal", "mychart"],
    "portal": ["portal", "mychart", "patient-login", "patient-access", "myhealth"],
}


# ---------------------------------------------------------------------------
# Page Fetching
# ---------------------------------------------------------------------------

def fetch_page(url, timeout=30):
    """
    Fetch a web page with proper headers and error handling.

    Args:
        url: URL to fetch.
        timeout: Request timeout in seconds.

    Returns:
        Dict {status_code, html, content_type, final_url, error}
    """
    result = {
        "status_code": None,
        "html": None,
        "content_type": None,
        "final_url": url,
        "error": None,
    }

    # Ensure URL has a scheme
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    }

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=timeout,
            allow_redirects=True,
            verify=True,
        )
        result["status_code"] = response.status_code
        result["html"] = response.text
        result["content_type"] = response.headers.get("Content-Type", "")
        result["final_url"] = response.url

    except requests.exceptions.SSLError:
        # Retry without SSL verification
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=timeout,
                allow_redirects=True,
                verify=False,
            )
            result["status_code"] = response.status_code
            result["html"] = response.text
            result["content_type"] = response.headers.get("Content-Type", "")
            result["final_url"] = response.url
        except Exception as e:
            result["error"] = f"SSL retry failed: {str(e)}"

    except requests.exceptions.ConnectionError as e:
        result["error"] = f"Connection error: {str(e)}"
    except requests.exceptions.Timeout:
        result["error"] = "Request timed out"
    except requests.exceptions.TooManyRedirects:
        result["error"] = "Too many redirects"
    except Exception as e:
        result["error"] = f"Fetch error: {str(e)}"

    return result


# ---------------------------------------------------------------------------
# Contact Info Extraction
# ---------------------------------------------------------------------------

def extract_contact_info(html):
    """
    Extract phone numbers, emails, addresses, and social links from HTML.

    Args:
        html: Raw HTML string.

    Returns:
        Dict {phones: [], emails: [], addresses: [], social_links: {}}
    """
    result = {
        "phones": [],
        "emails": [],
        "addresses": [],
        "social_links": {},
    }

    if not html:
        return result

    soup = BeautifulSoup(html, "html.parser")

    # Remove script and style elements for cleaner text extraction
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    text = soup.get_text(separator=" ", strip=True)

    # Extract phone numbers
    seen_phones = set()
    for pattern in PHONE_PATTERNS:
        for match in pattern.finditer(text):
            raw_phone = match.group()
            digits = re.sub(r'\D', '', raw_phone)
            # Valid US phone: 10 digits, or 11 starting with 1
            if len(digits) == 10:
                normalized = normalize_phone(raw_phone)
                if normalized and normalized not in seen_phones:
                    seen_phones.add(normalized)
                    result["phones"].append(normalized)
            elif len(digits) == 11 and digits.startswith("1"):
                normalized = normalize_phone(raw_phone)
                if normalized and normalized not in seen_phones:
                    seen_phones.add(normalized)
                    result["phones"].append(normalized)

    # Also check href="tel:..." links
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]
        if href.startswith("tel:"):
            phone_val = href[4:].strip()
            digits = re.sub(r'\D', '', phone_val)
            if len(digits) >= 10:
                normalized = normalize_phone(phone_val)
                if normalized and normalized not in seen_phones:
                    seen_phones.add(normalized)
                    result["phones"].append(normalized)

    # Extract emails
    seen_emails = set()
    for match in EMAIL_PATTERN.finditer(text):
        email = match.group().lower().strip()
        # Skip common false positives
        if email.endswith(".png") or email.endswith(".jpg") or email.endswith(".gif"):
            continue
        if email not in seen_emails:
            seen_emails.add(email)
            result["emails"].append(email)

    # Also check mailto: links
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]
        if href.startswith("mailto:"):
            email = href[7:].split("?")[0].strip().lower()
            if email and email not in seen_emails:
                seen_emails.add(email)
                result["emails"].append(email)

    # Extract addresses
    for match in ADDRESS_PATTERN.finditer(text):
        addr = match.group().strip()
        if addr and len(addr) > 10:
            result["addresses"].append(addr)

    # Extract social media links
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].lower()
        for domain, platform in SOCIAL_DOMAINS.items():
            if domain in href and platform not in result["social_links"]:
                result["social_links"][platform] = a_tag["href"]

    return result


# ---------------------------------------------------------------------------
# Page Metadata Extraction
# ---------------------------------------------------------------------------

def extract_page_metadata(html):
    """
    Extract title, meta description, Open Graph tags, and structured data.

    Args:
        html: Raw HTML string.

    Returns:
        Dict {title, description, og_tags: {}, structured_data: []}
    """
    result = {
        "title": "",
        "description": "",
        "og_tags": {},
        "structured_data": [],
    }

    if not html:
        return result

    soup = BeautifulSoup(html, "html.parser")

    # Title
    title_tag = soup.find("title")
    if title_tag:
        result["title"] = title_tag.get_text(strip=True)

    # Meta description
    meta_desc = soup.find("meta", attrs={"name": "description"})
    if meta_desc:
        result["description"] = meta_desc.get("content", "")

    # Open Graph tags
    for og_tag in soup.find_all("meta", attrs={"property": re.compile(r'^og:')}):
        prop = og_tag.get("property", "")
        content = og_tag.get("content", "")
        if prop and content:
            result["og_tags"][prop] = content

    # Twitter card tags
    for tw_tag in soup.find_all("meta", attrs={"name": re.compile(r'^twitter:')}):
        name = tw_tag.get("name", "")
        content = tw_tag.get("content", "")
        if name and content:
            result["og_tags"][name] = content

    # JSON-LD structured data
    for script_tag in soup.find_all("script", type="application/ld+json"):
        try:
            raw = script_tag.string
            if raw:
                data = json.loads(raw)
                if isinstance(data, list):
                    result["structured_data"].extend(data)
                else:
                    result["structured_data"].append(data)
        except (json.JSONDecodeError, TypeError):
            pass

    return result


# ---------------------------------------------------------------------------
# Healthcare-Specific Extraction
# ---------------------------------------------------------------------------

def extract_healthcare_info(html):
    """
    Extract healthcare-specific information from page HTML.

    Args:
        html: Raw HTML string.

    Returns:
        Dict {specialties: [], services: [], patient_portal_url,
              booking_url, accepts_insurance: bool, telehealth: bool}
    """
    result = {
        "specialties": [],
        "services": [],
        "patient_portal_url": None,
        "booking_url": None,
        "accepts_insurance": False,
        "telehealth": False,
    }

    if not html:
        return result

    soup = BeautifulSoup(html, "html.parser")

    # Remove script/style
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    text = soup.get_text(separator=" ", strip=True).lower()
    html_lower = html.lower()

    # Detect specialties
    seen_specialties = set()
    for keyword in SPECIALTY_KEYWORDS:
        if keyword in text:
            # Normalize the specialty name
            specialty = keyword.strip().title()
            if specialty not in seen_specialties:
                seen_specialties.add(specialty)
                result["specialties"].append(specialty)

    # Detect services by looking at headings and list items
    for heading in soup.find_all(["h1", "h2", "h3", "h4", "li"]):
        heading_text = heading.get_text(strip=True)
        if heading_text and 3 < len(heading_text) < 80:
            text_lower = heading_text.lower()
            # Check if it looks like a service listing
            service_indicators = [
                "service", "treatment", "procedure", "program",
                "care", "center", "clinic", "department",
            ]
            if any(ind in text_lower for ind in service_indicators):
                if heading_text not in result["services"]:
                    result["services"].append(heading_text)

    # Limit services to reasonable count
    result["services"] = result["services"][:50]

    # Detect patient portal links
    for a_tag in soup.find_all("a", href=True):
        link_text = a_tag.get_text(strip=True).lower()
        href = a_tag["href"].lower()
        combined = link_text + " " + href

        # Patient portal
        if not result["patient_portal_url"]:
            for pattern in PORTAL_PATTERNS:
                if pattern in combined:
                    result["patient_portal_url"] = a_tag["href"]
                    break

        # Booking / appointment
        if not result["booking_url"]:
            for pattern in BOOKING_PATTERNS:
                if pattern in combined:
                    result["booking_url"] = a_tag["href"]
                    break

    # Detect insurance acceptance
    insurance_keywords = [
        "insurance", "accepted insurance", "insurance accepted",
        "we accept", "payer", "billing", "financial assistance",
        "medicare", "medicaid", "blue cross", "aetna", "cigna",
        "united healthcare", "unitedhealthcare", "humana",
    ]
    for kw in insurance_keywords:
        if kw in text:
            result["accepts_insurance"] = True
            break

    # Detect telehealth
    telehealth_keywords = [
        "telehealth", "telemedicine", "virtual visit", "virtual care",
        "video visit", "online visit", "remote care", "virtual appointment",
    ]
    for kw in telehealth_keywords:
        if kw in text:
            result["telehealth"] = True
            break

    return result


# ---------------------------------------------------------------------------
# Tech Stack Detection
# ---------------------------------------------------------------------------

def detect_tech_stack(html):
    """
    Detect CMS, scheduling tools, analytics, and other tech from HTML.

    Args:
        html: Raw HTML string.

    Returns:
        Dict {cms, scheduling_vendor, analytics: [], chat_tools: []}
    """
    result = {
        "cms": None,
        "scheduling_vendor": None,
        "analytics": [],
        "chat_tools": [],
    }

    if not html:
        return result

    html_lower = html.lower()

    # CMS detection
    cms_signatures = {
        "WordPress": ["wp-content", "wp-includes", "wordpress"],
        "Drupal": ["drupal.js", "drupal.settings", "/sites/default/files"],
        "Squarespace": ["squarespace.com", "static.squarespace.com", "squarespace-cdn"],
        "Wix": ["wix.com", "parastorage.com", "wixstatic.com"],
        "Joomla": ["joomla", "/media/system/js/"],
        "Webflow": ["webflow.com", "assets.website-files.com"],
        "HubSpot CMS": ["hubspot.com", "hs-scripts.com", "hsstatic.net"],
        "Contentful": ["contentful.com", "ctfassets.net"],
        "Sitecore": ["sitecore", "/sitecore/"],
        "Adobe Experience Manager": ["/content/dam/", "adobeaemcloud.com", "/etc.clientlibs/"],
    }

    for cms_name, signatures in cms_signatures.items():
        for sig in signatures:
            if sig in html_lower:
                result["cms"] = cms_name
                break
        if result["cms"]:
            break

    # Scheduling vendor detection
    scheduling_signatures = {
        "ZocDoc": ["zocdoc.com", "zocdoc"],
        "Kyruus": ["kyruus.com", "kyruus"],
        "DocASAP": ["docasap.com", "docasap"],
        "Phreesia": ["phreesia.com", "phreesia"],
        "Healow": ["healow.com", "healow"],
        "Athenahealth": ["athenahealth.com", "athenanet"],
        "Epic MyChart": ["mychart.org", "mychart"],
        "Solv Health": ["solvhealth.com", "solv"],
        "Yext": ["yext.com", "yextpages"],
        "Healthgrades": ["healthgrades.com"],
        "Tebra (Kareo)": ["kareo.com", "tebra.com"],
        "SimplePractice": ["simplepractice.com"],
        "DrChrono": ["drchrono.com"],
        "Acuity Scheduling": ["acuityscheduling.com"],
        "Calendly": ["calendly.com"],
    }

    for vendor, signatures in scheduling_signatures.items():
        for sig in signatures:
            if sig in html_lower:
                result["scheduling_vendor"] = vendor
                break
        if result["scheduling_vendor"]:
            break

    # Analytics detection
    analytics_signatures = {
        "Google Analytics": ["google-analytics.com", "googletagmanager.com",
                            "gtag(", "ga.js", "analytics.js"],
        "Google Tag Manager": ["googletagmanager.com", "gtm.js"],
        "Facebook Pixel": ["facebook.com/tr", "fbq(", "fbevents.js"],
        "Hotjar": ["hotjar.com", "hj("],
        "Heap": ["heap-analytics", "heapanalytics.com"],
        "Mixpanel": ["mixpanel.com", "mixpanel"],
        "Segment": ["segment.com", "analytics.js/v1"],
        "Adobe Analytics": ["omniture.com", "2o7.net", "sc.omtrdc.net"],
        "Matomo": ["matomo.js", "piwik.js"],
        "Amplitude": ["amplitude.com", "amplitude"],
    }

    seen_analytics = set()
    for name, signatures in analytics_signatures.items():
        for sig in signatures:
            if sig in html_lower and name not in seen_analytics:
                seen_analytics.add(name)
                result["analytics"].append(name)
                break

    # Chat tool detection
    chat_signatures = {
        "Intercom": ["intercom.com", "intercomcdn.com", "widget.intercom.io"],
        "Drift": ["drift.com", "driftt.com"],
        "LiveChat": ["livechatinc.com", "livechat"],
        "Zendesk Chat": ["zopim.com", "zendesk.com/embeddable"],
        "Tawk.to": ["tawk.to", "embed.tawk.to"],
        "HubSpot Chat": ["hubspot.com", "hs-banner.com"],
        "Podium": ["podium.com"],
        "Birdeye": ["birdeye.com"],
    }

    seen_chat = set()
    for name, signatures in chat_signatures.items():
        for sig in signatures:
            if sig in html_lower and name not in seen_chat:
                seen_chat.add(name)
                result["chat_tools"].append(name)
                break

    return result


# ---------------------------------------------------------------------------
# Internal Link Discovery
# ---------------------------------------------------------------------------

def find_internal_links(html, base_url):
    """
    Find internal links that match important page types.

    Args:
        html: Raw HTML string.
        base_url: Base URL for resolving relative links.

    Returns:
        Dict {page_type: url} mapping.
    """
    result = {}

    if not html or not base_url:
        return result

    soup = BeautifulSoup(html, "html.parser")
    parsed_base = urlparse(base_url)
    base_domain = parsed_base.netloc.lower()

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]
        link_text = a_tag.get_text(strip=True).lower()

        # Resolve relative URL
        full_url = urljoin(base_url, href)
        parsed_url = urlparse(full_url)

        # Only consider internal links (same domain)
        if parsed_url.netloc.lower() != base_domain:
            continue

        # Skip anchors, javascript, mailto, tel
        if href.startswith("#") or href.startswith("javascript:"):
            continue
        if href.startswith("mailto:") or href.startswith("tel:"):
            continue

        path = parsed_url.path.lower()
        combined = link_text + " " + path

        # Match against page type keywords
        for page_type, keywords in PAGE_TYPE_KEYWORDS.items():
            if page_type in result:
                continue  # Already found this type
            for kw in keywords:
                if kw in combined:
                    result[page_type] = full_url
                    break

    return result


# ---------------------------------------------------------------------------
# Single Facility Crawl
# ---------------------------------------------------------------------------

def crawl_facility_website(location_id, max_depth=2):
    """
    Crawl a facility's website and extract all available information.

    Args:
        location_id: The facility location_id in the database.
        max_depth: Maximum depth of pages to crawl (1=homepage only).

    Returns:
        Dict with crawl summary and extracted data.
    """
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "SELECT location_id, facility_name, website_url, website_domain, "
            "city, state, phone_primary "
            "FROM facilities WHERE location_id = ?",
            (location_id,)
        )
        row = cursor.fetchone()
        if not row:
            print(f"  [WARN] Facility {location_id} not found")
            return None

        columns = ["location_id", "facility_name", "website_url",
                    "website_domain", "city", "state", "phone_primary"]
        facility = dict(zip(columns, row))

        website_url = facility.get("website_url", "")
        if not website_url:
            print(f"  [SKIP] {facility['facility_name']} - no website URL")
            return None

        print(f"  Crawling {facility['facility_name']} ({website_url})")

        # Aggregate results from all pages
        all_contact = {"phones": [], "emails": [], "addresses": [], "social_links": {}}
        all_metadata = {"title": "", "description": "", "og_tags": {}, "structured_data": []}
        all_healthcare = {
            "specialties": [], "services": [],
            "patient_portal_url": None, "booking_url": None,
            "accepts_insurance": False, "telehealth": False,
        }
        all_tech = {"cms": None, "scheduling_vendor": None, "analytics": [], "chat_tools": []}
        pages_crawled = []
        crawl_errors = []

        # Fetch homepage
        homepage_result = fetch_page(website_url)

        if homepage_result.get("error"):
            print(f"  [ERROR] Homepage fetch: {homepage_result['error']}")
            crawl_errors.append({"url": website_url, "error": homepage_result["error"]})
            # Store crawl result even on error
            crawl_data = {
                "location_id": location_id,
                "domain": facility.get("website_domain", ""),
                "url": website_url,
                "status_code": homepage_result.get("status_code"),
                "crawl_depth": 0,
                "extracted_data": {"error": homepage_result["error"]},
            }
            insert_crawl_result(conn, crawl_data)
            conn.close()
            return {
                "location_id": location_id,
                "pages_crawled": 0,
                "errors": crawl_errors,
                "success": False,
            }

        html = homepage_result.get("html", "")
        final_url = homepage_result.get("final_url", website_url)

        # Extract from homepage
        hp_contact = extract_contact_info(html)
        hp_metadata = extract_page_metadata(html)
        hp_healthcare = extract_healthcare_info(html)
        hp_tech = detect_tech_stack(html)

        pages_crawled.append({
            "url": final_url,
            "status_code": homepage_result.get("status_code"),
            "page_type": "homepage",
        })

        # Merge homepage results
        _merge_contact(all_contact, hp_contact)
        _merge_metadata(all_metadata, hp_metadata)
        _merge_healthcare(all_healthcare, hp_healthcare)
        _merge_tech(all_tech, hp_tech)

        # Find internal links for deeper crawl
        if max_depth > 1:
            internal_links = find_internal_links(html, final_url)

            for page_type, page_url in internal_links.items():
                if len(pages_crawled) >= 10:  # Cap at 10 pages per facility
                    break

                # Skip if we already crawled this URL
                if any(p["url"] == page_url for p in pages_crawled):
                    continue

                time.sleep(0.5)  # Polite crawl delay
                print(f"    Crawling {page_type}: {page_url}")

                sub_result = fetch_page(page_url)

                if sub_result.get("error"):
                    crawl_errors.append({"url": page_url, "error": sub_result["error"]})
                    continue

                sub_html = sub_result.get("html", "")
                if not sub_html:
                    continue

                pages_crawled.append({
                    "url": page_url,
                    "status_code": sub_result.get("status_code"),
                    "page_type": page_type,
                })

                # Extract from subpage
                sub_contact = extract_contact_info(sub_html)
                sub_metadata = extract_page_metadata(sub_html)
                sub_healthcare = extract_healthcare_info(sub_html)

                _merge_contact(all_contact, sub_contact)
                _merge_metadata(all_metadata, sub_metadata)
                _merge_healthcare(all_healthcare, sub_healthcare)

        # Deduplicate collected data
        all_contact["phones"] = list(set(all_contact["phones"]))[:20]
        all_contact["emails"] = list(set(all_contact["emails"]))[:20]
        all_healthcare["specialties"] = list(set(all_healthcare["specialties"]))[:50]
        all_healthcare["services"] = list(set(all_healthcare["services"]))[:100]
        all_tech["analytics"] = list(set(all_tech["analytics"]))
        all_tech["chat_tools"] = list(set(all_tech["chat_tools"]))

        # Store crawl result
        extracted_data = {
            "contact": all_contact,
            "metadata": all_metadata,
            "healthcare": all_healthcare,
            "tech_stack": all_tech,
            "pages_crawled": pages_crawled,
            "errors": crawl_errors,
        }

        crawl_record = {
            "location_id": location_id,
            "domain": facility.get("website_domain", "") or normalize_domain(website_url),
            "url": website_url,
            "status_code": homepage_result.get("status_code"),
            "crawl_depth": max_depth,
            "extracted_data": extracted_data,
        }
        insert_crawl_result(conn, crawl_record)

        # Update facility with enriched data
        update_fields = {}

        if all_contact["phones"] and not facility.get("phone_primary"):
            update_fields["phone_primary"] = all_contact["phones"][0]

        if all_healthcare["patient_portal_url"]:
            update_fields["patient_portal_url"] = all_healthcare["patient_portal_url"]

        if all_healthcare["booking_url"]:
            update_fields["booking_url"] = all_healthcare["booking_url"]

        if all_contact["emails"]:
            update_fields["contact_email"] = all_contact["emails"][0]

        if all_healthcare["specialties"]:
            update_fields["specialties"] = json.dumps(all_healthcare["specialties"])

        if all_tech["cms"]:
            update_fields["website_cms"] = all_tech["cms"]

        if all_tech["scheduling_vendor"]:
            update_fields["scheduling_vendor"] = all_tech["scheduling_vendor"]

        update_fields["last_crawled_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        update_fields["crawl_status"] = "completed"

        if update_fields:
            update_facility(conn, location_id, update_fields)

        conn.close()

        summary = {
            "location_id": location_id,
            "pages_crawled": len(pages_crawled),
            "phones_found": len(all_contact["phones"]),
            "emails_found": len(all_contact["emails"]),
            "specialties_found": len(all_healthcare["specialties"]),
            "services_found": len(all_healthcare["services"]),
            "cms": all_tech["cms"],
            "scheduling_vendor": all_tech["scheduling_vendor"],
            "patient_portal": bool(all_healthcare["patient_portal_url"]),
            "telehealth": all_healthcare["telehealth"],
            "accepts_insurance": all_healthcare["accepts_insurance"],
            "errors": len(crawl_errors),
            "success": True,
        }

        print(f"  Crawl complete: {len(pages_crawled)} pages, "
              f"{len(all_healthcare['specialties'])} specialties, "
              f"CMS={all_tech['cms']}")

        return summary

    except Exception as e:
        print(f"  [ERROR] Crawling facility {location_id}: {e}")
        traceback.print_exc()
        conn.close()
        return {"location_id": location_id, "success": False, "error": str(e)}


# ---------------------------------------------------------------------------
# Bulk Crawl
# ---------------------------------------------------------------------------

def crawl_all_facilities(limit=None, delay=2.0):
    """
    Crawl all facilities that have a website but haven't been crawled yet.

    Args:
        limit: Max number of facilities to crawl. None = unlimited.
        delay: Seconds between site crawls.

    Returns:
        Dict stats: {total_processed, success, failed, skipped}
    """
    stats = {
        "total_processed": 0,
        "success": 0,
        "failed": 0,
        "skipped": 0,
    }

    conn = get_connection()
    cursor = conn.cursor()

    query = (
        "SELECT location_id FROM facilities "
        "WHERE status != 'merged' "
        "AND website_url IS NOT NULL AND website_url != '' "
        "AND (crawl_status IS NULL OR crawl_status = 'pending') "
        "ORDER BY entity_confidence DESC"
    )

    if limit:
        query += f" LIMIT {int(limit)}"

    cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()

    location_ids = [row[0] for row in rows]
    total = len(location_ids)

    print(f"[Crawler] Found {total} facilities to crawl")

    for i, loc_id in enumerate(location_ids):
        if (i + 1) % 10 == 0 or i == 0:
            print(f"[Crawler] Progress: {i + 1}/{total}")

        stats["total_processed"] += 1

        try:
            result = crawl_facility_website(loc_id)

            if result is None:
                stats["skipped"] += 1
            elif result.get("success"):
                stats["success"] += 1
            else:
                stats["failed"] += 1

        except Exception as e:
            print(f"  [ERROR] {loc_id}: {e}")
            stats["failed"] += 1

        # Rate limit between different domains
        if delay > 0 and i < total - 1:
            time.sleep(delay)

    print(f"\n[Crawler] Crawl complete:")
    print(f"  Processed: {stats['total_processed']}")
    print(f"  Success:   {stats['success']}")
    print(f"  Failed:    {stats['failed']}")
    print(f"  Skipped:   {stats['skipped']}")

    return stats


# ---------------------------------------------------------------------------
# Helper: merge extracted data across pages
# ---------------------------------------------------------------------------

def _merge_contact(target, source):
    """Merge contact info from source into target."""
    for phone in source.get("phones", []):
        if phone not in target["phones"]:
            target["phones"].append(phone)
    for email in source.get("emails", []):
        if email not in target["emails"]:
            target["emails"].append(email)
    for addr in source.get("addresses", []):
        if addr not in target["addresses"]:
            target["addresses"].append(addr)
    for platform, url in source.get("social_links", {}).items():
        if platform not in target["social_links"]:
            target["social_links"][platform] = url


def _merge_metadata(target, source):
    """Merge metadata from source into target (prefer homepage values)."""
    if not target.get("title") and source.get("title"):
        target["title"] = source["title"]
    if not target.get("description") and source.get("description"):
        target["description"] = source["description"]
    target["og_tags"].update(source.get("og_tags", {}))
    target["structured_data"].extend(source.get("structured_data", []))


def _merge_healthcare(target, source):
    """Merge healthcare info from source into target."""
    for spec in source.get("specialties", []):
        if spec not in target["specialties"]:
            target["specialties"].append(spec)
    for svc in source.get("services", []):
        if svc not in target["services"]:
            target["services"].append(svc)
    if source.get("patient_portal_url") and not target.get("patient_portal_url"):
        target["patient_portal_url"] = source["patient_portal_url"]
    if source.get("booking_url") and not target.get("booking_url"):
        target["booking_url"] = source["booking_url"]
    if source.get("accepts_insurance"):
        target["accepts_insurance"] = True
    if source.get("telehealth"):
        target["telehealth"] = True


def _merge_tech(target, source):
    """Merge tech stack from source into target (prefer homepage detection)."""
    if not target.get("cms") and source.get("cms"):
        target["cms"] = source["cms"]
    if not target.get("scheduling_vendor") and source.get("scheduling_vendor"):
        target["scheduling_vendor"] = source["scheduling_vendor"]
    for item in source.get("analytics", []):
        if item not in target["analytics"]:
            target["analytics"].append(item)
    for item in source.get("chat_tools", []):
        if item not in target["chat_tools"]:
            target["chat_tools"].append(item)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Website Crawler Engine")
    print("=" * 50)

    # Demo: fetch and extract from a sample page
    test_url = "https://www.mayoclinic.org"
    print(f"\nDemo: Fetching {test_url}")

    page = fetch_page(test_url)
    if page.get("html"):
        print(f"  Status: {page['status_code']}")
        print(f"  Final URL: {page['final_url']}")
        print(f"  Content length: {len(page['html'])} chars")

        contact = extract_contact_info(page["html"])
        print(f"\n  Contact info:")
        print(f"    Phones: {contact['phones'][:5]}")
        print(f"    Emails: {contact['emails'][:5]}")
        print(f"    Social: {list(contact['social_links'].keys())}")

        metadata = extract_page_metadata(page["html"])
        print(f"\n  Metadata:")
        print(f"    Title: {metadata['title'][:80]}")
        print(f"    Description: {metadata['description'][:80]}")
        print(f"    Structured data: {len(metadata['structured_data'])} items")

        healthcare = extract_healthcare_info(page["html"])
        print(f"\n  Healthcare:")
        print(f"    Specialties: {healthcare['specialties'][:10]}")
        print(f"    Patient portal: {healthcare['patient_portal_url']}")
        print(f"    Telehealth: {healthcare['telehealth']}")

        tech = detect_tech_stack(page["html"])
        print(f"\n  Tech stack:")
        print(f"    CMS: {tech['cms']}")
        print(f"    Scheduling: {tech['scheduling_vendor']}")
        print(f"    Analytics: {tech['analytics']}")
        print(f"    Chat: {tech['chat_tools']}")

        links = find_internal_links(page["html"], test_url)
        print(f"\n  Internal links found:")
        for ptype, purl in links.items():
            print(f"    {ptype}: {purl}")
    else:
        print(f"  Error: {page.get('error')}")
