"""
Data Normalization Engine.

Standardizes addresses, phone numbers, names, URLs, states, and ZIP codes
for consistent storage and deduplication.
"""

import sys
import os
import re
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility


# ---------------------------------------------------------------------------
# State Lookup Tables
# ---------------------------------------------------------------------------

STATE_ABBREV_TO_NAME = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
    "PR": "Puerto Rico", "VI": "Virgin Islands", "GU": "Guam",
    "AS": "American Samoa", "MP": "Northern Mariana Islands",
}

STATE_NAME_TO_ABBREV = {v.lower(): k for k, v in STATE_ABBREV_TO_NAME.items()}


# ---------------------------------------------------------------------------
# Address Normalization
# ---------------------------------------------------------------------------

# Street type abbreviation mappings (USPS standard)
STREET_TYPE_MAP = {
    "st": "Street",
    "st.": "Street",
    "str": "Street",
    "ave": "Avenue",
    "ave.": "Avenue",
    "av": "Avenue",
    "blvd": "Boulevard",
    "blvd.": "Boulevard",
    "dr": "Drive",
    "dr.": "Drive",
    "rd": "Road",
    "rd.": "Road",
    "ct": "Court",
    "ct.": "Court",
    "ln": "Lane",
    "ln.": "Lane",
    "ste": "Suite",
    "ste.": "Suite",
    "apt": "Apartment",
    "apt.": "Apartment",
    "pl": "Place",
    "pl.": "Place",
    "cir": "Circle",
    "cir.": "Circle",
    "pkwy": "Parkway",
    "pkwy.": "Parkway",
    "hwy": "Highway",
    "hwy.": "Highway",
    "trl": "Trail",
    "trl.": "Trail",
    "ter": "Terrace",
    "ter.": "Terrace",
    "way": "Way",
    "loop": "Loop",
    "xing": "Crossing",
    "sq": "Square",
    "sq.": "Square",
    "bldg": "Building",
    "bldg.": "Building",
    "fl": "Floor",
    "fl.": "Floor",
    "rm": "Room",
    "rm.": "Room",
    "dept": "Department",
    "dept.": "Department",
}

# Directional abbreviation mappings
DIRECTIONAL_MAP = {
    "n": "North",
    "n.": "North",
    "s": "South",
    "s.": "South",
    "e": "East",
    "e.": "East",
    "w": "West",
    "w.": "West",
    "ne": "Northeast",
    "ne.": "Northeast",
    "nw": "Northwest",
    "nw.": "Northwest",
    "se": "Southeast",
    "se.": "Southeast",
    "sw": "Southwest",
    "sw.": "Southwest",
}


def normalize_address(address_str):
    """
    Standardize a US street address.

    Expands abbreviations (St->Street, Ave->Avenue, etc.), standardizes
    directionals, and applies title case.

    Args:
        address_str: Raw address string.

    Returns:
        Normalized address string.
    """
    if not address_str:
        return ""

    address = address_str.strip()

    # Split into tokens, preserving numbers and #
    tokens = address.split()
    normalized_tokens = []

    for i, token in enumerate(tokens):
        token_lower = token.lower().rstrip(",")
        original_had_comma = token.endswith(",")

        # Check if it's a directional (typically at start or end of address)
        if token_lower in DIRECTIONAL_MAP:
            # Only expand directionals if they look positional
            # (first/second token, or after a comma, or at end)
            if i <= 1 or i >= len(tokens) - 2 or (i > 0 and tokens[i - 1].endswith(",")):
                replacement = DIRECTIONAL_MAP[token_lower]
            else:
                replacement = token
        # Check if it's a street type abbreviation
        elif token_lower in STREET_TYPE_MAP:
            replacement = STREET_TYPE_MAP[token_lower]
        else:
            # Title case, but preserve all-uppercase numbers and # symbols
            if token.isdigit() or token.startswith("#"):
                replacement = token
            else:
                replacement = token.title()

        if original_had_comma:
            replacement = replacement + ","

        normalized_tokens.append(replacement)

    result = " ".join(normalized_tokens)

    # Clean up multiple spaces
    result = re.sub(r'\s+', ' ', result).strip()

    return result


# ---------------------------------------------------------------------------
# Phone Number Normalization
# ---------------------------------------------------------------------------

