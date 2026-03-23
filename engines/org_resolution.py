"""
Organization resolution engine.

Clusters individual facility records into parent organizations by analyzing
website domains, name patterns, and known health system data. Assigns org_id
and detects website types (dedicated vs. location page vs. enterprise-only).
"""

import sys
import os
import re
import json
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_connection, update_facility, _insert_row


# =============================================================================
# Known US health systems with name patterns and domains
# =============================================================================

KNOWN_HEALTH_SYSTEMS = {
    "HCA Healthcare": {
        "patterns": [r"hca\b", r"hospital\s*corporation\s*of\s*america"],
        "domains": ["hcahealthcare.com"],
    },
    "CommonSpirit Health": {
        "patterns": [r"commonspirit", r"dignity\s*health", r"chi\s+health", r"catholic\s*health\s*initiatives"],
        "domains": ["commonspirit.org", "dignityhealth.org"],
    },
    "Ascension": {
        "patterns": [r"\bascension\b"],
        "domains": ["ascension.org"],
    },
    "Providence": {
        "patterns": [r"\bprovidence\b.*(?:health|medical|hospital)"],
        "domains": ["providence.org"],
    },
    "Trinity Health": {
        "patterns": [r"trinity\s*health"],
        "domains": ["trinity-health.org"],
    },
    "Kaiser Permanente": {
        "patterns": [r"kaiser\s*permanente", r"\bkaiser\b"],
        "domains": ["kaiserpermanente.org", "kp.org"],
    },
    "Advocate Health": {
        "patterns": [r"advocate\s*(aurora|health)", r"atrium\s*health"],
        "domains": ["advocatehealth.org", "atriumhealth.org"],
    },
    "Sutter Health": {
        "patterns": [r"sutter\s*health", r"\bsutter\b.*(?:medical|hospital)"],
        "domains": ["sutterhealth.org"],
    },
    "Mayo Clinic": {
        "patterns": [r"mayo\s*clinic"],
        "domains": ["mayoclinic.org"],
    },
    "Cleveland Clinic": {
        "patterns": [r"cleveland\s*clinic"],
        "domains": ["clevelandclinic.org"],
    },
    "Intermountain Health": {
        "patterns": [r"intermountain\s*(health|medical|healthcare)"],
        "domains": ["intermountainhealth.org", "intermountainhealthcare.org"],
    },
    "Tenet Healthcare": {
        "patterns": [r"tenet\s*health"],
        "domains": ["tenethealth.com"],
    },
    "Universal Health Services": {
        "patterns": [r"universal\s*health\s*services", r"\buhs\b"],
        "domains": ["uhsinc.com"],
    },
    "Community Health Systems": {
        "patterns": [r"community\s*health\s*systems", r"\bchs\b.*health"],
        "domains": ["chs.net"],
    },
    "Bon Secours Mercy Health": {
        "patterns": [r"bon\s*secours", r"mercy\s*health"],
        "domains": ["bsmhealth.org"],
    },
    "Banner Health": {
        "patterns": [r"banner\s*health", r"\bbanner\b.*(?:medical|hospital)"],
        "domains": ["bannerhealth.com"],
    },
    "Sanford Health": {
        "patterns": [r"sanford\s*health"],
        "domains": ["sanfordhealth.org"],
    },
    "AdventHealth": {
        "patterns": [r"adventhealth", r"advent\s*health", r"florida\s*hospital"],
        "domains": ["adventhealth.com"],
    },
    "Christus Health": {
        "patterns": [r"christus\s*health", r"\bchristus\b"],
        "domains": ["christushealth.org"],
    },
    "Spectrum Health": {
        "patterns": [r"spectrum\s*health", r"corewell\s*health"],
        "domains": ["spectrumhealth.org", "corewellhealth.org"],
    },
    "Geisinger": {
        "patterns": [r"\bgeisinger\b"],
        "domains": ["geisinger.org"],
    },
    "NYU Langone": {
        "patterns": [r"nyu\s*langone"],
        "domains": ["nyulangone.org"],
    },
    "Mass General Brigham": {
        "patterns": [r"mass\s*general\s*brigham", r"partners\s*healthcare",
                     r"massachusetts\s*general"],
        "domains": ["massgeneralbrigham.org"],
    },
    "UPMC": {
        "patterns": [r"\bupmc\b"],
        "domains": ["upmc.com"],
    },
    "Baylor Scott & White": {
        "patterns": [r"baylor\s*scott\s*(?:&|and)\s*white", r"\bbswhealth\b"],
        "domains": ["bswhealth.com"],
    },
    "Northwell Health": {
        "patterns": [r"northwell\s*health"],
        "domains": ["northwell.edu"],
    },
    "Ochsner Health": {
        "patterns": [r"ochsner\s*health", r"\bochsner\b"],
        "domains": ["ochsner.org"],
    },
    "Piedmont Healthcare": {
        "patterns": [r"piedmont\s*health"],
        "domains": ["piedmont.org"],
    },
    "WellSpan Health": {
        "patterns": [r"wellspan\s*health"],
        "domains": ["wellspan.org"],
    },
    "Memorial Hermann": {
        "patterns": [r"memorial\s*hermann"],
        "domains": ["memorialhermann.org"],
    },
    "SSM Health": {
        "patterns": [r"ssm\s*health"],
        "domains": ["ssmhealth.com"],
    },
}


