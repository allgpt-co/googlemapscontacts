"""
Crawl compliance engine.

Handles robots.txt fetching/parsing, domain exclusion, rate limiting,
and compliant HTTP fetching. Ensures all web crawling respects site policies.
"""

import sys
import os
import time
import re
import threading
import requests
from urllib.parse import urlparse
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection


# =============================================================================
# Excluded domains (social media, directories, aggregators)
# =============================================================================

EXCLUDED_DOMAINS = {
    "facebook.com",
    "twitter.com",
    "x.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "tiktok.com",
    "pinterest.com",
    "yelp.com",
    "yellowpages.com",
    "bbb.org",
    "mapquest.com",
    "manta.com",
    "superpages.com",
    "whitepages.com",
    "angieslist.com",
    "angi.com",
    "healthgrades.com",
    "vitals.com",
    "zocdoc.com",
    "webmd.com",
    "wikipedia.org",
    "reddit.com",
    "nextdoor.com",
    "glassdoor.com",
    "indeed.com",
}

USER_AGENT = (
    "HealthcareFacilityBot/1.0 (+https://example.com/bot; "
    "research-purposes-only; respects-robots-txt)"
)

# Default rate limit in seconds
DEFAULT_RATE_LIMIT = 2.0

# Per-domain locks for rate limiting
_domain_locks = {}
_domain_locks_guard = threading.Lock()
_domain_last_request = {}


# =============================================================================
# Table creation helper
# =============================================================================

