"""Broken site detection, parked domain detection, social-only flagging."""
import sys, os, re, time, json
import requests
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection, update_facility

PARKED_PATTERNS = [
    r"domain.{0,20}(for sale|is available|has expired|buy this)",
    r"parked\s*(by|domain|free)", r"coming\s*soon", r"under\s*construction",
    r"site\s*not\s*found", r"godaddy\.com/parking", r"sedoparking",
    r"hugedomains\.com", r"dan\.com", r"namecheap\.com.*parking",
    r"this\s*domain\s*(is|has)", r"register\s*this\s*domain",
]
PARKED_RE = [re.compile(p, re.IGNORECASE) for p in PARKED_PATTERNS]

SOCIAL_ONLY_DOMAINS = {"facebook.com", "instagram.com", "twitter.com", "x.com",
                        "linkedin.com", "tiktok.com", "youtube.com"}

def detect_parked_domain(html, url):
    if not html or len(html.strip()) < 200:
        return True, "extremely_short_content"
    text = re.sub(r'<[^>]+>', '', html).strip()
    if len(text) < 500:
        return True, "minimal_visible_text"
    for pat in PARKED_RE:
        if pat.search(html[:5000]):
            return True, pat.pattern[:40]
    return False, None

def detect_social_only(url):
    if not url:
        return False
    domain = urlparse(url).netloc.lower().replace("www.", "")
    return any(domain == d or domain.endswith("." + d) for d in SOCIAL_ONLY_DOMAINS)

def validate_website(url, timeout=15):
    result = {"url": url, "final_url": url, "status_code": 0, "is_accessible": False,
              "is_redirect": False, "redirect_chain": [], "is_parked": False,
              "parked_reason": None, "is_social_only": False, "is_expired": False,
              "is_coming_soon": False, "has_real_content": False, "content_length": 0,
              "ssl_valid": False, "response_time_ms": 0, "validation_errors": []}
    if not url:
        result["validation_errors"].append("empty_url")
        return result
    result["is_social_only"] = detect_social_only(url)
    start = time.time()
    try:
        resp = requests.get(url, timeout=timeout, allow_redirects=True,
                            headers={"User-Agent": "HealthcareDiscoveryBot/1.0"})
        result["response_time_ms"] = int((time.time() - start) * 1000)
        result["status_code"] = resp.status_code
        result["final_url"] = resp.url
        result["is_accessible"] = resp.status_code < 400
        result["is_redirect"] = len(resp.history) > 0
        result["redirect_chain"] = [r.url for r in resp.history]
        result["ssl_valid"] = url.startswith("https://")
        result["content_length"] = len(resp.text)
        if resp.status_code == 200:
            is_parked, reason = detect_parked_domain(resp.text, url)
            result["is_parked"] = is_parked
            result["parked_reason"] = reason
            result["has_real_content"] = not is_parked and len(resp.text) > 2000
        if resp.status_code in (404, 410):
            result["is_expired"] = True
    except requests.exceptions.SSLError:
        result["validation_errors"].append("ssl_error")
    except requests.exceptions.ConnectionError:
        result["validation_errors"].append("connection_error")
        result["is_expired"] = True
    except requests.exceptions.Timeout:
        result["validation_errors"].append("timeout")
    except Exception as e:
        result["validation_errors"].append(str(e)[:100])
    return result

def validate_all_websites(limit=None):
    conn = get_connection()
    sql = "SELECT location_id, website_url, qa_flags FROM facilities WHERE website_url IS NOT NULL AND website_url != '' AND status = 'active'"
    if limit:
        sql += f" LIMIT {limit}"
    rows = conn.execute(sql).fetchall()
    stats = {"total_checked": 0, "accessible": 0, "broken": 0, "parked": 0,
             "social_only": 0, "expired": 0, "ssl_invalid": 0}
    for row in rows:
        loc_id, url, qa_flags = row[0], row[1], row[2] or ""
        stats["total_checked"] += 1
        result = validate_website(url)
        try:
            parsed_flags = json.loads(qa_flags) if qa_flags else []
            if not isinstance(parsed_flags, list):
                parsed_flags = [parsed_flags]
        except (json.JSONDecodeError, TypeError):
            parsed_flags = [f.strip() for f in qa_flags.split(",")] if qa_flags else []
        flags = set(parsed_flags)
        flags.discard("")
        if result["is_accessible"]:
            stats["accessible"] += 1
        else:
            stats["broken"] += 1
            flags.add("broken_website")
        if result["is_parked"]:
            stats["parked"] += 1
            flags.add("parked_domain")
        if result["is_social_only"]:
            stats["social_only"] += 1
            flags.add("social_only_presence")
        if result["is_expired"]:
            stats["expired"] += 1
            flags.add("expired_domain")
        if not result["ssl_valid"]:
            stats["ssl_invalid"] += 1
        update_facility(loc_id, {"qa_flags": list(flags)})
        if stats["total_checked"] % 50 == 0:
            print(f"  Validated {stats['total_checked']}/{len(rows)}...")
        time.sleep(0.5)
    print(f"[SiteValidator] Complete: {stats}")
    return stats

def get_validation_report():
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM facilities WHERE website_url IS NOT NULL AND website_url != ''").fetchone()[0]
    broken = conn.execute("SELECT COUNT(*) FROM facilities WHERE qa_flags LIKE '%broken_website%'").fetchone()[0]
    parked = conn.execute("SELECT COUNT(*) FROM facilities WHERE qa_flags LIKE '%parked_domain%'").fetchone()[0]
    social = conn.execute("SELECT COUNT(*) FROM facilities WHERE qa_flags LIKE '%social_only%'").fetchone()[0]
    return {"total_with_website": total, "broken": broken, "parked": parked, "social_only": social}

if __name__ == "__main__":
    r = validate_website("https://www.mayoclinic.org")
    print(f"Mayo Clinic: accessible={r['is_accessible']}, parked={r['is_parked']}, time={r['response_time_ms']}ms")
    r = validate_website("https://thisdomaindoesnotexist12345.com")
    print(f"Nonexistent: accessible={r['is_accessible']}, errors={r['validation_errors']}")