# =============================================================================
# Clustering functions
# =============================================================================

def cluster_by_domain():
    """
    Group facilities by their website domain.

    Returns:
        Dict mapping domain -> list of location_ids.
    """
    conn = get_connection()
    rows = conn.execute(
        "SELECT location_id, website_domain FROM facilities "
        "WHERE website_domain IS NOT NULL AND website_domain != '' "
        "AND status != 'merged'"
    ).fetchall()

    clusters = defaultdict(list)
    for row in rows:
        domain = row["website_domain"].lower().strip()
        if domain:
            clusters[domain].append(row["location_id"])

    # Filter to clusters with 2+ locations
    multi = {d: ids for d, ids in clusters.items() if len(ids) >= 2}
    print(f"[OrgResolution] Domain clustering: {len(multi)} domains with 2+ locations "
          f"(total {sum(len(v) for v in multi.values())} facilities)")
    return multi


def cluster_by_name_prefix():
    """
    Group facilities by common name prefixes (first 3+ words).

    Returns:
        Dict mapping name prefix -> list of location_ids.
    """
    conn = get_connection()
    rows = conn.execute(
        "SELECT location_id, facility_name, normalized_name FROM facilities "
        "WHERE status != 'merged'"
    ).fetchall()

    clusters = defaultdict(list)
    for row in rows:
        name = (row["normalized_name"] or row["facility_name"] or "").lower().strip()
        words = name.split()

        # Try prefixes of 3, 2 words
        for prefix_len in [3, 2]:
            if len(words) >= prefix_len + 1:
                prefix = " ".join(words[:prefix_len])
                # Skip very generic prefixes
                generic = {"the", "a", "an", "st", "saint", "north", "south",
                           "east", "west", "new", "old", "greater", "central"}
                if prefix_len == 2 and any(w in generic for w in words[:prefix_len]):
                    continue
                clusters[prefix].append(row["location_id"])
                break

    # Filter to clusters with 2+ locations
    multi = {p: ids for p, ids in clusters.items() if len(ids) >= 2}
    print(f"[OrgResolution] Name prefix clustering: {len(multi)} prefixes with 2+ locations")
    return multi


