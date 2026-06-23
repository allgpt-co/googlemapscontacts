"""
Entity Resolution & Deduplication Engine.

Detects and merges duplicate healthcare facility records using multi-signal
matching: name similarity, phone, address, domain, coordinates, and more.
"""

import sys
import os
import re
import time
import json
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility


# ---------------------------------------------------------------------------
# Text Normalization for Comparison
# ---------------------------------------------------------------------------

# Suffixes to strip for comparison
STRIP_SUFFIXES = [
    "llc", "l.l.c.", "inc", "inc.", "incorporated",
    "ltd", "ltd.", "limited",
    "corp", "corp.", "corporation",
    "pc", "p.c.", "pllc", "p.l.l.c.",
    "pa", "p.a.",
    "md", "m.d.", "do", "d.o.",
    "dds", "d.d.s.", "dmd", "d.m.d.",
    "llp", "l.l.p.", "lp", "l.p.",
    "co", "co.",
    "associates", "assoc",
    "group", "grp",
    "partners",
]

# Common abbreviation mappings for normalization
ABBREVIATION_MAP = {
    "st": "saint",
    "st.": "saint",
    "mt": "mount",
    "mt.": "mount",
    "ft": "fort",
    "ft.": "fort",
    "hosp": "hospital",
    "hosp.": "hospital",
    "med": "medical",
    "med.": "medical",
    "ctr": "center",
    "ctr.": "center",
    "cntr": "center",
    "dept": "department",
    "dept.": "department",
    "svc": "service",
    "svcs": "services",
    "hlth": "health",
    "univ": "university",
    "univ.": "university",
    "natl": "national",
    "natl.": "national",
    "intl": "international",
    "intl.": "international",
    "rehab": "rehabilitation",
    "phys": "physical",
    "ortho": "orthopedic",
    "peds": "pediatric",
    "psych": "psychiatric",
    "surg": "surgical",
    "comm": "community",
    "reg": "regional",
    "reg.": "regional",
    "mem": "memorial",
    "mem.": "memorial",
    "gen": "general",
    "gen.": "general",
    "fam": "family",
    "fam.": "family",
    "assoc": "associates",
    "assoc.": "associates",
    "dr": "drive",
    "dr.": "doctor",
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
    "ne": "northeast",
    "nw": "northwest",
    "se": "southeast",
    "sw": "southwest",
}


def normalize_for_comparison(name):
    """
    Normalize a facility name for deduplication comparison.

    Lowercases, strips punctuation, removes common suffixes, and expands
    abbreviations.

    Args:
        name: Raw facility name string.

    Returns:
        Normalized string for comparison.
    """
    if not name:
        return ""

    # Lowercase
    text = name.lower().strip()

    # Remove punctuation except spaces and apostrophes
    text = re.sub(r"[^\w\s']", " ", text)

    # Split into tokens
    tokens = text.split()

    # Remove suffix tokens
    cleaned_tokens = []
    for token in tokens:
        if token.lower() in STRIP_SUFFIXES:
            continue
        cleaned_tokens.append(token)

    # Expand abbreviations
    expanded_tokens = []
    for token in cleaned_tokens:
        expanded = ABBREVIATION_MAP.get(token, token)
        expanded_tokens.append(expanded)

    # Rejoin and normalize whitespace
    result = " ".join(expanded_tokens).strip()
    result = re.sub(r'\s+', ' ', result)

    return result


# ---------------------------------------------------------------------------
# String Similarity (Jaccard on word tokens)
# ---------------------------------------------------------------------------

def string_similarity(a, b):
    """
    Compute token-based Jaccard similarity between two strings.

    Args:
        a: First string.
        b: Second string.

    Returns:
        Float from 0.0 to 1.0. 1.0 means identical token sets.
    """
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0

    tokens_a = set(a.lower().split())
    tokens_b = set(b.lower().split())

    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0

    intersection = tokens_a & tokens_b
    union = tokens_a | tokens_b

    return len(intersection) / len(union)


