"""
Provider type taxonomy and classification for the US Healthcare
Facility Discovery Platform.

Provides hierarchical facility taxonomy, specialty detection,
and name normalization utilities.
"""

import re
from typing import Dict, List, Optional, Tuple

# =============================================================================
# Hierarchical Facility Taxonomy
# =============================================================================

FACILITY_TAXONOMY: Dict[str, Dict[str, List[str]]] = {
    "Hospital": {
        "General acute care": [
            "general hospital", "acute care hospital", "community hospital",
            "regional hospital", "medical center",
        ],
        "Specialty hospital": [
            "specialty hospital", "long term acute care", "ltach",
            "surgical hospital",
        ],
        "Children's": [
            "children's hospital", "pediatric hospital", "kids hospital",
        ],
        "Rehabilitation": [
            "rehabilitation hospital", "rehab hospital", "inpatient rehab",
        ],
        "Psychiatric": [
            "psychiatric hospital", "behavioral health hospital",
            "mental health hospital", "psychiatric facility",
        ],
        "Critical access": [
            "critical access hospital", "cah", "rural hospital",
        ],
    },
    "Clinic": {
        "Primary care": [
            "primary care", "family medicine", "family practice",
            "general practice", "internal medicine clinic",
            "family health center",
        ],
        "Multispecialty": [
            "multispecialty", "multi-specialty", "multi specialty",
            "medical group", "physician group",
        ],
        "Single specialty": [
            "specialty clinic", "specialty practice", "specialty center",
        ],
        "Urgent care": [
            "urgent care", "walk-in clinic", "walk in clinic",
            "immediate care", "express care",
        ],
        "FQHC": [
            "federally qualified health center", "fqhc",
            "community health center", "chc",
        ],
    },
    "Ambulatory": {
        "ASC": [
            "ambulatory surgery center", "ambulatory surgical center",
            "asc", "outpatient surgery", "same day surgery",
            "surgery center",
        ],
        "Imaging center": [
            "imaging center", "radiology center", "mri center",
            "diagnostic imaging", "x-ray", "ct scan",
        ],
        "Infusion center": [
            "infusion center", "infusion therapy", "infusion clinic",
            "chemotherapy center",
        ],
        "Dialysis center": [
            "dialysis center", "dialysis clinic", "dialysis facility",
            "kidney center", "renal care",
        ],
    },
}

# =============================================================================
# Specialty Keywords
# =============================================================================

SPECIALTY_KEYWORDS: Dict[str, List[str]] = {
    "cardiology": [
        "cardiology", "cardiovascular", "heart", "cardiac",
        "cardiologist", "heart center",
    ],
    "oncology": [
        "oncology", "cancer", "tumor", "hematology", "oncologist",
        "cancer center", "cancer institute",
    ],
    "orthopedics": [
        "orthopedic", "orthopaedic", "bone", "joint", "spine",
        "sports medicine", "musculoskeletal",
    ],
    "neurology": [
        "neurology", "neurological", "neuro", "brain", "neurologist",
        "neuroscience",
    ],
    "pediatrics": [
        "pediatric", "paediatric", "children", "child", "kids",
        "pediatrician", "neonatal",
    ],
    "obstetrics_gynecology": [
        "obstetrics", "gynecology", "ob/gyn", "ob-gyn", "obgyn",
        "women's health", "maternity", "prenatal",
    ],
    "dermatology": [
        "dermatology", "skin", "dermatologist", "dermatologic",
    ],
    "gastroenterology": [
        "gastroenterology", "gi ", "digestive", "gastro",
        "gastroenterologist", "endoscopy",
    ],
    "pulmonology": [
        "pulmonology", "pulmonary", "lung", "respiratory",
        "pulmonologist",
    ],
    "urology": [
        "urology", "urological", "urologist", "kidney",
    ],
    "ophthalmology": [
        "ophthalmology", "eye", "vision", "retina", "ophthalmologist",
        "optometry", "optical",
    ],
    "ent": [
        "otolaryngology", "ent", "ear nose throat", "ear, nose",
        "otolaryngologist",
    ],
    "endocrinology": [
        "endocrinology", "diabetes", "thyroid", "endocrine",
        "endocrinologist",
    ],
    "rheumatology": [
        "rheumatology", "arthritis", "autoimmune", "rheumatologist",
    ],
    "nephrology": [
        "nephrology", "kidney", "renal", "nephrologist", "dialysis",
    ],
    "psychiatry": [
        "psychiatry", "psychiatric", "mental health", "behavioral health",
        "psychiatrist",
    ],
    "physical_therapy": [
        "physical therapy", "physiotherapy", "pt ", "rehabilitation",
        "physical therapist",
    ],
    "dental": [
        "dental", "dentist", "dentistry", "oral surgery", "orthodontic",
        "periodontic", "endodontic",
    ],
    "chiropractic": [
        "chiropractic", "chiropractor", "spinal adjustment",
    ],
    "radiology": [
        "radiology", "radiologist", "imaging", "mri", "ct scan",
        "x-ray", "ultrasound", "mammography",
    ],
    "surgery_general": [
        "general surgery", "surgeon", "surgical",
    ],
    "plastic_surgery": [
        "plastic surgery", "cosmetic surgery", "reconstructive",
        "plastic surgeon",
    ],
    "pain_management": [
        "pain management", "pain clinic", "pain medicine",
        "interventional pain",
    ],
    "allergy_immunology": [
        "allergy", "immunology", "allergist", "asthma",
    ],
    "infectious_disease": [
        "infectious disease", "infection", "hiv", "aids",
    ],
}