def cluster_by_known_system():
    """
    Match facilities to known health systems by name patterns and domains.

    Returns:
        Dict mapping system_name -> list of location_ids.
    """
    conn = get_connection()
    rows = conn.execute(
        "SELECT location_id, facility_name, normalized_name, website_domain FROM facilities "
        "WHERE status != 'merged'"
    ).fetchall()

    clusters = defaultdict(list)

    for row in rows:
        name = (row["normalized_name"] or row["facility_name"] or "").lower()
        domain = (row["website_domain"] or "").lower()
        matched = False

        for system_name, info in KNOWN_HEALTH_SYSTEMS.items():
            # Check domain match
            if domain:
                for sys_domain in info.get("domains", []):
                    if domain == sys_domain or domain.endswith("." + sys_domain):
                        clusters[system_name].append(row["location_id"])
                        matched = True
                        break

            if matched:
                break

            # Check name pattern match
            for pattern in info.get("patterns", []):
                try:
                    if re.search(pattern, name, re.IGNORECASE):
                        clusters[system_name].append(row["location_id"])
                        matched = True
                        break
                except re.error:
                    pass

            if matched:
                break

    non_empty = {k: v for k, v in clusters.items() if v}
    print(f"[OrgResolution] Known system matching: {len(non_empty)} systems matched, "
          f"covering {sum(len(v) for v in non_empty.values())} facilities")
    return non_empty


# =============================================================================
# Website type detection
# =============================================================================

def detect_website_type(facility):
    """
    Classify the relationship between a facility and its website.

    Args:
        facility: Dict-like facility record with at minimum:
            website_url, website_domain, facility_name

    Returns:
        One of:
            "dedicated" - website appears to be for this specific location
            "location_page" - facility has a page on a larger org site
            "department_page" - facility is a department page on a hospital site
            "enterprise_only" - only the enterprise/parent site is known
            "none" - no website
    """
    url = facility.get("website_url", "") or ""
    domain = facility.get("website_domain", "") or ""
    name = (facility.get("facility_name", "") or "").lower()

    if not url and not domain:
        return "none"

    url_lower = url.lower()

    # Check for location page patterns
    location_patterns = [
        r"/locations?/",
        r"/find-a-location/",
        r"/our-locations/",
        r"/facilities/",
        r"/centers?/",
        r"/campus/",
        r"/sites?/",
    ]
    for pattern in location_patterns:
        if re.search(pattern, url_lower):
            return "location_page"

    # Check for department page patterns
    dept_patterns = [
        r"/departments?/",
        r"/services?/",
        r"/specialties?/",
        r"/programs?/",
        r"/clinics?/",
        r"/institutes?/",
    ]
    for pattern in dept_patterns:
        if re.search(pattern, url_lower):
            return "department_page"

    # Check if URL is just a root domain (enterprise-only)
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
        path = parsed.path.rstrip("/")
        if not path or path == "":
            # Just the root domain - could be dedicated or enterprise
            # Check if domain contains name-like words
            name_words = set(name.split())
            domain_parts = set(domain.replace(".", " ").replace("-", " ").split())
            overlap = name_words & domain_parts
            if len(overlap) >= 2 or (len(overlap) >= 1 and len(name_words) <= 3):
                return "dedicated"
            else:
                return "enterprise_only"
    except Exception:
        pass

    # Default: if URL has a specific path, likely dedicated
    return "dedicated"


# =============================================================================
# Organization resolution
# =============================================================================

