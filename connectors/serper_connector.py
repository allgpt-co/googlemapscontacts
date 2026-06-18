"""
Serper.dev API connector for healthcare facility discovery.
PRIMARY discovery engine — uses Google Search, Maps, and Places via Serper API.
"""

import requests
import time
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Use the user's active valid API key directly
SERPER_API_KEY = "2500ca8c9c7defd324c5d9d3dcd4db1009ed7e9c"
BASE_HEADERS = {
    "X-API-KEY": SERPER_API_KEY,
    "Content-Type": "application/json",
}

MAX_RETRIES = 3
RATE_LIMIT_DELAY = 1.0  # seconds between calls


def _request_with_retry(method, url, headers, json_body=None, params=None):
    """Make an HTTP request with exponential-backoff retry logic."""
    last_exception = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if method == "POST":
                resp = requests.post(url, headers=headers, json=json_body, timeout=30)
            else:
                resp = requests.get(url, headers=headers, params=params, timeout=30)

            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 429:
                wait = 2 ** attempt
                print(f"[serper] Rate limited (429). Retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
                time.sleep(wait)
                continue
            else:
                print(f"[serper] HTTP {resp.status_code}: {resp.text[:300]}")
                resp.raise_for_status()

        except requests.exceptions.RequestException as exc:
            last_exception = exc
            wait = 2 ** attempt
            print(f"[serper] Request error: {exc}. Retrying in {wait}s (attempt {attempt}/{MAX_RETRIES})")
            time.sleep(wait)

    print(f"[serper] All {MAX_RETRIES} retries exhausted.")
    if last_exception:
        raise last_exception
    return {}


def search_web(query, num_results=100, gl="us", location="United States"):
    """
    Run a web search via Serper.dev.

    Args:
        query: Search query string.
        num_results: Number of results to request (max 100 per call).
        gl: Country code.
        location: Geo location hint.

    Returns:
        Full JSON response dict from the Serper API.
    """
    print(f"[serper] Web search: {query!r}  (num={num_results})")
    body = {
        "q": query,
        "gl": "us",
        "hl": "en",
        "num": num_results,
        "location": location,
    }
    result = _request_with_retry("POST", "https://google.serper.dev/search", BASE_HEADERS, json_body=body)
    organic_count = len(result.get("organic", []))
    print(f"[serper] Web search returned {organic_count} organic results")
    time.sleep(RATE_LIMIT_DELAY)
    return result


def search_maps(query, gl="us", location=None):
    """
    Run a maps/local search via Serper.dev.

    Args:
        query: Search query string.
        gl: Country code.
        location: Optional location string (e.g. "New York, NY").

    Returns:
        Full JSON response dict with places data.
    """
    print(f"[serper] Maps search: {query!r}  (location={location})")
    body = {
        "q": query,
        "gl": "us",
        "hl": "en",
    }
    if location:
        body["location"] = location
    result = _request_with_retry("POST", "https://google.serper.dev/maps", BASE_HEADERS, json_body=body)
    places_count = len(result.get("places", []))
    print(f"[serper] Maps search returned {places_count} places")
    time.sleep(RATE_LIMIT_DELAY)
    return result


def search_places(query, gl="us", location=None):
    """
    Run a places search via Serper.dev.

    Args:
        query: Search query string.
        gl: Country code.
        location: Optional location string.

    Returns:
        Full JSON response dict.
    """
    print(f"[serper] Places search: {query!r}  (location={location})")
    body = {
        "q": query,
        "gl": "us",
        "hl": "en",
    }
    if location:
        body["location"] = location
    result = _request_with_retry("POST", "https://google.serper.dev/places", BASE_HEADERS, json_body=body)
    places_count = len(result.get("places", []))
    print(f"[serper] Places search returned {places_count} places")
    time.sleep(RATE_LIMIT_DELAY)
    return result


def _parse_map_place(place, query_used):
    """Normalise a single place record from maps/places response."""
    return {
        "name": place.get("title", ""),
        "address": place.get("address", ""),
        "phone": place.get("phoneNumber", place.get("phone", "")),
        "website": place.get("website", ""),
        "lat": place.get("latitude", place.get("lat", None)),
        "lng": place.get("longitude", place.get("lng", None)),
        "place_id": place.get("placeId", place.get("cid", "")),
        "categories": place.get("category", place.get("categories", "")),
        "rating": place.get("rating", None),
        "reviews_count": place.get("ratingCount", place.get("reviewsCount", 0)),
        "query_used": query_used,
        "source_type": "serper_maps",
    }


def _parse_organic_result(item, query_used):
    """Normalise a single organic web result into a facility-like dict."""
    return {
        "name": item.get("title", ""),
        "address": "",
        "phone": "",
        "website": item.get("link", ""),
        "lat": None,
        "lng": None,
        "place_id": "",
        "categories": "",
        "rating": None,
        "reviews_count": 0,
        "query_used": query_used,
        "source_type": "serper_web",
    }


def discover_facilities_in_area(category, city, state, num_results=100):
    """
    Discover healthcare facilities by combining maps and web search results.

    Args:
        category: Facility type, e.g. "hospitals", "nursing homes".
        city: City name.
        state: State name or abbreviation.
        num_results: Number of web results to request.

    Returns:
        Deduplicated list of facility dicts.
    """
    query = f"{category} in {city} {state}"
    print(f"[serper] Discovering facilities: {query}")

    facilities = []
    seen_names = set()

    # --- Maps search ---
    try:
        maps_resp = search_maps(query, location=f"{city}, {state}")
        for place in maps_resp.get("places", []):
            rec = _parse_map_place(place, query)
            key = rec["name"].strip().lower()
            if key and key not in seen_names:
                seen_names.add(key)
                facilities.append(rec)
    except Exception as exc:
        print(f"[serper] Maps search failed for {query!r}: {exc}")

    # --- Web search ---
    try:
        web_resp = search_web(query, num_results=num_results)
        for item in web_resp.get("organic", []):
            rec = _parse_organic_result(item, query)
            key = rec["name"].strip().lower()
            if key and key not in seen_names:
                seen_names.add(key)
                facilities.append(rec)
    except Exception as exc:
        print(f"[serper] Web search failed for {query!r}: {exc}")

    print(f"[serper] Discovered {len(facilities)} unique facilities for {query!r}")
    return facilities


def resolve_website(facility_name, city, state, phone=None):
    """
    Try multiple search query variants to find the official website for a facility.

    Args:
        facility_name: Name of the healthcare facility.
        city: City.
        state: State.
        phone: Optional phone number to improve matching.

    Returns:
        List of candidate dicts: {url, domain, title, snippet, query_variant, position}.
    """
    queries = [
        f'"{facility_name}" {city} {state} official website',
        f"{facility_name} {city} {state}",
    ]
    if phone:
        queries.append(f"{facility_name} {phone}")

    candidates = []
    seen_urls = set()

    for variant in queries:
        try:
            resp = search_web(variant, num_results=10)
            for idx, item in enumerate(resp.get("organic", [])):
                url = item.get("link", "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                # Extract domain
                try:
                    from urllib.parse import urlparse
                    domain = urlparse(url).netloc
                except Exception:
                    domain = url.split("/")[2] if len(url.split("/")) > 2 else url
                candidates.append({
                    "url": url,
                    "domain": domain,
                    "title": item.get("title", ""),
                    "snippet": item.get("snippet", ""),
                    "query_variant": variant,
                    "position": idx + 1,
                })
        except Exception as exc:
            print(f"[serper] resolve_website query failed: {variant!r} -> {exc}")

    print(f"[serper] resolve_website for {facility_name!r}: {len(candidates)} candidate URLs")
    return candidates


def batch_discover(state, categories, cities, delay=1.0):
    """
    Run discover_facilities_in_area across all category x city combinations for a state.

    Args:
        state: State name or abbreviation.
        categories: List of facility categories (e.g. ["hospitals", "nursing homes"]).
        cities: List of city names.
        delay: Seconds to wait between discovery calls.

    Returns:
        Accumulated list of all facility dicts.
    """
    all_results = []
    total_combos = len(categories) * len(cities)
    completed = 0

    print(f"[serper] batch_discover: {total_combos} combos ({len(categories)} categories x {len(cities)} cities) for {state}")

    for category in categories:
        for city in cities:
            completed += 1
            print(f"[serper] [{completed}/{total_combos}] {category} in {city}, {state}")
            try:
                results = discover_facilities_in_area(category, city, state)
                all_results.extend(results)
                print(f"[serper] Running total: {len(all_results)} facilities")
            except Exception as exc:
                print(f"[serper] Error discovering {category} in {city}, {state}: {exc}")
            time.sleep(delay)

    print(f"[serper] batch_discover complete: {len(all_results)} total facilities for {state}")
    return all_results


# ---------------------------------------------------------------------------
# Quick self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("Serper Connector — Self-Test")
    print("=" * 60)

    # Test 1: Web search
    print("\n--- Test 1: Web search ---")
    web = search_web("hospitals in Houston Texas", num_results=5)
    print(f"  Organic results: {len(web.get('organic', []))}")

    # Test 2: Maps search
    print("\n--- Test 2: Maps search ---")
    maps = search_maps("hospitals", location="Houston, TX")
    print(f"  Places returned: {len(maps.get('places', []))}")

    # Test 3: Discover
    print("\n--- Test 3: Discover facilities ---")
    facilities = discover_facilities_in_area("hospitals", "Houston", "Texas", num_results=10)
    for f in facilities[:5]:
        print(f"  {f['name']} | {f['address']} | src={f['source_type']}")

    # Test 4: Resolve website
    print("\n--- Test 4: Resolve website ---")
    if facilities:
        first = facilities[0]
        candidates = resolve_website(first["name"], "Houston", "Texas")
        for c in candidates[:3]:
            print(f"  {c['domain']} — {c['title'][:60]}")

    print("\nDone.")
