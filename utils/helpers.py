"""
Utility functions for the US Healthcare Facility Discovery Platform.

Includes phone/address normalization, domain extraction, rate limiting,
retry logic, and search query generation.
"""

import functools
import json
import re
import time
import threading
from typing import Any, Callable, Generator, List, Optional
from urllib.parse import urlparse


# =============================================================================
# Phone Normalization
# =============================================================================

def normalize_phone(phone: str) -> str:
    """
    Normalize a US phone number to E.164 format (+1XXXXXXXXXX).

    Handles common formats: (555) 123-4567, 555-123-4567, 5551234567,
    1-555-123-4567, +1 555 123 4567, etc.

    Args:
        phone: Raw phone number string.

    Returns:
        E.164 formatted string, or empty string if the input cannot
        be parsed as a valid US phone number.
    """
    if not phone:
        return ""

    # Strip everything except digits
    digits = re.sub(r"\D", "", phone)

    # Remove leading country code '1' if present
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    # Must be exactly 10 digits for a US number
    if len(digits) != 10:
        return ""

    return f"+1{digits}"


# =============================================================================
# Domain / URL Helpers
# =============================================================================

def normalize_domain(url: str) -> str:
    """
    Extract and normalize the root domain from a URL.
    Strips protocol, www prefix, trailing slashes, and paths.

    Args:
        url: Full URL or domain string.

    Returns:
        Lowercase root domain (e.g. "mayoclinic.org").
    """
    if not url:
        return ""

    url = url.strip()

    # Ensure there's a scheme so urlparse works correctly
    if not url.startswith(("http://", "https://", "//")):
        url = "https://" + url

    parsed = urlparse(url)
    domain = parsed.netloc or parsed.path.split("/")[0]

    # Strip port number
    domain = domain.split(":")[0]

    # Lowercase first, then strip www prefix
    domain = domain.lower()

    if domain.startswith("www."):
        domain = domain[4:]

    return domain.rstrip(".")


def extract_domain(url: str) -> str:
    """
    Extract the domain (host) from a URL, preserving subdomains.

    Args:
        url: Full URL string.

    Returns:
        Domain string, or empty string if parsing fails.
    """
    if not url:
        return ""

    url = url.strip()
    if not url.startswith(("http://", "https://", "//")):
        url = "https://" + url

    try:
        parsed = urlparse(url)
        host = parsed.netloc or parsed.path.split("/")[0]
        host = host.split(":")[0]  # strip port
        return host.lower()
    except Exception:
        return ""


# =============================================================================
# Address Normalization
# =============================================================================

_ADDRESS_ABBREVIATIONS = {
    r"\bSt\b\.?": "Street",
    r"\bAve\b\.?": "Avenue",
    r"\bBlvd\b\.?": "Boulevard",
    r"\bDr\b\.?": "Drive",
    r"\bLn\b\.?": "Lane",
    r"\bRd\b\.?": "Road",
    r"\bCt\b\.?": "Court",
    r"\bPl\b\.?": "Place",
    r"\bPkwy\b\.?": "Parkway",
    r"\bHwy\b\.?": "Highway",
    r"\bCir\b\.?": "Circle",
    r"\bSte\b\.?": "Suite",
    r"\bApt\b\.?": "Apartment",
    r"\bFl\b\.?": "Floor",
    r"\bN\b\.?": "North",
    r"\bS\b\.?": "South",
    r"\bE\b\.?": "East",
    r"\bW\b\.?": "West",
    r"\bNE\b\.?": "Northeast",
    r"\bNW\b\.?": "Northwest",
    r"\bSE\b\.?": "Southeast",
    r"\bSW\b\.?": "Southwest",
}


def normalize_address(address_string: str) -> str:
    """
    Standardize an address string by expanding abbreviations,
    normalizing whitespace, and capitalizing consistently.

    Args:
        address_string: Raw address text.

    Returns:
        Standardized address string.
    """
    if not address_string:
        return ""

    addr = address_string.strip()

    # Expand common abbreviations
    for pattern, expansion in _ADDRESS_ABBREVIATIONS.items():
        addr = re.sub(pattern, expansion, addr, flags=re.IGNORECASE)

    # Normalize whitespace
    addr = re.sub(r"\s+", " ", addr).strip()

    # Title-case the result, but keep state abbreviations uppercase
    # Split and handle each part
    parts = addr.split(",")
    normalized_parts = []
    for part in parts:
        part = part.strip()
        # If it looks like a state abbreviation (2 uppercase letters), keep it
        words = part.split()
        new_words = []
        for word in words:
            if re.match(r"^[A-Z]{2}$", word):
                new_words.append(word)
            elif re.match(r"^\d+(-\d+)?$", word):
                new_words.append(word)  # keep numbers as is
            else:
                new_words.append(word.title())
        normalized_parts.append(" ".join(new_words))

    return ", ".join(normalized_parts)