def _ensure_crawl_policies_table():
    """Create the crawl_policies table if it doesn't exist."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS crawl_policies (
            domain TEXT PRIMARY KEY,
            robots_txt TEXT,
            robots_fetched_at TIMESTAMP,
            rate_limit_ms INTEGER DEFAULT 2000,
            is_excluded INTEGER DEFAULT 0,
            exclusion_reason TEXT,
            last_request_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_crawl_policies_excluded ON crawl_policies(is_excluded)")
    conn.commit()


def _get_domain_lock(domain):
    """Get or create a threading lock for the given domain."""
    with _domain_locks_guard:
        if domain not in _domain_locks:
            _domain_locks[domain] = threading.Lock()
        return _domain_locks[domain]


# =============================================================================
# Robots.txt fetching and parsing
# =============================================================================

def fetch_robots_txt(domain):
    """
    Fetch robots.txt for a domain, with DB caching.

    Checks the crawl_policies table first. If not cached or stale (>7 days),
    fetches fresh and stores it.

    Args:
        domain: Domain name (e.g., "example.com").

    Returns:
        robots.txt content as string, or None if not available.
    """
    _ensure_crawl_policies_table()
    conn = get_connection()
    domain = domain.lower().strip()

    if domain.startswith("www."):
        domain = domain[4:]

    # Check cache
    row = conn.execute(
        "SELECT robots_txt, robots_fetched_at FROM crawl_policies WHERE domain = ?",
        (domain,)
    ).fetchone()

    if row and row["robots_fetched_at"]:
        # Check if cache is fresh (within 7 days)
        try:
            fetched = datetime.fromisoformat(row["robots_fetched_at"])
            age_days = (datetime.utcnow() - fetched).days
            if age_days < 7:
                return row["robots_txt"]
        except (ValueError, TypeError):
            pass

    # Fetch fresh
    robots_text = None
    try:
        url = f"https://{domain}/robots.txt"
        resp = requests.get(url, timeout=10, headers={"User-Agent": USER_AGENT})
        if resp.status_code == 200 and "text" in resp.headers.get("content-type", "text"):
            robots_text = resp.text
        else:
            robots_text = None
    except requests.RequestException:
        # Try http fallback
        try:
            url = f"http://{domain}/robots.txt"
            resp = requests.get(url, timeout=10, headers={"User-Agent": USER_AGENT})
            if resp.status_code == 200 and "text" in resp.headers.get("content-type", "text"):
                robots_text = resp.text
        except requests.RequestException:
            robots_text = None

    # Store in DB
    now = datetime.utcnow().isoformat()
    if row:
        conn.execute(
            "UPDATE crawl_policies SET robots_txt = ?, robots_fetched_at = ? WHERE domain = ?",
            (robots_text, now, domain)
        )
    else:
        conn.execute(
            "INSERT INTO crawl_policies (domain, robots_txt, robots_fetched_at) VALUES (?, ?, ?)",
            (domain, robots_text, now)
        )
    conn.commit()

    return robots_text


def parse_robots_txt(text, user_agent="*"):
    """
    Parse robots.txt content and extract rules for the given user agent.

    Args:
        text: Raw robots.txt content.
        user_agent: User agent to match rules for. "*" matches the wildcard group.

    Returns:
        Dict with keys:
            disallowed: list of disallowed path patterns
            allowed: list of explicitly allowed path patterns
            crawl_delay: float seconds, or None
    """
    result = {
        "disallowed": [],
        "allowed": [],
        "crawl_delay": None,
    }

    if not text:
        return result

    current_agent = None
    ua_lower = user_agent.lower()

    for line in text.splitlines():
        line = line.strip()
        # Remove comments
        if "#" in line:
            line = line[:line.index("#")].strip()
        if not line:
            continue

        if ":" not in line:
            continue

        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()

        if key == "user-agent":
            current_agent = value.lower()
        elif current_agent and (current_agent == ua_lower or current_agent == "*"):
            if key == "disallow" and value:
                result["disallowed"].append(value)
            elif key == "allow" and value:
                result["allowed"].append(value)
            elif key == "crawl-delay":
                try:
                    result["crawl_delay"] = float(value)
                except ValueError:
                    pass

    return result


def is_url_allowed(url):
    """
    Check if a URL is allowed to be crawled based on robots.txt and exclusions.

    Args:
        url: Full URL to check.

    Returns:
        True if crawling is allowed, False otherwise.
    """
    if not url:
        return False

    try:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith("www."):
            domain = domain[4:]
        path = parsed.path or "/"
    except Exception:
        return False

    # Check excluded domains
    for excluded in EXCLUDED_DOMAINS:
        if domain == excluded or domain.endswith("." + excluded):
            return False

    # Check DB exclusions
    _ensure_crawl_policies_table()
    conn = get_connection()
    row = conn.execute(
        "SELECT is_excluded FROM crawl_policies WHERE domain = ?",
        (domain,)
    ).fetchone()
    if row and row["is_excluded"]:
        return False

    # Check robots.txt
    robots_text = fetch_robots_txt(domain)
    if robots_text is None:
        # No robots.txt found = assume allowed
        return True

    rules = parse_robots_txt(robots_text, USER_AGENT)

    # Check allowed paths first (more specific rules take precedence)
    for pattern in rules["allowed"]:
        if _path_matches(path, pattern):
            return True

    # Check disallowed paths
    for pattern in rules["disallowed"]:
        if _path_matches(path, pattern):
            return False

    return True


def _path_matches(path, pattern):
    """Check if a URL path matches a robots.txt pattern."""
    if not pattern:
        return False

    # Convert robots.txt pattern to regex
    # * matches any sequence of characters
    # $ at end means exact match
    regex_pattern = ""
    for char in pattern:
        if char == "*":
            regex_pattern += ".*"
        elif char == "$":
            regex_pattern += "$"
        else:
            regex_pattern += re.escape(char)

    if not regex_pattern.endswith("$"):
        regex_pattern += ".*"

    try:
        return bool(re.match(regex_pattern, path))
    except re.error:
        return path.startswith(pattern.rstrip("*$"))


# =============================================================================
# Rate limiting
# =============================================================================

def get_rate_limit(domain):
    """
    Get the rate limit (in seconds) for a domain.

    Checks robots.txt crawl-delay first, then DB setting, then default.

    Args:
        domain: Domain name.

    Returns:
        Rate limit in seconds (float).
    """
    domain = domain.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]

    # Check robots.txt for crawl-delay
    robots_text = fetch_robots_txt(domain)
    if robots_text:
        rules = parse_robots_txt(robots_text)
        if rules["crawl_delay"] is not None:
            return max(rules["crawl_delay"], 1.0)

    # Check DB for custom rate limit
    _ensure_crawl_policies_table()
    conn = get_connection()
    row = conn.execute(
        "SELECT rate_limit_ms FROM crawl_policies WHERE domain = ?",
        (domain,)
    ).fetchone()
    if row and row["rate_limit_ms"]:
        return row["rate_limit_ms"] / 1000.0

    return DEFAULT_RATE_LIMIT


def wait_for_rate_limit(domain):
    """
    Block until the rate limit for a domain has elapsed since the last request.
    Thread-safe via per-domain locks.

    Args:
        domain: Domain name.
    """
    domain = domain.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]

    lock = _get_domain_lock(domain)
    rate_limit = get_rate_limit(domain)

    with lock:
        last_time = _domain_last_request.get(domain, 0)
        elapsed = time.time() - last_time
        if elapsed < rate_limit:
            time.sleep(rate_limit - elapsed)
        _domain_last_request[domain] = time.time()

        # Update last_request_at in DB
        _ensure_crawl_policies_table()
        conn = get_connection()
        now = datetime.utcnow().isoformat()
        conn.execute(
            "UPDATE crawl_policies SET last_request_at = ? WHERE domain = ?",
            (now, domain)
        )
        conn.commit()


# =============================================================================
# Compliant fetch
# =============================================================================

def compliant_fetch(url, timeout=30):
    """
    Fetch a URL while respecting robots.txt, rate limits, and exclusions.

    Args:
        url: URL to fetch.
        timeout: Request timeout in seconds.

    Returns:
        Dict with keys:
            status_code: HTTP status code (or 0 for errors)
            html: Response text (or None)
            final_url: Final URL after redirects
            compliant: bool indicating if the request was allowed
            reason: Explanation string
    """
    result = {
        "status_code": 0,
        "html": None,
        "final_url": url,
        "compliant": False,
        "reason": "",
    }

    if not url:
        result["reason"] = "empty_url"
        return result

    try:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith("www."):
            bare_domain = domain[4:]
        else:
            bare_domain = domain
    except Exception as e:
        result["reason"] = f"url_parse_error: {e}"
        return result

    # Check exclusions
    for excluded in EXCLUDED_DOMAINS:
        if bare_domain == excluded or bare_domain.endswith("." + excluded):
            result["reason"] = f"excluded_domain: {excluded}"
            return result

    # Check DB exclusion
    _ensure_crawl_policies_table()
    conn = get_connection()
    row = conn.execute(
        "SELECT is_excluded, exclusion_reason FROM crawl_policies WHERE domain = ?",
        (bare_domain,)
    ).fetchone()
    if row and row["is_excluded"]:
        result["reason"] = f"db_excluded: {row['exclusion_reason'] or 'no reason given'}"
        return result

    # Check robots.txt
    if not is_url_allowed(url):
        result["reason"] = "robots_txt_disallowed"
        return result

    # Wait for rate limit
    wait_for_rate_limit(bare_domain)

    # Perform fetch
    try:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        result["status_code"] = resp.status_code
        result["final_url"] = resp.url
        result["html"] = resp.text
        result["compliant"] = True
        result["reason"] = "ok"
    except requests.Timeout:
        result["reason"] = "timeout"
    except requests.ConnectionError:
        result["reason"] = "connection_error"
    except requests.RequestException as e:
        result["reason"] = f"request_error: {e}"

    return result


# =============================================================================
# Domain exclusion management
# =============================================================================

def add_domain_exclusion(domain, reason):
    """
    Add a domain to the exclusion list.

    Args:
        domain: Domain name to exclude.
        reason: Reason for exclusion.
    """
    _ensure_crawl_policies_table()
    conn = get_connection()
    domain = domain.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]

    row = conn.execute(
        "SELECT domain FROM crawl_policies WHERE domain = ?",
        (domain,)
    ).fetchone()

    now = datetime.utcnow().isoformat()
    if row:
        conn.execute(
            "UPDATE crawl_policies SET is_excluded = 1, exclusion_reason = ? WHERE domain = ?",
            (reason, domain)
        )
    else:
        conn.execute(
            "INSERT INTO crawl_policies (domain, is_excluded, exclusion_reason, created_at) "
            "VALUES (?, 1, ?, ?)",
            (domain, reason, now)
        )
    conn.commit()
    print(f"[Compliance] Excluded domain: {domain} ({reason})")


def remove_domain_exclusion(domain):
    """Remove a domain from the exclusion list."""
    _ensure_crawl_policies_table()
    conn = get_connection()
    domain = domain.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]

    conn.execute(
        "UPDATE crawl_policies SET is_excluded = 0, exclusion_reason = NULL WHERE domain = ?",
        (domain,)
    )
    conn.commit()
    print(f"[Compliance] Removed exclusion for: {domain}")


# =============================================================================
# Compliance report
# =============================================================================

def get_compliance_report():
    """
    Generate a compliance report with stats on robots.txt coverage, exclusions,
    and rate limiting.

    Returns:
        Dict with compliance statistics.
    """
    _ensure_crawl_policies_table()
    conn = get_connection()

    total_domains = conn.execute(
        "SELECT COUNT(*) FROM crawl_policies"
    ).fetchone()[0]

    with_robots = conn.execute(
        "SELECT COUNT(*) FROM crawl_policies WHERE robots_txt IS NOT NULL"
    ).fetchone()[0]

    excluded_count = conn.execute(
        "SELECT COUNT(*) FROM crawl_policies WHERE is_excluded = 1"
    ).fetchone()[0]

    # Get excluded domains list
    excluded_rows = conn.execute(
        "SELECT domain, exclusion_reason FROM crawl_policies WHERE is_excluded = 1"
    ).fetchall()
    excluded_list = [
        {"domain": row["domain"], "reason": row["exclusion_reason"]}
        for row in excluded_rows
    ]

    # Recently crawled domains (last 24h)
    recent_rows = conn.execute(
        "SELECT domain, last_request_at FROM crawl_policies "
        "WHERE last_request_at IS NOT NULL "
        "ORDER BY last_request_at DESC LIMIT 20"
    ).fetchall()
    recently_crawled = [
        {"domain": row["domain"], "last_request": row["last_request_at"]}
        for row in recent_rows
    ]

    # Domains with custom rate limits
    custom_rate = conn.execute(
        "SELECT COUNT(*) FROM crawl_policies WHERE rate_limit_ms != 2000 AND rate_limit_ms IS NOT NULL"
    ).fetchone()[0]

    return {
        "total_domains_tracked": total_domains,
        "domains_with_robots_txt": with_robots,
        "domains_without_robots_txt": total_domains - with_robots,
        "excluded_domains_count": excluded_count,
        "builtin_excluded_domains": len(EXCLUDED_DOMAINS),
        "excluded_domains": excluded_list,
        "recently_crawled": recently_crawled,
        "custom_rate_limit_domains": custom_rate,
        "default_rate_limit_seconds": DEFAULT_RATE_LIMIT,
        "user_agent": USER_AGENT,
    }


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    from database import init_db
    init_db()
    _ensure_crawl_policies_table()

    print("=" * 60)
    print("Compliance Engine - Self Test")
    print("=" * 60)

    # Test robots.txt parsing
    print("\n--- Test: Parse robots.txt ---")
    sample_robots = """