def normalize_phone_number(phone):
    """
    Normalize a US phone number.

    Strips non-digits, validates length, and formats as (XXX) XXX-XXXX.
    Also provides E.164 format (+1XXXXXXXXXX).

    Args:
        phone: Raw phone string.

    Returns:
        Normalized phone string in (XXX) XXX-XXXX format, or None if invalid.
    """
    if not phone:
        return None

    # Strip everything except digits
    digits = re.sub(r'\D', '', str(phone))

    # Handle 11-digit with leading 1
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    # Must be exactly 10 digits for a valid US number
    if len(digits) != 10:
        return None

    # Validate area code (first digit can't be 0 or 1)
    if digits[0] in ("0", "1"):
        return None

    # Format: (XXX) XXX-XXXX
    formatted = f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"

    return formatted


def normalize_phone_e164(phone):
    """
    Normalize a US phone to E.164 format: +1XXXXXXXXXX.

    Args:
        phone: Raw phone string.

    Returns:
        E.164 formatted string or None if invalid.
    """
    if not phone:
        return None

    digits = re.sub(r'\D', '', str(phone))

    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    if len(digits) != 10:
        return None

    if digits[0] in ("0", "1"):
        return None

    return f"+1{digits}"


# ---------------------------------------------------------------------------
# Name Normalization
# ---------------------------------------------------------------------------

# Suffixes to strip
NAME_SUFFIXES = [
    "llc", "l.l.c.", "pc", "p.c.", "pllc", "p.l.l.c.",
    "inc", "inc.", "incorporated",
    "ltd", "ltd.", "limited",
    "corp", "corp.", "corporation",
    "pa", "p.a.",
    "md", "m.d.", "do", "d.o.",
    "dds", "d.d.s.", "dmd", "d.m.d.",
    "llp", "l.l.p.", "lp", "l.p.",
    "co", "co.",
]

# Abbreviation expansions for facility names
NAME_ABBREVIATIONS = {
    "st.": "Saint",
    "st": "Saint",
    "hosp": "Hospital",
    "hosp.": "Hospital",
    "med": "Medical",
    "med.": "Medical",
    "ctr": "Center",
    "ctr.": "Center",
    "cntr": "Center",
    "dept": "Department",
    "dept.": "Department",
    "svc": "Service",
    "svcs": "Services",
    "hlth": "Health",
    "univ": "University",
    "univ.": "University",
    "natl": "National",
    "natl.": "National",
    "intl": "International",
    "intl.": "International",
    "rehab": "Rehabilitation",
    "phys": "Physical",
    "ortho": "Orthopedic",
    "peds": "Pediatric",
    "psych": "Psychiatric",
    "surg": "Surgical",
    "comm": "Community",
    "reg": "Regional",
    "reg.": "Regional",
    "mem": "Memorial",
    "mem.": "Memorial",
    "gen": "General",
    "gen.": "General",
    "fam": "Family",
    "fam.": "Family",
    "assoc": "Associates",
    "assoc.": "Associates",
    "grp": "Group",
    "mt": "Mount",
    "mt.": "Mount",
    "ft": "Fort",
    "ft.": "Fort",
}


def normalize_name(name):
    """
    Normalize a healthcare facility name.

    Strips legal suffixes, expands common abbreviations, and applies title case.

    Args:
        name: Raw facility name string.

    Returns:
        Normalized facility name.
    """
    if not name:
        return ""

    text = name.strip()

    # Remove content in parentheses at end (often DBA or legal info)
    text = re.sub(r'\s*\([^)]*\)\s*$', '', text)

    # Split into tokens
    tokens = text.split()

    # Strip suffix tokens from the end
    while tokens:
        last = tokens[-1].lower().rstrip(",.")
        if last in NAME_SUFFIXES:
            tokens.pop()
        else:
            break

    # Also strip leading/trailing punctuation artifacts
    if tokens and tokens[-1] in (",", "-", "/"):
        tokens.pop()

    # Expand abbreviations
    expanded = []
    for token in tokens:
        token_lower = token.lower().rstrip(",")
        had_comma = token.endswith(",")

        if token_lower in NAME_ABBREVIATIONS:
            replacement = NAME_ABBREVIATIONS[token_lower]
        elif token.isupper() and len(token) > 2:
            # Likely an acronym or all-caps name -- title case it
            replacement = token.title()
        else:
            replacement = token

        if had_comma:
            replacement += ","

        expanded.append(replacement)

    result = " ".join(expanded)

    # Title case (handles mixed cases)
    # But preserve intentional uppercase for short words that might be acronyms
    words = result.split()
    title_cased = []
    for word in words:
        if len(word) <= 3 and word.isupper():
            title_cased.append(word)  # Preserve short acronyms
        else:
            title_cased.append(word[0].upper() + word[1:] if word else word)
    result = " ".join(title_cased)

    # Clean up whitespace
    result = re.sub(r'\s+', ' ', result).strip()

    return result


# ---------------------------------------------------------------------------
# URL Normalization
# ---------------------------------------------------------------------------