# ---------------------------------------------------------------------------
# Duplicate Detection
# ---------------------------------------------------------------------------

def _normalize_phone_digits(phone):
    """Extract just digits from a phone number for comparison."""
    if not phone:
        return ""
    digits = re.sub(r'\D', '', str(phone))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def _normalize_address_for_compare(address):
    """Normalize an address for comparison."""
    if not address:
        return ""
    text = address.lower().strip()
    # Remove punctuation
    text = re.sub(r'[^\w\s]', ' ', text)
    # Normalize common abbreviations
    replacements = {
        " st ": " street ", " ave ": " avenue ", " blvd ": " boulevard ",
        " dr ": " drive ", " rd ": " road ", " ct ": " court ",
        " ln ": " lane ", " ste ": " suite ", " apt ": " apartment ",
        " hwy ": " highway ", " pkwy ": " parkway ",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return re.sub(r'\s+', ' ', text).strip()


def are_likely_duplicates(facility_a, facility_b):
    """
    Determine if two facilities are likely duplicates using multiple signals.

    Args:
        facility_a: Dict with facility fields.
        facility_b: Dict with facility fields.

    Returns:
        Tuple (is_duplicate: bool, confidence: float, reasons: list of str)
    """
    signals = []
    total_weight = 0.0

    # 1. Name similarity
    name_a = normalize_for_comparison(facility_a.get("facility_name", ""))
    name_b = normalize_for_comparison(facility_b.get("facility_name", ""))
    name_sim = string_similarity(name_a, name_b)

    if name_sim > 0.9:
        signals.append(("name_exact_match", 0.35))
    elif name_sim > 0.7:
        signals.append(("name_similar", 0.25))
    elif name_sim > 0.5:
        signals.append(("name_partial_match", 0.1))

    # 2. Same phone number (strong signal)
    phone_a = _normalize_phone_digits(facility_a.get("phone_primary", ""))
    phone_b = _normalize_phone_digits(facility_b.get("phone_primary", ""))
    if phone_a and phone_b and len(phone_a) >= 10 and phone_a == phone_b:
        signals.append(("same_phone", 0.3))

    # 3. Same address (strong signal)
    addr_a = _normalize_address_for_compare(facility_a.get("address_1", ""))
    addr_b = _normalize_address_for_compare(facility_b.get("address_1", ""))
    if addr_a and addr_b and len(addr_a) > 5:
        addr_sim = string_similarity(addr_a, addr_b)
        if addr_sim > 0.85:
            signals.append(("same_address", 0.3))
        elif addr_sim > 0.6:
            signals.append(("similar_address", 0.15))

    # 4. Same domain (strong signal)
    domain_a = (facility_a.get("website_domain", "") or "").lower().strip()
    domain_b = (facility_b.get("website_domain", "") or "").lower().strip()
    if domain_a and domain_b and domain_a == domain_b:
        signals.append(("same_domain", 0.25))

    # 5. Close coordinates (< 0.01 degrees, roughly 1km)
    lat_a = facility_a.get("lat")
    lng_a = facility_a.get("lng")
    lat_b = facility_b.get("lat")
    lng_b = facility_b.get("lng")

    if lat_a and lng_a and lat_b and lng_b:
        try:
            lat_diff = abs(float(lat_a) - float(lat_b))
            lng_diff = abs(float(lng_a) - float(lng_b))
            if lat_diff < 0.001 and lng_diff < 0.001:
                signals.append(("very_close_location", 0.2))
            elif lat_diff < 0.01 and lng_diff < 0.01:
                signals.append(("close_location", 0.1))
        except (ValueError, TypeError):
            pass

    # 6. Same city+state with similar name
    city_a = (facility_a.get("city", "") or "").lower().strip()
    city_b = (facility_b.get("city", "") or "").lower().strip()
    state_a = (facility_a.get("state", "") or "").upper().strip()
    state_b = (facility_b.get("state", "") or "").upper().strip()

    if city_a and city_b and state_a and state_b:
        if city_a == city_b and state_a == state_b and name_sim > 0.5:
            signals.append(("same_city_state_similar_name", 0.15))

    # 7. Same NPI
    npi_a = (facility_a.get("npi", "") or "").strip()
    npi_b = (facility_b.get("npi", "") or "").strip()
    if npi_a and npi_b and npi_a == npi_b:
        signals.append(("same_npi", 0.4))

    # 8. Same CMS ID
    cms_a = (facility_a.get("cms_id", "") or "").strip()
    cms_b = (facility_b.get("cms_id", "") or "").strip()
    if cms_a and cms_b and cms_a == cms_b:
        signals.append(("same_cms_id", 0.4))

    # Calculate total confidence
    for reason, weight in signals:
        total_weight += weight

    confidence = min(1.0, total_weight)
    reasons = [r for r, w in signals]

    # Determine if duplicate: need at least 0.5 combined signal strength
    is_duplicate = confidence >= 0.5

    return is_duplicate, round(confidence, 4), reasons


# ---------------------------------------------------------------------------
# Find Duplicates for a Single Facility
# ---------------------------------------------------------------------------

def find_duplicates_for_facility(location_id):
    """
    Find potential duplicates for a specific facility.

    Args:
        location_id: The facility's location_id.

    Returns:
        List of (other_location_id, confidence, reasons) sorted by confidence desc.
    """
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Load the target facility
        cursor.execute(
            "SELECT * FROM facilities WHERE location_id = ?",
            (location_id,)
        )
        row = cursor.fetchone()
        if not row:
            print(f"  [WARN] Facility {location_id} not found")
            return []

        columns = [desc[0] for desc in cursor.description]
        facility = dict(zip(columns, row))

        state = (facility.get("state", "") or "").upper()
        name = normalize_for_comparison(facility.get("facility_name", ""))
        name_prefix = name[:3] if len(name) >= 3 else name

        # Query potential candidates: same state, with some name overlap
        # We cast a relatively wide net and then score precisely
        candidates_query = (
            "SELECT * FROM facilities "
            "WHERE location_id != ? "
            "AND status != 'merged' "
            "AND state = ? "
        )
        params = [location_id, state]

        cursor.execute(candidates_query, params)
        candidate_rows = cursor.fetchall()

        duplicates = []

        for cand_row in candidate_rows:
            candidate = dict(zip(columns, cand_row))
            cand_name_norm = normalize_for_comparison(candidate.get("facility_name", ""))

            # Quick pre-filter: skip if names share no tokens at all
            name_tokens = set(name.split())
            cand_tokens = set(cand_name_norm.split())
            if name_tokens and cand_tokens and not (name_tokens & cand_tokens):
                # Check phone/domain as alternate match paths
                phone_match = (
                    _normalize_phone_digits(facility.get("phone_primary", ""))
                    and _normalize_phone_digits(facility.get("phone_primary", ""))
                    == _normalize_phone_digits(candidate.get("phone_primary", ""))
                )
                domain_match = (
                    facility.get("website_domain", "")
                    and facility.get("website_domain", "")
                    == candidate.get("website_domain", "")
                )
                if not phone_match and not domain_match:
                    continue

            is_dup, confidence, reasons = are_likely_duplicates(facility, candidate)

            if is_dup:
                duplicates.append((
                    candidate.get("location_id"),
                    confidence,
                    reasons,
                ))

        # Sort by confidence descending
        duplicates.sort(key=lambda x: x[1], reverse=True)

        return duplicates

    except Exception as e:
        print(f"[ERROR] Finding duplicates for {location_id}: {e}")
        traceback.print_exc()
        return []
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Merge Facilities
# ---------------------------------------------------------------------------

def merge_facilities(keep_id, remove_id):
    """
    Merge data from remove_id facility into keep_id facility.

    Only fills in missing fields from the removed record. Then marks
    the removed record with status='merged' and a reference to keep_id.

    Args:
        keep_id: Location ID of the record to keep.
        remove_id: Location ID of the record to merge and remove.

    Returns:
        True on success, False on failure.
    """
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Load both facilities
        cursor.execute("SELECT * FROM facilities WHERE location_id = ?", (keep_id,))
        keep_row = cursor.fetchone()
        if not keep_row:
            print(f"  [WARN] Keep facility {keep_id} not found")
            return False

        cursor.execute("SELECT * FROM facilities WHERE location_id = ?", (remove_id,))
        remove_row = cursor.fetchone()
        if not remove_row:
            print(f"  [WARN] Remove facility {remove_id} not found")
            return False

        columns = [desc[0] for desc in cursor.description]
        keep_fac = dict(zip(columns, keep_row))
        remove_fac = dict(zip(columns, remove_row))

        # Merge: fill missing fields in keep_fac from remove_fac
        merge_fields = [
            "phone_primary", "website_url", "website_domain",
            "address_1", "address_2", "city", "state", "zip",
            "lat", "lng", "npi", "cms_id", "facility_type",
            "patient_portal_url", "booking_url", "contact_email",
            "specialties", "website_cms", "scheduling_vendor",
        ]

        update_fields = {}
        for field in merge_fields:
            keep_val = keep_fac.get(field)
            remove_val = remove_fac.get(field)

            # Fill if keep is empty/None and remove has data
            if (not keep_val or str(keep_val).strip() == "") and remove_val:
                update_fields[field] = remove_val

        # Update the kept facility with merged data
        if update_fields:
            update_facility(keep_id, update_fields)

        # Update source_records to point to keep_id
        try:
            cursor.execute(
                "UPDATE source_records SET matched_location_id = ? WHERE matched_location_id = ?",
                (keep_id, remove_id)
            )
        except Exception:
            pass  # Table might not have this column

        # Mark the removed facility
        cursor.execute(
            "UPDATE facilities SET status = 'merged', merged_into_id = ? "
            "WHERE location_id = ?",
            (keep_id, remove_id)
        )

        conn.commit()
        print(f"  [MERGE] {remove_id} -> {keep_id} "
              f"(filled {len(update_fields)} fields)")
        return True

    except Exception as e:
        print(f"  [ERROR] Merging {remove_id} into {keep_id}: {e}")
        traceback.print_exc()
        conn.rollback()
        return False
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Full Deduplication Run
# ---------------------------------------------------------------------------

def run_deduplication(dry_run=True):
    """
    Run deduplication across all facilities.

    Groups by state for efficiency, finds duplicate clusters, and optionally
    merges them.

    Args:
        dry_run: If True, only report duplicates without merging.

    Returns:
        Dict stats: {total_checked, duplicate_pairs_found, merged, clusters,
                     by_state: {state: pairs_count}}
    """
    stats = {
        "total_checked": 0,
        "duplicate_pairs_found": 0,
        "merged": 0,
        "clusters": 0,
        "by_state": {},
        "errors": 0,
    }

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Get all states with facilities
        cursor.execute(
            "SELECT DISTINCT state FROM facilities WHERE status != 'merged' ORDER BY state"
        )
        states = [row[0] for row in cursor.fetchall() if row[0]]
    except Exception as e:
        print(f"[ERROR] Querying states: {e}")
        conn.close()
        return stats

    conn.close()

    print(f"[Dedup] Processing {len(states)} states (dry_run={dry_run})")

    for state_idx, state in enumerate(states):
        print(f"\n[Dedup] State {state} ({state_idx + 1}/{len(states)})")

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                "SELECT * FROM facilities WHERE state = ? AND status != 'merged'",
                (state,)
            )
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            facilities = [dict(zip(columns, row)) for row in rows]
        except Exception as e:
            print(f"  [ERROR] Loading facilities for {state}: {e}")
            stats["errors"] += 1
            conn.close()
            continue

        conn.close()

        state_pairs = 0
        n = len(facilities)
        stats["total_checked"] += n

        print(f"  {n} facilities in {state}")

        # Track which facilities are already part of a merge cluster
        merged_set = set()
        # Track clusters: list of sets of location_ids
        clusters = []

        # Compare all pairs within state
        for i in range(n):
            if facilities[i].get("location_id") in merged_set:
                continue

            current_cluster = None

            for j in range(i + 1, n):
                if facilities[j].get("location_id") in merged_set:
                    continue

                is_dup, confidence, reasons = are_likely_duplicates(
                    facilities[i], facilities[j]
                )

                if is_dup:
                    id_i = facilities[i].get("location_id")
                    id_j = facilities[j].get("location_id")

                    state_pairs += 1

                    if dry_run:
                        print(f"  [DUP] {facilities[i].get('facility_name', '')} "
                              f"<-> {facilities[j].get('facility_name', '')} "
                              f"(conf={confidence}, reasons={reasons})")
                    else:
                        # Decide which to keep: prefer one with more data
                        score_i = _data_richness_score(facilities[i])
                        score_j = _data_richness_score(facilities[j])

                        if score_i >= score_j:
                            keep_id, remove_id = id_i, id_j
                        else:
                            keep_id, remove_id = id_j, id_i

                        success = merge_facilities(keep_id, remove_id)
                        if success:
                            stats["merged"] += 1
                            merged_set.add(remove_id)
                        else:
                            stats["errors"] += 1

                    # Track cluster
                    if current_cluster is None:
                        current_cluster = {id_i, id_j}
                    else:
                        current_cluster.add(id_j)

            if current_cluster and len(current_cluster) > 1:
                clusters.append(current_cluster)

        stats["duplicate_pairs_found"] += state_pairs
        stats["clusters"] += len(clusters)
        stats["by_state"][state] = state_pairs

        if state_pairs > 0:
            print(f"  Found {state_pairs} duplicate pairs, "
                  f"{len(clusters)} clusters in {state}")

    print(f"\n[Dedup] Complete (dry_run={dry_run}):")
    print(f"  Total checked:  {stats['total_checked']}")
    print(f"  Duplicate pairs: {stats['duplicate_pairs_found']}")
    print(f"  Clusters:        {stats['clusters']}")
    print(f"  Merged:          {stats['merged']}")
    print(f"  Errors:          {stats['errors']}")

    return stats