def resolve_organizations(dry_run=True):
    """
    Run the full organization resolution pipeline:
    1. Cluster by known systems
    2. Cluster by domain
    3. Cluster by name prefix
    4. Create/update organization records
    5. Assign org_id to facilities
    6. Detect website types

    Args:
        dry_run: If True, report what would change without modifying the DB.

    Returns:
        Dict with resolution stats.
    """
    conn = get_connection()

    stats = {
        "known_system_matches": 0,
        "domain_clusters": 0,
        "name_prefix_clusters": 0,
        "organizations_created": 0,
        "facilities_assigned": 0,
        "website_types_detected": 0,
        "dry_run": dry_run,
    }

    # Phase 1: Known health systems
    print("[OrgResolution] Phase 1: Known health system matching...")
    known_clusters = cluster_by_known_system()
    stats["known_system_matches"] = len(known_clusters)

    for system_name, location_ids in known_clusters.items():
        system_info = KNOWN_HEALTH_SYSTEMS.get(system_name, {})
        domains = system_info.get("domains", [])
        root_domain = domains[0] if domains else ""

        if not dry_run:
            # Check if org already exists
            existing = conn.execute(
                "SELECT org_id FROM organizations WHERE official_name = ?",
                (system_name,)
            ).fetchone()

            if existing:
                org_id = existing["org_id"]
            else:
                org_data = {
                    "official_name": system_name,
                    "normalized_name": system_name.lower(),
                    "org_type": "health_system",
                    "website_root_domain": root_domain,
                    "location_count": len(location_ids),
                    "confidence_score": 0.95,
                }
                org_id = _insert_row("organizations", org_data, "org_id")
                stats["organizations_created"] += 1

            # Assign org_id to facilities
            for loc_id in location_ids:
                update_facility(loc_id, {"org_id": org_id})
                stats["facilities_assigned"] += 1
        else:
            print(f"  [DRY RUN] Would create org '{system_name}' with {len(location_ids)} locations")

    # Phase 2: Domain clustering
    print("[OrgResolution] Phase 2: Domain-based clustering...")
    domain_clusters = cluster_by_domain()
    stats["domain_clusters"] = len(domain_clusters)

    for domain, location_ids in domain_clusters.items():
        # Skip if already assigned to a known system
        if not dry_run:
            first_row = conn.execute(
                "SELECT org_id FROM facilities WHERE location_id = ?",
                (location_ids[0],)
            ).fetchone()
            if first_row and first_row["org_id"]:
                continue

            # Derive org name from domain
            org_name = domain.replace(".com", "").replace(".org", "").replace(".net", "")
            org_name = org_name.replace("-", " ").replace(".", " ").title()

            existing = conn.execute(
                "SELECT org_id FROM organizations WHERE website_root_domain = ?",
                (domain,)
            ).fetchone()

            if existing:
                org_id = existing["org_id"]
            else:
                org_data = {
                    "official_name": org_name,
                    "normalized_name": org_name.lower(),
                    "org_type": "inferred_domain",
                    "website_root_domain": domain,
                    "location_count": len(location_ids),
                    "confidence_score": 0.7,
                }
                org_id = _insert_row("organizations", org_data, "org_id")
                stats["organizations_created"] += 1

            for loc_id in location_ids:
                row = conn.execute(
                    "SELECT org_id FROM facilities WHERE location_id = ?",
                    (loc_id,)
                ).fetchone()
                if not (row and row["org_id"]):
                    update_facility(loc_id, {"org_id": org_id})
                    stats["facilities_assigned"] += 1

    # Phase 3: Name prefix clustering
    print("[OrgResolution] Phase 3: Name prefix clustering...")
    name_clusters = cluster_by_name_prefix()
    stats["name_prefix_clusters"] = len(name_clusters)

    for prefix, location_ids in name_clusters.items():
        if len(location_ids) < 3:
            continue  # Only create orgs for groups of 3+

        if not dry_run:
            # Skip if already assigned
            assigned_count = 0
            for loc_id in location_ids:
                row = conn.execute(
                    "SELECT org_id FROM facilities WHERE location_id = ?",
                    (loc_id,)
                ).fetchone()
                if row and row["org_id"]:
                    assigned_count += 1

            if assigned_count > len(location_ids) * 0.5:
                continue  # Most already assigned

            org_name = prefix.title()
            org_data = {
                "official_name": org_name,
                "normalized_name": prefix,
                "org_type": "inferred_name",
                "location_count": len(location_ids),
                "confidence_score": 0.5,
            }
            org_id = _insert_row("organizations", org_data, "org_id")
            stats["organizations_created"] += 1

            for loc_id in location_ids:
                row = conn.execute(
                    "SELECT org_id FROM facilities WHERE location_id = ?",
                    (loc_id,)
                ).fetchone()
                if not (row and row["org_id"]):
                    update_facility(loc_id, {"org_id": org_id})
                    stats["facilities_assigned"] += 1

    # Phase 4: Website type detection
    print("[OrgResolution] Phase 4: Website type detection...")
    rows = conn.execute(
        "SELECT location_id, facility_name, website_url, website_domain FROM facilities "
        "WHERE website_url IS NOT NULL AND website_url != '' AND status != 'merged'"
    ).fetchall()

    for row in rows:
        wtype = detect_website_type(dict(row))
        if not dry_run:
            update_facility(row["location_id"], {"website_type": wtype})
        stats["website_types_detected"] += 1

    print(f"\n[OrgResolution] Resolution {'(DRY RUN) ' if dry_run else ''}complete:")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    return stats


