"""JS rendering engine using Playwright for modern websites."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests, json, re

def is_playwright_available():
    try:
        from playwright.sync_api import sync_playwright
        return True
    except ImportError:
        return False

def render_page(url, timeout=30000, wait_for="networkidle"):
    if not is_playwright_available():
        return {"html": "", "error": "playwright not installed", "rendered": False}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, timeout=timeout, wait_until=wait_for)
            html = page.content()
            title = page.title()
            final_url = page.url
            browser.close()
            return {"html": html, "status_code": 200, "final_url": final_url,
                    "title": title, "rendered": True, "error": None}
    except Exception as e:
        return {"html": "", "error": str(e), "rendered": False}

def _is_thin_html(html):
    if not html:
        return True
    text = re.sub(r'<[^>]+>', '', html)
    text = re.sub(r'\s+', ' ', text).strip()
    return len(text) < 1000

def smart_fetch(url, timeout=30):
    try:
        resp = requests.get(url, timeout=timeout, headers={"User-Agent": "HealthcareDiscoveryBot/1.0"}, allow_redirects=True)
        html = resp.text
        if _is_thin_html(html) and is_playwright_available():
            result = render_page(url)
            if result.get("rendered"):
                return {"html": result["html"], "status_code": resp.status_code,
                        "final_url": result.get("final_url", url), "rendered": True, "method": "playwright"}
        return {"html": html, "status_code": resp.status_code,
                "final_url": resp.url, "rendered": False, "method": "http"}
    except Exception as e:
        return {"html": "", "status_code": 0, "error": str(e), "rendered": False, "method": "http"}

def extract_rendered_data(url):
    result = smart_fetch(url)
    html = result.get("html", "")
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    text = soup.get_text(separator=' ', strip=True)
    links = [a.get('href', '') for a in soup.find_all('a', href=True)]
    structured = []
    for script in soup.find_all('script', type='application/ld+json'):
        try:
            structured.append(json.loads(script.string))
        except Exception:
            pass
    title = soup.title.string if soup.title else ''
    meta_desc = ''
    meta_tag = soup.find('meta', attrs={'name': 'description'})
    if meta_tag:
        meta_desc = meta_tag.get('content', '')
    return {"text": text[:5000], "links": links[:100], "structured_data": structured,
            "title": title, "meta_description": meta_desc}

if __name__ == "__main__":
    print(f"Playwright available: {is_playwright_available()}")
    r = smart_fetch("https://www.mayoclinic.org")
    print(f"smart_fetch: method={r['method']}, html_len={len(r.get('html',''))}")