def _data_richness_score(facility):
    """
    Score how much data a facility record has. Used to decide which
    record to keep in a merge.
    """
    score = 0
    fields_to_check = [
        "facility_name", "address_1", "city", "state", "zip",
        "phone_primary", "website_url", "npi", "cms_id",
        "lat", "lng", "facility_type", "patient_portal_url",
        "booking_url", "contact_email", "specialties",
    ]
    for field in fields_to_check:
        val = facility.get(field)
        if val and str(val).strip():
            score += 1
    return score


# ---------------------------------------------------------------------------
# Enhanced Deduplication (Phase A3 improvements)
# ---------------------------------------------------------------------------

def metaphone_encode(name):
    """Simple phonetic encoding for fuzzy name matching."""
    if not name:
        return ""
    name = normalize_for_comparison(name).upper()
    # Drop non-alpha
    name = re.sub(r'[^A-Z]', '', name)
    if not name:
        return ""
    result = []
    i = 0
    while i < len(name) and len(result) < 8:
        c = name[i]
        next_c = name[i + 1] if i + 1 < len(name) else ''
        prev_c = name[i - 1] if i > 0 else ''
        if c in 'AEIOU':
            if i == 0:
                result.append(c)
        elif c == 'B':
            if prev_c != 'M':
                result.append('B')
        elif c == 'C':
            if next_c in 'EIY':
                result.append('S')
            else:
                result.append('K')
        elif c == 'D':
            if next_c == 'G':
                pass
            else:
                result.append('T')
        elif c == 'F':
            result.append('F')
        elif c == 'G':
            if next_c in 'EIY':
                result.append('J')
            elif prev_c != 'G':
                result.append('K')
        elif c == 'H':
            if prev_c not in 'AEIOU' and next_c in 'AEIOU':
                result.append('H')
        elif c == 'J':
            result.append('J')
        elif c == 'K':
            if prev_c != 'C':
                result.append('K')
        elif c == 'L':
            result.append('L')
        elif c == 'M':
            result.append('M')
        elif c == 'N':
            result.append('N')
        elif c == 'P':
            if next_c == 'H':
                result.append('F')
                i += 1
            else:
                result.append('P')
        elif c == 'Q':
            result.append('K')
        elif c == 'R':
            result.append('R')
        elif c == 'S':
            if next_c == 'H':
                result.append('X')
                i += 1
            else:
                result.append('S')
        elif c == 'T':
            if next_c == 'H':
                result.append('0')
                i += 1
            else:
                result.append('T')
        elif c == 'V':
            result.append('F')
        elif c == 'W':
            if next_c in 'AEIOU':
                result.append('W')
        elif c == 'X':
            result.append('K')
            result.append('S')
        elif c == 'Y':
            if next_c in 'AEIOU':
                result.append('Y')
        elif c == 'Z':
            result.append('S')
        i += 1
    return ''.join(result)