# =============================================================================
# Category Synonyms for Normalization
# =============================================================================

CATEGORY_SYNONYMS: Dict[str, List[str]] = {
    "hospital": [
        "hospital", "medical center", "healthcare center",
        "health center", "med ctr", "health system",
    ],
    "clinic": [
        "clinic", "practice", "group", "center", "associates",
        "physicians", "medical office",
    ],
    "urgent_care": [
        "urgent care", "walk-in", "walk in", "immediate care",
        "express care", "minuteclinic",
    ],
}

# =============================================================================
# Name Suffixes to Strip
# =============================================================================

NAME_SUFFIXES_TO_STRIP: List[str] = [
    "LLC", "L.L.C.", "PC", "P.C.", "PLLC", "P.L.L.C.",
    "Inc", "Inc.", "INC", "Ltd", "Ltd.", "LTD",
    "Corp", "Corp.", "CORP", "Co", "Co.", "PA", "P.A.",
    "DBA", "D.B.A.", "LP", "L.P.", "LLP", "L.L.P.",
    "MD", "M.D.", "DO", "D.O.", "DDS", "D.D.S.",
    "DMD", "D.M.D.", "DPM", "D.P.M.",
]

# =============================================================================
# Abbreviation Map
# =============================================================================

ABBREVIATION_MAP: Dict[str, str] = {
    "St.": "Saint",
    "St ": "Saint ",
    "Med Ctr": "Medical Center",
    "Med. Ctr.": "Medical Center",
    "Med Center": "Medical Center",
    "Hosp": "Hospital",
    "Hosp.": "Hospital",
    "Ctr": "Center",
    "Ctr.": "Center",
    "Ctr ": "Center ",
    "Cntr": "Center",
    "Dr": "Drive",
    "Dr.": "Drive",
    "Blvd": "Boulevard",
    "Blvd.": "Boulevard",
    "Ave": "Avenue",
    "Ave.": "Avenue",
    "Pkwy": "Parkway",
    "Pkwy.": "Parkway",
    "Hwy": "Highway",
    "Hwy.": "Highway",
    "Ln": "Lane",
    "Ln.": "Lane",
    "Rd": "Road",
    "Rd.": "Road",
    "Ste": "Suite",
    "Ste.": "Suite",
    "Fl": "Floor",
    "Fl.": "Floor",
    "Dept": "Department",
    "Dept.": "Department",
    "Svc": "Service",
    "Svcs": "Services",
    "Natl": "National",
    "Natl.": "National",
    "Intl": "International",
    "Rehab": "Rehabilitation",
    "Rehab.": "Rehabilitation",
    "Peds": "Pediatric",
    "Psych": "Psychiatric",
    "Surg": "Surgery",
    "Surg.": "Surgery",
    "Ortho": "Orthopedic",
    "Derm": "Dermatology",
    "Neuro": "Neurology",
    "Cardio": "Cardiology",
    "Onc": "Oncology",
    "GI": "Gastroenterology",
    "ENT": "Otolaryngology",
    "OB/GYN": "Obstetrics and Gynecology",
    "OB-GYN": "Obstetrics and Gynecology",
    "PT": "Physical Therapy",
}


# =============================================================================
# Classification Functions
# =============================================================================