def normalize_url(url):
    """
    Normalize a URL for consistent storage.

    Adds https:// if missing, removes trailing slash, removes www. prefix,
    and lowercases the domain portion.

    Args:
        url: Raw URL string.

    Returns:
        Normalized URL string.
    """
    if not url:
        return ""

    url = url.strip()

    # Add scheme if missing
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    # Parse into components
    # Simple manual parsing to avoid importing urlparse here
    if url.startswith("https://"):
        scheme = "https"
        rest = url[8:]
    elif url.startswith("http://"):
        scheme = "https"  # Upgrade to https
        rest = url[7:]
    else:
        scheme = "https"
        rest = url

    # Split domain from path
    if "/" in rest:
        domain_part = rest[:rest.index("/")]
        path_part = rest[rest.index("/"):]
    else:
        domain_part = rest
        path_part = ""

    # Lowercase the domain
    domain_part = domain_part.lower()

    # Remove www. prefix
    if domain_part.startswith("www."):
        domain_part = domain_part[4:]

    # Remove trailing slash from path
    if path_part.endswith("/") and len(path_part) > 1:
        path_part = path_part.rstrip("/")
    elif path_part == "/":
        path_part = ""

    normalized = f"{scheme}://{domain_part}{path_part}"

    return normalized


# ---------------------------------------------------------------------------
# State Normalization
# ---------------------------------------------------------------------------

def normalize_state(state_input):
    """
    Normalize a state name or abbreviation to a two-letter code.

    Handles both full names ("California") and abbreviations ("CA", "ca").

    Args:
        state_input: State name or abbreviation.

    Returns:
        Two-letter uppercase state code, or the input stripped if unrecognized.
    """
    if not state_input:
        return ""

    text = state_input.strip()

    # Check if it's already a two-letter abbreviation
    if len(text) == 2:
        upper = text.upper()
        if upper in STATE_ABBREV_TO_NAME:
            return upper

    # Check if it's a full state name
    lower = text.lower()
    if lower in STATE_NAME_TO_ABBREV:
        return STATE_NAME_TO_ABBREV[lower]

    # Try partial matching (strip extra whitespace and common suffixes)
    cleaned = re.sub(r'\s+', ' ', lower).strip()
    if cleaned in STATE_NAME_TO_ABBREV:
        return STATE_NAME_TO_ABBREV[cleaned]

    # Return uppercase of what we have as a fallback
    return text.upper()[:2]


# ---------------------------------------------------------------------------
# ZIP Code Normalization
# ---------------------------------------------------------------------------

def normalize_zip(zip_code):
    """
    Normalize a ZIP code to a 5-digit string.

    Handles ZIP+4 format and extracts just the first 5 digits.

    Args:
        zip_code: Raw ZIP code string or number.

    Returns:
        5-digit ZIP string, or empty string if invalid.
    """
    if not zip_code:
        return ""

    text = str(zip_code).strip()

    # Extract digits
    digits = re.sub(r'\D', '', text)

    if len(digits) >= 5:
        return digits[:5]
    elif len(digits) > 0:
        # Pad with leading zeros (some eastern ZIPs start with 0)
        return digits.zfill(5)
    else:
        return ""


# ---------------------------------------------------------------------------
# Normalize All Facilities
# ---------------------------------------------------------------------------