def phonetic_similarity(name_a, name_b):
    """Compare two names using phonetic encoding."""
    code_a = metaphone_encode(name_a)
    code_b = metaphone_encode(name_b)
    if not code_a or not code_b:
        return 0.0
    if code_a == code_b:
        return 1.0
    # Character-level Jaccard
    set_a = set(enumerate(code_a))
    set_b = set(enumerate(code_b))
    intersection = len(set_a & set_b)
    union = len(set_a | set_b)
    return intersection / union if union > 0 else 0.0


def levenshtein_distance(s1, s2):
    """Standard Levenshtein edit distance."""
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        curr_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = prev_row[j + 1] + 1
            deletions = curr_row[j] + 1
            substitutions = prev_row[j] + (c1 != c2)
            curr_row.append(min(insertions, deletions, substitutions))
        prev_row = curr_row
    return prev_row[-1]


def levenshtein_similarity(s1, s2):
    """Levenshtein-based similarity score (0-1)."""
    if not s1 and not s2:
        return 1.0
    if not s1 or not s2:
        return 0.0
    max_len = max(len(s1), len(s2))
    if max_len == 0:
        return 1.0
    dist = levenshtein_distance(s1.lower(), s2.lower())
    return max(0.0, 1.0 - dist / max_len)


def enhanced_are_likely_duplicates(facility_a, facility_b):
    """
    Enhanced duplicate detection with phonetic matching, Levenshtein,
    and chain-aware logic.
    """
    name_a = facility_a.get("facility_name", "") or ""
    name_b = facility_b.get("facility_name", "") or ""

    # Automatic matches
    npi_a = facility_a.get("npi_ids", "") or facility_a.get("npi", "")
    npi_b = facility_b.get("npi_ids", "") or facility_b.get("npi", "")
    if npi_a and npi_b and str(npi_a) == str(npi_b):
        return True, 1.0, ["exact_npi_match"]

    cms_a = facility_a.get("cms_ids", "") or facility_a.get("cms_id", "")
    cms_b = facility_b.get("cms_ids", "") or facility_b.get("cms_id", "")
    if cms_a and cms_b and str(cms_a) == str(cms_b):
        return True, 1.0, ["exact_cms_match"]

    confidence = 0.0
    reasons = []

    # Name similarity (Jaccard)
    name_sim = string_similarity(
        normalize_for_comparison(name_a),
        normalize_for_comparison(name_b)
    )
    if name_sim > 0.7:
        confidence += 0.25
        reasons.append(f"name_similarity={name_sim:.2f}")

    # Phonetic similarity
    phon_sim = phonetic_similarity(name_a, name_b)
    if phon_sim > 0.7:
        confidence += 0.15
        reasons.append(f"phonetic_similarity={phon_sim:.2f}")

    # Levenshtein similarity
    lev_sim = levenshtein_similarity(
        normalize_for_comparison(name_a),
        normalize_for_comparison(name_b)
    )
    if lev_sim > 0.8:
        confidence += 0.15
        reasons.append(f"levenshtein_similarity={lev_sim:.2f}")

    # Phone match
    phone_a = _normalize_phone_digits(facility_a.get("phone_primary", ""))
    phone_b = _normalize_phone_digits(facility_b.get("phone_primary", ""))
    if phone_a and phone_b and phone_a == phone_b:
        confidence += 0.2
        reasons.append("same_phone")

    # Address match
    addr_a = _normalize_address_for_compare(facility_a.get("address_1", ""))
    addr_b = _normalize_address_for_compare(facility_b.get("address_1", ""))
    if addr_a and addr_b and addr_a == addr_b:
        confidence += 0.15
        reasons.append("same_address")

    # Domain match
    dom_a = facility_a.get("website_domain", "")
    dom_b = facility_b.get("website_domain", "")
    if dom_a and dom_b and dom_a == dom_b:
        confidence += 0.15
        reasons.append("same_domain")

    # Chain-aware: different orgs = reduce confidence
    org_a = facility_a.get("org_id")
    org_b = facility_b.get("org_id")
    if org_a and org_b and org_a != org_b:
        confidence -= 0.3
        reasons.append("different_orgs_penalty")

    confidence = max(0.0, min(1.0, confidence))
    is_dup = confidence >= 0.55
    return is_dup, confidence, reasons


