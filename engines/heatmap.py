"""Coverage heatmap data generator for visualization."""
import sys, os, json
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection

STATE_CENTROIDS = {
    "AL":(32.8,-86.8),"AK":(64.2,-152.5),"AZ":(34.0,-111.1),"AR":(35.0,-92.4),
    "CA":(36.8,-119.4),"CO":(39.1,-105.4),"CT":(41.6,-72.7),"DE":(39.0,-75.5),
    "FL":(27.8,-81.7),"GA":(32.2,-83.6),"HI":(19.9,-155.6),"ID":(44.1,-114.7),
    "IL":(40.3,-89.0),"IN":(40.3,-86.1),"IA":(42.0,-93.2),"KS":(38.5,-98.8),
    "KY":(37.8,-84.3),"LA":(31.2,-92.1),"ME":(45.3,-69.4),"MD":(39.0,-76.6),
    "MA":(42.4,-71.4),"MI":(44.3,-85.6),"MN":(46.7,-94.7),"MS":(32.7,-89.7),
    "MO":(38.5,-92.3),"MT":(46.8,-110.4),"NE":(41.1,-98.3),"NV":(38.8,-116.4),
    "NH":(43.2,-71.6),"NJ":(40.1,-74.5),"NM":(34.5,-105.9),"NY":(43.0,-75.0),
    "NC":(35.8,-79.0),"ND":(47.5,-100.4),"OH":(40.4,-82.9),"OK":(35.0,-97.1),
    "OR":(43.8,-120.6),"PA":(41.2,-77.2),"RI":(41.6,-71.5),"SC":(33.8,-81.2),
    "SD":(43.9,-99.4),"TN":(35.5,-86.0),"TX":(31.0,-100.0),"UT":(39.3,-111.1),
    "VT":(44.6,-72.6),"VA":(37.4,-78.7),"WA":(47.7,-120.7),"WV":(38.6,-80.6),
    "WI":(43.8,-89.5),"WY":(43.1,-107.6),"DC":(38.9,-77.0),
}

def get_state_level_heatmap():
    conn = get_connection()
    rows = conn.execute("""
        SELECT state, COUNT(*) as total,
               SUM(CASE WHEN website_url IS NOT NULL AND website_url != '' THEN 1 ELSE 0 END) as with_web
        FROM facilities WHERE status != 'merged' AND state IS NOT NULL
        GROUP BY state ORDER BY total DESC
    """).fetchall()
    result = []
    for r in rows:
        state, total, with_web = r[0], r[1], r[2]
        pct = round(with_web / total * 100, 1) if total else 0
        lat, lng = STATE_CENTROIDS.get(state, (0, 0))
        color = "green" if pct > 80 else "yellow" if pct > 50 else "red"
        result.append({"state": state, "lat": lat, "lng": lng, "total": total,
                        "with_website": with_web, "coverage_pct": pct, "color": color})
    return result

def get_city_level_heatmap(state=None):
    conn = get_connection()
    sql = """SELECT city, state, AVG(lat) as lat, AVG(lng) as lng, COUNT(*) as cnt,
             SUM(CASE WHEN website_url IS NOT NULL AND website_url != '' THEN 1 ELSE 0 END) as with_web,
             AVG(entity_confidence) as avg_conf
             FROM facilities WHERE status != 'merged' AND city IS NOT NULL"""
    params = []
    if state:
        sql += " AND UPPER(state) = ?"
        params.append(state.upper())
    sql += " GROUP BY city, state HAVING cnt >= 2 ORDER BY cnt DESC LIMIT 500"
    rows = conn.execute(sql, params).fetchall()
    return [{"city": r[0], "state": r[1], "lat": r[2], "lng": r[3], "count": r[4],
             "with_website": r[5], "avg_confidence": round(r[6] or 0, 3)} for r in rows]

def get_facility_type_heatmap(state=None):
    conn = get_connection()
    sql = "SELECT facility_type, COUNT(*) as cnt FROM facilities WHERE status != 'merged'"
    params = []
    if state:
        sql += " AND UPPER(state) = ?"
        params.append(state.upper())
    sql += " GROUP BY facility_type ORDER BY cnt DESC"
    rows = conn.execute(sql, params).fetchall()
    total = sum(r[1] for r in rows)
    return [{"type": r[0] or "Unknown", "count": r[1],
             "pct_of_total": round(r[1] / total * 100, 1) if total else 0} for r in rows]

def get_source_coverage_comparison():
    conn = get_connection()
    by_source = {}
    for src in ["cms", "nppes", "serper"]:
        count = conn.execute("SELECT COUNT(DISTINCT matched_location_id) FROM source_records WHERE source_type = ?", (src,)).fetchone()[0]
        by_source[src] = count
    multi = conn.execute("SELECT COUNT(*) FROM (SELECT matched_location_id FROM source_records GROUP BY matched_location_id HAVING COUNT(DISTINCT source_type) > 1)").fetchone()[0]
    single = conn.execute("SELECT COUNT(*) FROM (SELECT matched_location_id FROM source_records GROUP BY matched_location_id HAVING COUNT(DISTINCT source_type) = 1)").fetchone()[0]
    return {"by_source": by_source, "multi_source": multi, "single_source": single}

def generate_geojson(data, value_field="total"):
    features = []
    for item in data:
        if item.get("lat") and item.get("lng"):
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [item["lng"], item["lat"]]},
                "properties": {k: v for k, v in item.items() if k not in ("lat", "lng")},
            })
    return {"type": "FeatureCollection", "features": features}

if __name__ == "__main__":
    hm = get_state_level_heatmap()
    print(f"State heatmap: {len(hm)} states")
    for h in hm[:5]:
        print(f"  {h['state']}: {h['total']} facilities, {h['coverage_pct']}% coverage")
    types = get_facility_type_heatmap()
    print(f"\nFacility types: {len(types)}")
    for t in types[:5]:
        print(f"  {t['type']}: {t['count']} ({t['pct_of_total']}%)")