def normalize_all_facilities():
    """
    Apply all normalization functions to every facility in the database.

    Returns:
        Dict stats: {total_processed, addresses_normalized, phones_normalized,
                     names_normalized, urls_normalized, states_normalized,
                     zips_normalized, errors}
    """
    stats = {
        "total_processed": 0,
        "addresses_normalized": 0,
        "phones_normalized": 0,
        "names_normalized": 0,
        "urls_normalized": 0,
        "states_normalized": 0,
        "zips_normalized": 0,
        "errors": 0,
    }

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "SELECT location_id, facility_name, address_1, phone_primary, "
            "website_url, state, zip FROM facilities WHERE status != 'merged'"
        )
        rows = cursor.fetchall()
    except Exception as e:
        print(f"[ERROR] Loading facilities: {e}")
        conn.close()
        return stats

    total = len(rows)

    print(f"[Normalization] Processing {total} facilities")

    for i, row in enumerate(rows):
        if (i + 1) % 1000 == 0:
            print(f"  Progress: {i + 1}/{total}")

        facility = dict(row)
        location_id = facility["location_id"]
        update_fields = {}

        try:
            # Helper to safely get a string value from facility dict
            def _str(key):
                v = facility.get(key, "")
                if v is None:
                    return ""
                if isinstance(v, (dict, list)):
                    return str(v)
                return str(v)

            # Normalize name
            raw_name = _str("facility_name")
            if raw_name:
                norm_name = normalize_name(raw_name)
                if norm_name != raw_name:
                    update_fields["facility_name"] = norm_name
                    stats["names_normalized"] += 1

            # Normalize address
            raw_addr = _str("address_1")
            if raw_addr:
                norm_addr = normalize_address(raw_addr)
                if norm_addr != raw_addr:
                    update_fields["address_1"] = norm_addr
                    stats["addresses_normalized"] += 1

            # Normalize phone
            raw_phone = _str("phone_primary")
            if raw_phone:
                norm_phone = normalize_phone_number(raw_phone)
                if norm_phone and norm_phone != raw_phone:
                    update_fields["phone_primary"] = norm_phone
                    stats["phones_normalized"] += 1

            # Normalize URL
            raw_url = _str("website_url")
            if raw_url:
                norm_url = normalize_url(raw_url)
                if norm_url != raw_url:
                    update_fields["website_url"] = norm_url
                    stats["urls_normalized"] += 1

            # Normalize state
            raw_state = _str("state")
            if raw_state:
                norm_state = normalize_state(raw_state)
                if norm_state and norm_state != raw_state:
                    update_fields["state"] = norm_state
                    stats["states_normalized"] += 1

            # Normalize ZIP
            raw_zip = _str("zip")
            if raw_zip:
                norm_zip = normalize_zip(raw_zip)
                if norm_zip and norm_zip != raw_zip:
                    update_fields["zip"] = norm_zip
                    stats["zips_normalized"] += 1

            # Apply updates
            if update_fields:
                update_facility(location_id, update_fields)

            stats["total_processed"] += 1

        except Exception as e:
            print(f"  [ERROR] Normalizing {location_id}: {e}")
            stats["errors"] += 1

    print(f"\n[Normalization] Complete:")
    print(f"  Processed:  {stats['total_processed']}")
    print(f"  Names:      {stats['names_normalized']}")
    print(f"  Addresses:  {stats['addresses_normalized']}")
    print(f"  Phones:     {stats['phones_normalized']}")
    print(f"  URLs:       {stats['urls_normalized']}")
    print(f"  States:     {stats['states_normalized']}")
    print(f"  ZIPs:       {stats['zips_normalized']}")
    print(f"  Errors:     {stats['errors']}")

    return stats


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Data Normalization Engine")
    print("=" * 50)

    # Demo: address normalization
    test_addresses = [
        "123 n main st, ste 200",
        "456 S Oak Ave.",
        "789 w elm blvd, apt 3b",
        "1000 NE Washington Hwy",
        "555 e 42nd st, fl 5",
    ]
    print("\nAddress normalization:")
    for addr in test_addresses:
        print(f"  '{addr}' -> '{normalize_address(addr)}'")

    # Demo: phone normalization
    test_phones = [
        "(212) 555-1234",
        "212.555.1234",
        "1-212-555-1234",
        "+12125551234",
        "2125551234",
        "555-1234",       # Invalid (7 digits)
        "0125551234",     # Invalid (area code starts with 0)
    ]
    print("\nPhone normalization:")
    for phone in test_phones:
        norm = normalize_phone_number(phone)
        e164 = normalize_phone_e164(phone)
        print(f"  '{phone}' -> display='{norm}', e164='{e164}'")

    # Demo: name normalization
    test_names = [
        "MOUNT SINAI HOSPITAL INC.",
        "st. joseph's med ctr, llc",
        "ABC ORTHOPEDIC ASSOC PA",
        "regional mem hosp (DBA: City Health)",
        "FAMILY MED GRP PLLC",
    ]
    print("\nName normalization:")
    for name in test_names:
        print(f"  '{name}' -> '{normalize_name(name)}'")

    # Demo: URL normalization
    test_urls = [
        "http://www.example.com/",
        "www.hospital.org/about/",
        "HTTP://WWW.CLINIC.COM/Services",
        "https://health.org",
        "hospital.com",
    ]
    print("\nURL normalization:")
    for url in test_urls:
        print(f"  '{url}' -> '{normalize_url(url)}'")

    # Demo: state normalization
    test_states = [
        "California", "ca", "NY", "new york", "TX", "illinois", "DC",
    ]
    print("\nState normalization:")
    for state in test_states:
        print(f"  '{state}' -> '{normalize_state(state)}'")

    # Demo: ZIP normalization
    test_zips = [
        "10001", "10001-1234", "06510", "900123456", "123",
    ]
    print("\nZIP normalization:")
    for z in test_zips:
        print(f"  '{z}' -> '{normalize_zip(z)}'")