def find_chain_siblings(location_id):
    """Find sibling locations of the same chain/brand (NOT duplicates)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM facilities WHERE location_id = ?", (location_id,))
    row = cursor.fetchone()
    if not row:
        return []
    facility = dict(row)

    domain = facility.get("website_domain", "")
    name = normalize_for_comparison(facility.get("facility_name", ""))
    city = facility.get("city", "")
    state = facility.get("state", "")

    siblings = []

    # Find by same domain, different address
    if domain:
        cursor.execute(
            "SELECT * FROM facilities WHERE website_domain = ? AND location_id != ? AND status != 'merged'",
            (domain, location_id)
        )
        for sib_row in cursor.fetchall():
            sib = dict(sib_row)
            sib_city = sib.get("city", "")
            sib_addr = sib.get("address_1", "")
            if sib_city != city or sib_addr != facility.get("address_1", ""):
                siblings.append({
                    "location_id": sib["location_id"],
                    "facility_name": sib.get("facility_name", ""),
                    "city": sib_city,
                    "state": sib.get("state", ""),
                    "confidence": 0.9,
                })

    return siblings


def run_enhanced_deduplication(dry_run=True, use_phonetic=True):
    """Enhanced deduplication with phonetic matching and review queue integration."""
    conn = get_connection()
    cursor = conn.cursor()

    stats = {
        "checked": 0,
        "duplicate_pairs": 0,
        "auto_merged": 0,
        "queued_for_review": 0,
        "chain_siblings_found": 0,
    }

    cursor.execute(
        "SELECT * FROM facilities WHERE status = 'active' ORDER BY state, city"
    )
    facilities = [dict(r) for r in cursor.fetchall()]

    print(f"[EnhancedDedup] Checking {len(facilities)} facilities...")

    # Group by state for efficiency
    from collections import defaultdict
    by_state = defaultdict(list)
    for f in facilities:
        by_state[f.get("state", "")].append(f)

    merged_ids = set()

    for state, state_facilities in by_state.items():
        if len(state_facilities) < 2:
            continue

        for i in range(len(state_facilities)):
            if state_facilities[i]["location_id"] in merged_ids:
                continue

            for j in range(i + 1, min(i + 50, len(state_facilities))):
                if state_facilities[j]["location_id"] in merged_ids:
                    continue

                stats["checked"] += 1
                is_dup, confidence, reasons = enhanced_are_likely_duplicates(
                    state_facilities[i], state_facilities[j]
                )

                if is_dup:
                    stats["duplicate_pairs"] += 1

                    if confidence >= 0.75 and not dry_run:
                        # Auto-merge high confidence
                        keep_id = state_facilities[i]["location_id"]
                        remove_id = state_facilities[j]["location_id"]
                        if _data_richness_score(state_facilities[j]) > _data_richness_score(state_facilities[i]):
                            keep_id, remove_id = remove_id, keep_id
                        merge_facilities(keep_id, remove_id)
                        merged_ids.add(remove_id)
                        stats["auto_merged"] += 1
                    elif 0.4 <= confidence < 0.75 and not dry_run:
                        # Queue for review
                        try:
                            from engines.review_queue import queue_for_review
                            import json
                            context = {
                                "facility_a": state_facilities[i]["location_id"],
                                "facility_b": state_facilities[j]["location_id"],
                                "confidence": confidence,
                                "reasons": reasons,
                            }
                            queue_for_review(
                                state_facilities[i]["location_id"],
                                "duplicate_suspected",
                                context=json.dumps(context),
                            )
                            stats["queued_for_review"] += 1
                        except Exception:
                            pass

    print(f"[EnhancedDedup] Complete: {stats}")
    return stats


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Entity Resolution & Deduplication Engine")
    print("=" * 50)

    # Demo: test normalization and similarity
    test_names = [
        "Mount Sinai Hospital, Inc.",
        "Mt. Sinai Hospital LLC",
        "MOUNT SINAI HOSP",
        "St. Joseph's Medical Center PC",
        "Saint Joseph's Medical Ctr",
        "Mayo Clinic - Rochester",
        "Mayo Clinic Rochester",
    ]

    print("\nNormalization examples:")
    for name in test_names:
        norm = normalize_for_comparison(name)
        print(f"  '{name}' -> '{norm}'")

    print("\nSimilarity comparisons:")
    pairs = [
        ("Mount Sinai Hospital, Inc.", "Mt. Sinai Hospital LLC"),
        ("St. Joseph's Medical Center PC", "Saint Joseph's Medical Ctr"),
        ("Mayo Clinic - Rochester", "Mayo Clinic Rochester"),
        ("Mount Sinai Hospital", "Cleveland Clinic"),
    ]

    for a, b in pairs:
        norm_a = normalize_for_comparison(a)
        norm_b = normalize_for_comparison(b)
        sim = string_similarity(norm_a, norm_b)
        print(f"  '{a}' vs '{b}' -> similarity={sim:.3f}")

    # Demo: duplicate detection
    print("\nDuplicate detection:")
    fac_a = {
        "facility_name": "Mount Sinai Hospital",
        "phone_primary": "(212) 241-6500",
        "address_1": "1 Gustave L. Levy Place",
        "city": "New York",
        "state": "NY",
        "website_domain": "mountsinai.org",
    }
    fac_b = {
        "facility_name": "Mt Sinai Hosp",
        "phone_primary": "2122416500",
        "address_1": "1 Gustave Levy Pl",
        "city": "New York",
        "state": "NY",
        "website_domain": "mountsinai.org",
    }
    fac_c = {
        "facility_name": "Cleveland Clinic",
        "phone_primary": "(216) 444-2200",
        "address_1": "9500 Euclid Avenue",
        "city": "Cleveland",
        "state": "OH",
        "website_domain": "clevelandclinic.org",
    }

    is_dup, conf, reasons = are_likely_duplicates(fac_a, fac_b)
    print(f"  Mt Sinai vs Mt Sinai: dup={is_dup}, conf={conf}, reasons={reasons}")

    is_dup, conf, reasons = are_likely_duplicates(fac_a, fac_c)
    print(f"  Mt Sinai vs Cleveland: dup={is_dup}, conf={conf}, reasons={reasons}")

    # To run full dedup:
    # stats = run_deduplication(dry_run=True)
    # print(stats)