User-agent: *
Disallow: /admin/
Disallow: /private/
Allow: /public/
Crawl-delay: 3

User-agent: Googlebot
Disallow: /no-google/
"""
    rules = parse_robots_txt(sample_robots, user_agent="*")
    print(f"  Disallowed: {rules['disallowed']}")
    print(f"  Allowed: {rules['allowed']}")
    print(f"  Crawl-delay: {rules['crawl_delay']}")

    # Test URL checking
    print("\n--- Test: URL allowed checks ---")
    test_urls = [
        "https://www.facebook.com/somehospital",
        "https://yelp.com/biz/hospital",
        "https://mayoclinic.org/departments",
        "https://example.com/admin/secret",
    ]
    for url in test_urls:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        if domain.startswith("www."):
            domain = domain[4:]
        is_excluded = domain in EXCLUDED_DOMAINS
        print(f"  {url}")
        print(f"    Excluded by domain list: {is_excluded}")

    # Test exclusion management
    print("\n--- Test: Domain exclusion ---")
    add_domain_exclusion("spamsite.com", "known spam domain")

    # Compliance report
    print("\n--- Compliance Report ---")
    report = get_compliance_report()
    for key, value in report.items():
        if not isinstance(value, (list, dict)):
            print(f"  {key}: {value}")

    print("\nDone.")