# =============================================================================
# Summary
# =============================================================================

def get_org_summary():
    """
    Return a summary of organization resolution state.

    Returns:
        Dict with org counts, unassigned facilities, and top orgs by location count.
    """
    conn = get_connection()

    total_orgs = conn.execute("SELECT COUNT(*) FROM organizations").fetchone()[0]
    total_facilities = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE status != 'merged'"
    ).fetchone()[0]
    assigned = conn.execute(
        "SELECT COUNT(*) FROM facilities WHERE org_id IS NOT NULL AND status != 'merged'"
    ).fetchone()[0]
    unassigned = total_facilities - assigned

    # Top orgs by location count
    top_orgs = conn.execute(
        "SELECT o.org_id, o.official_name, o.org_type, o.website_root_domain, "
        "COUNT(f.location_id) as actual_count "
        "FROM organizations o "
        "LEFT JOIN facilities f ON f.org_id = o.org_id AND f.status != 'merged' "
        "GROUP BY o.org_id ORDER BY actual_count DESC LIMIT 20"
    ).fetchall()

    top_list = []
    for row in top_orgs:
        top_list.append({
            "org_id": row["org_id"],
            "name": row["official_name"],
            "type": row["org_type"],
            "domain": row["website_root_domain"],
            "location_count": row["actual_count"],
        })

    # Org type breakdown
    type_rows = conn.execute(
        "SELECT org_type, COUNT(*) as cnt FROM organizations GROUP BY org_type ORDER BY cnt DESC"
    ).fetchall()
    by_type = {row["org_type"] or "unknown": row["cnt"] for row in type_rows}

    # Website type breakdown
    wtype_rows = conn.execute(
        "SELECT website_type, COUNT(*) as cnt FROM facilities "
        "WHERE website_type IS NOT NULL AND status != 'merged' "
        "GROUP BY website_type ORDER BY cnt DESC"
    ).fetchall()
    by_website_type = {row["website_type"]: row["cnt"] for row in wtype_rows}

    return {
        "total_organizations": total_orgs,
        "total_facilities": total_facilities,
        "facilities_assigned_to_org": assigned,
        "facilities_unassigned": unassigned,
        "assignment_rate": round(assigned / max(total_facilities, 1) * 100, 1),
        "top_organizations": top_list,
        "organizations_by_type": by_type,
        "website_type_breakdown": by_website_type,
    }


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    from database import init_db
    init_db()

    print("=" * 60)
    print("Organization Resolution Engine - Self Test")
    print("=" * 60)

    # Show known health systems
    print(f"\n--- Known health systems: {len(KNOWN_HEALTH_SYSTEMS)} ---")
    for name in sorted(KNOWN_HEALTH_SYSTEMS.keys()):
        info = KNOWN_HEALTH_SYSTEMS[name]
        print(f"  {name}: domains={info.get('domains', [])}")

    # Run clustering (dry run)
    print("\n--- Domain clusters ---")
    dom_clusters = cluster_by_domain()
    for domain, ids in list(dom_clusters.items())[:5]:
        print(f"  {domain}: {len(ids)} locations")

    print("\n--- Name prefix clusters ---")
    name_clusters = cluster_by_name_prefix()
    for prefix, ids in list(name_clusters.items())[:5]:
        print(f"  '{prefix}': {len(ids)} locations")

    print("\n--- Known system matches ---")
    sys_clusters = cluster_by_known_system()
    for sname, ids in list(sys_clusters.items())[:5]:
        print(f"  {sname}: {len(ids)} locations")

    # Dry run resolution
    print("\n--- Organization resolution (DRY RUN) ---")
    stats = resolve_organizations(dry_run=True)

    # Summary
    print("\n--- Organization Summary ---")
    summary = get_org_summary()
    for key, value in summary.items():
        if not isinstance(value, list):
            print(f"  {key}: {value}")

    print("\nDone.")