# =============================================================================
# Text Cleaning
# =============================================================================

def clean_text(text: str) -> str:
    """
    Strip and normalize whitespace in text.
    Collapses multiple spaces/newlines into single spaces.

    Args:
        text: Raw text string.

    Returns:
        Cleaned text, or empty string if input is falsy.
    """
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


# =============================================================================
# Safe JSON Loading
# =============================================================================

def safe_json_loads(text: str, default: Any = None) -> Any:
    """
    Safely parse a JSON string, returning *default* on failure.

    Args:
        text: JSON string to parse.
        default: Value to return if parsing fails.

    Returns:
        Parsed Python object, or *default*.
    """
    if not text:
        return default
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return default


# =============================================================================
# Retry Logic
# =============================================================================

def retry_request(func: Optional[Callable] = None, max_retries: int = 3, delay: float = 1.0):
    """
    Retry decorator/wrapper with exponential backoff.

    Can be used as a decorator with or without arguments:
        @retry_request
        def my_func(): ...

        @retry_request(max_retries=5, delay=2.0)
        def my_func(): ...

    Or as a direct wrapper:
        result = retry_request(some_callable, max_retries=3)()

    Args:
        func: The callable to wrap (when used as bare decorator).
        max_retries: Maximum number of retry attempts.
        delay: Initial delay in seconds (doubles each retry).

    Returns:
        Decorated function or decorator.
    """
    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay
            for attempt in range(max_retries + 1):
                try:
                    return fn(*args, **kwargs)
                except Exception as exc:
                    last_exception = exc
                    if attempt < max_retries:
                        time.sleep(current_delay)
                        current_delay *= 2  # exponential backoff
            raise last_exception
        return wrapper

    if func is not None:
        # Used as @retry_request (no parentheses)
        return decorator(func)
    # Used as @retry_request(...) (with parentheses)
    return decorator


# =============================================================================
# Rate Limiter
# =============================================================================

class RateLimiter:
    """
    Thread-safe rate limiter that enforces a minimum delay between calls.

    Usage:
        limiter = RateLimiter(min_delay=1.0)
        limiter.wait()   # blocks until enough time has passed
        make_api_call()
        limiter.wait()
        make_another_call()
    """

    def __init__(self, min_delay: float = 1.0):
        """
        Args:
            min_delay: Minimum seconds between successive calls.
        """
        self.min_delay = min_delay
        self._last_call: float = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        """Block until at least *min_delay* seconds have elapsed since
        the last call to wait()."""
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_call
            if elapsed < self.min_delay:
                time.sleep(self.min_delay - elapsed)
            self._last_call = time.monotonic()

    def reset(self) -> None:
        """Reset the timer so the next call proceeds immediately."""
        with self._lock:
            self._last_call = 0.0


# =============================================================================
# Search Query Generation
# =============================================================================

def generate_search_queries(state: str, city: str, category: str) -> List[str]:
    """
    Generate a list of Google search query strings for discovering
    healthcare facilities in a given location and category.

    Produces multiple query variants to maximize coverage:
    - Direct query: "{category} in {city}, {state}"
    - With "near me" phrasing: "{category} near {city} {state}"
    - Directory-style: "{category} {city} {state} directory"
    - Review-style: "best {category} in {city} {state}"
    - Map-style: "{category} locations {city} {state}"

    Args:
        state: Two-letter state abbreviation.
        city: City name.
        category: Healthcare category (e.g. "hospital", "urgent care").

    Returns:
        List of query strings (typically 5).
    """
    queries = [
        f"{category} in {city}, {state}",
        f"{category} near {city} {state}",
        f"{category} {city} {state} directory",
        f"best {category} in {city} {state}",
        f"{category} locations {city} {state}",
    ]
    return queries


# =============================================================================
# List Chunking
# =============================================================================

def chunk_list(lst: list, chunk_size: int) -> Generator[list, None, None]:
    """
    Split a list into chunks of at most *chunk_size* elements.

    Args:
        lst: The list to chunk.
        chunk_size: Maximum size of each chunk. Must be >= 1.

    Yields:
        Sublists of up to *chunk_size* elements.
    """
    if chunk_size < 1:
        raise ValueError("chunk_size must be >= 1")
    for i in range(0, len(lst), chunk_size):
        yield lst[i : i + chunk_size]