def classify_facility_type(
    name: str,
    categories: Optional[List[str]] = None,
    description: Optional[str] = None,
) -> Tuple[str, str, float]:
    """
    Classify a facility into (type, subtype, confidence) using the
    hierarchical taxonomy.

    Args:
        name: Facility name.
        categories: Optional list of category labels from source data.
        description: Optional description text.

    Returns:
        Tuple of (facility_type, facility_subtype, confidence_score).
        If no match is found, returns ("Unknown", "Unknown", 0.0).
    """
    # Build a single text blob to search
    parts = [name.lower()]
    if categories:
        parts.extend(c.lower() for c in categories)
    if description:
        parts.append(description.lower())
    text = " ".join(parts)

    best_type = "Unknown"
    best_subtype = "Unknown"
    best_confidence = 0.0
    best_keyword_count = 0

    for ftype, subtypes in FACILITY_TAXONOMY.items():
        for subtype, keywords in subtypes.items():
            matched_keywords = 0
            for kw in keywords:
                if kw.lower() in text:
                    matched_keywords += 1

            if matched_keywords > 0:
                # Confidence based on fraction of keywords matched, weighted
                confidence = min(1.0, matched_keywords / max(len(keywords) * 0.4, 1))

                # Boost if the keyword appeared in the name specifically
                name_lower = name.lower()
                for kw in keywords:
                    if kw.lower() in name_lower:
                        confidence = min(1.0, confidence + 0.2)
                        break

                if matched_keywords > best_keyword_count or (
                    matched_keywords == best_keyword_count
                    and confidence > best_confidence
                ):
                    best_type = ftype
                    best_subtype = subtype
                    best_confidence = round(confidence, 2)
                    best_keyword_count = matched_keywords

    # Fallback: check category synonyms if no taxonomy match
    if best_type == "Unknown" and categories:
        for canonical, synonyms in CATEGORY_SYNONYMS.items():
            for cat in categories:
                cat_lower = cat.lower()
                for syn in synonyms:
                    if syn in cat_lower:
                        if canonical == "hospital":
                            best_type = "Hospital"
                            best_subtype = "General acute care"
                        elif canonical == "urgent_care":
                            best_type = "Clinic"
                            best_subtype = "Urgent care"
                        else:
                            best_type = "Clinic"
                            best_subtype = "Primary care"
                        best_confidence = 0.4
                        break
                if best_type != "Unknown":
                    break
            if best_type != "Unknown":
                break

    return best_type, best_subtype, best_confidence


def detect_specialties(text: str) -> List[str]:
    """
    Scan *text* for specialty keywords and return a deduplicated,
    sorted list of matched specialty tags.

    Args:
        text: Any text (facility name, description, categories, etc.)

    Returns:
        List of specialty tag strings, e.g. ["cardiology", "oncology"].
    """
    if not text:
        return []

    text_lower = text.lower()
    found = set()

    for specialty, keywords in SPECIALTY_KEYWORDS.items():
        for kw in keywords:
            # Use word boundary-ish matching: keyword must not be in the
            # middle of another word (simple heuristic)
            kw_lower = kw.lower()
            idx = text_lower.find(kw_lower)
            if idx != -1:
                # Check that it's not a substring of a longer word
                before_ok = idx == 0 or not text_lower[idx - 1].isalnum()
                end = idx + len(kw_lower)
                after_ok = end >= len(text_lower) or not text_lower[end].isalnum()
                if before_ok and after_ok:
                    found.add(specialty)
                    break  # no need to check more keywords for this specialty

    return sorted(found)


def normalize_facility_name(name: str) -> str:
    """
    Normalize a facility name for deduplication:
    1. Strip corporate suffixes (LLC, Inc, etc.)
    2. Expand common abbreviations
    3. Normalize whitespace and case
    4. Remove extraneous punctuation

    Args:
        name: Raw facility name.

    Returns:
        Lowercased, cleaned name string.
    """
    if not name:
        return ""

    cleaned = name.strip()

    # Strip corporate suffixes
    for suffix in NAME_SUFFIXES_TO_STRIP:
        # Match suffix at end of string, possibly preceded by comma or space
        pattern = r"[,\s]+\b" + re.escape(suffix) + r"\b\.?\s*$"
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    # Expand abbreviations (apply in order of longest first to avoid
    # partial replacements)
    sorted_abbrevs = sorted(ABBREVIATION_MAP.keys(), key=len, reverse=True)
    for abbrev in sorted_abbrevs:
        expansion = ABBREVIATION_MAP[abbrev]
        # Case-insensitive replacement but preserve word boundaries
        # Handle abbreviations with trailing period or space carefully
        escaped = re.escape(abbrev)
        pattern = r"\b" + escaped
        if not abbrev.endswith(" "):
            pattern += r"\b"
        try:
            cleaned = re.sub(pattern, expansion, cleaned, flags=re.IGNORECASE)
        except re.error:
            # If regex fails (e.g. edge cases), do simple replace
            cleaned = cleaned.replace(abbrev, expansion)

    # Remove extra punctuation (keep hyphens, apostrophes, ampersands)
    cleaned = re.sub(r"[^\w\s\-'&/]", "", cleaned)

    # Normalize whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Lowercase for consistent matching
    cleaned = cleaned.lower()

    return cleaned
