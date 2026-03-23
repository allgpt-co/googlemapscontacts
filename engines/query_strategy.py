"""Query strategy engine with synonym expansion and long-tail generation."""
import sys, os, re, itertools
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CATEGORY_SYNONYMS = {
    "hospital": ["hospital", "medical center", "healthcare center", "health center"],
    "clinic": ["clinic", "medical clinic", "practice", "medical office", "health clinic"],
    "urgent_care": ["urgent care", "walk-in clinic", "immediate care", "express care"],
    "primary_care": ["primary care", "family medicine", "family practice", "internal medicine"],
    "dental": ["dental", "dentist", "dental clinic", "dental office", "oral health"],
    "cardiology": ["cardiology", "heart center", "cardiac care", "cardiovascular"],
    "oncology": ["oncology", "cancer center", "cancer treatment", "cancer clinic"],
    "orthopedic": ["orthopedic", "bone and joint", "sports medicine", "joint center"],
    "pediatric": ["pediatric", "children's", "pediatrics", "child health"],
    "ob_gyn": ["OB/GYN", "obstetrics", "gynecology", "women's health", "maternity"],
    "ophthalmology": ["ophthalmology", "eye clinic", "eye doctor", "eye center"],
    "dermatology": ["dermatology", "skin clinic", "dermatologist"],
    "psychiatry": ["psychiatry", "behavioral health", "mental health", "counseling"],
    "physical_therapy": ["physical therapy", "rehabilitation", "rehab center", "PT clinic"],
    "surgery_center": ["surgery center", "ambulatory surgery", "outpatient surgery", "ASC"],
    "imaging": ["imaging center", "radiology", "MRI center", "diagnostic imaging"],
    "dialysis": ["dialysis", "kidney care", "renal care", "dialysis center"],
    "nursing_home": ["nursing home", "skilled nursing", "long term care", "SNF"],
    "home_health": ["home health", "home care", "visiting nurse"],
    "hospice": ["hospice", "palliative care", "end of life care"],
    "chiropractic": ["chiropractor", "chiropractic", "spine center"],
    "community_health": ["community health center", "FQHC", "public health clinic", "free clinic"],
    "laboratory": ["laboratory", "clinical lab", "diagnostic lab", "pathology lab"],
    "pharmacy": ["pharmacy", "drugstore", "compounding pharmacy"],
}

GEO_MODIFIERS = [
    "{category} in {city}, {state}",
    "{category} near {city}, {state}",
    "{category} {city} {state}",
]

def expand_query(category, city, state, zip_code=None):
    synonyms = CATEGORY_SYNONYMS.get(category, [category])
    queries = set()
    for syn in synonyms:
        for tmpl in GEO_MODIFIERS:
            q = tmpl.format(category=syn, city=city, state=state)
            queries.add(q)
        if zip_code:
            queries.add(f"{syn} {zip_code}")
    return list(queries)

def generate_long_tail_queries(category, city, state):
    synonyms = CATEGORY_SYNONYMS.get(category, [category])
    syn = synonyms[0]
    return [
        f"{syn} accepting new patients {city} {state}",
        f"{syn} open weekends {city}",
        f"24 hour {syn} near {city} {state}",
        f"{syn} with telehealth {city}",
        f"affordable {syn} in {city}",
        f"best rated {syn} {city} {state}",
    ]

def score_query_quality(query, results_count, unique_facilities):
    if results_count == 0:
        return 0.0
    uniqueness = unique_facilities / results_count if results_count else 0
    volume = min(results_count / 20, 1.0)
    specificity = min(len(query.split()) / 6, 1.0)
    return round((volume * 0.4 + uniqueness * 0.4 + specificity * 0.2), 3)

def generate_full_query_plan(states, categories, include_long_tail=True):
    from engines.geo_discovery import MAJOR_CITIES
    plan = []
    seen = set()
    for state in states:
        cities = MAJOR_CITIES.get(state.upper(), [state])
        for city in cities:
            for cat in categories:
                queries = expand_query(cat, city, state)
                if include_long_tail:
                    queries += generate_long_tail_queries(cat, city, state)
                for q in queries:
                    if q not in seen:
                        seen.add(q)
                        plan.append({"query": q, "state": state, "city": city,
                                     "category": cat, "variant_type": "synonym"})
    return plan

def get_query_stats():
    plan = generate_full_query_plan(["CA"], list(CATEGORY_SYNONYMS.keys())[:5])
    return {"total_queries": len(plan), "categories": len(CATEGORY_SYNONYMS),
            "synonyms_total": sum(len(v) for v in CATEGORY_SYNONYMS.values())}

if __name__ == "__main__":
    queries = expand_query("cardiology", "Houston", "TX")
    print(f"Expanded queries for cardiology in Houston TX: {len(queries)}")
    for q in queries[:5]:
        print(f"  {q}")
    lt = generate_long_tail_queries("hospital", "Dallas", "TX")
    print(f"\nLong-tail for hospital Dallas TX: {len(lt)}")
    for q in lt:
        print(f"  {q}")
    print(f"\nQuery stats: {get_query_stats()}")
