"""ML-assisted classification using TF-IDF + cosine similarity."""
import sys, os, re, math, json
from collections import Counter, defaultdict
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import get_connection, update_facility
from taxonomy.provider_types import FACILITY_TAXONOMY, SPECIALTY_KEYWORDS

class TextClassifier:
    def __init__(self):
        self.vocabulary = {}
        self.idf = {}
        self.centroids = {}
        self.labels = []

    def _tokenize(self, text):
        if isinstance(text, list):
            text = ' '.join(text)
        return re.findall(r'[a-z]+', (text or '').lower())

    def _compute_tf(self, tokens):
        counts = Counter(tokens)
        total = len(tokens) or 1
        return {w: c / total for w, c in counts.items()}

    def _compute_idf(self, documents):
        n = len(documents)
        df = Counter()
        for doc in documents:
            for word in set(self._tokenize(doc)):
                df[word] += 1
        return {w: math.log(n / (1 + c)) for w, c in df.items()}

    def fit(self, documents, labels):
        self.idf = self._compute_idf(documents)
        self.vocabulary = set(self.idf.keys())
        label_docs = defaultdict(list)
        for doc, label in zip(documents, labels):
            label_docs[label].append(doc)
        self.labels = list(set(labels))
        self.centroids = {}
        for label, docs in label_docs.items():
            centroid = Counter()
            for doc in docs:
                tf = self._compute_tf(self._tokenize(doc))
                for w, v in tf.items():
                    centroid[w] += v * self.idf.get(w, 0)
            n = len(docs)
            self.centroids[label] = {w: v / n for w, v in centroid.items()}

    def _cosine_sim(self, vec_a, vec_b):
        words = set(vec_a.keys()) | set(vec_b.keys())
        dot = sum(vec_a.get(w, 0) * vec_b.get(w, 0) for w in words)
        mag_a = math.sqrt(sum(v ** 2 for v in vec_a.values())) or 1
        mag_b = math.sqrt(sum(v ** 2 for v in vec_b.values())) or 1
        return dot / (mag_a * mag_b)

    def predict(self, text):
        tokens = self._tokenize(text)
        tf = self._compute_tf(tokens)
        vec = {w: v * self.idf.get(w, 0) for w, v in tf.items()}
        best_label, best_score = "Unknown", 0.0
        for label, centroid in self.centroids.items():
            sim = self._cosine_sim(vec, centroid)
            if sim > best_score:
                best_score = sim
                best_label = label
        return best_label, round(best_score, 4)

    def predict_multi(self, text, top_k=3):
        tokens = self._tokenize(text)
        tf = self._compute_tf(tokens)
        vec = {w: v * self.idf.get(w, 0) for w, v in tf.items()}
        scores = []
        for label, centroid in self.centroids.items():
            sim = self._cosine_sim(vec, centroid)
            scores.append((label, round(sim, 4)))
        scores.sort(key=lambda x: -x[1])
        return scores[:top_k]

def build_specialty_classifier():
    clf = TextClassifier()
    docs, labels = [], []
    for specialty, keywords in SPECIALTY_KEYWORDS.items():
        for kw in keywords:
            docs.append(f"{kw} {specialty} clinic center practice medical")
            labels.append(specialty)
    if docs:
        clf.fit(docs, labels)
    return clf

def build_facility_type_classifier():
    clf = TextClassifier()
    docs, labels = [], []
    for main_type, subtypes in FACILITY_TAXONOMY.items():
        for subtype, keywords in subtypes.items():
            for kw in keywords:
                docs.append(f"{kw} {main_type} {subtype}")
                labels.append(main_type)
    if docs:
        clf.fit(docs, labels)
    return clf

_specialty_clf = None
_type_clf = None

def classify_facility_specialty(facility):
    global _specialty_clf
    if _specialty_clf is None:
        _specialty_clf = build_specialty_classifier()
    text = ' '.join(filter(None, [
        facility.get('facility_name', ''),
        facility.get('specialties', ''),
        facility.get('facility_type', ''),
    ]))
    return _specialty_clf.predict_multi(text, top_k=3)

def classify_facility_type_ml(facility):
    global _type_clf
    if _type_clf is None:
        _type_clf = build_facility_type_classifier()
    text = ' '.join(filter(None, [
        facility.get('facility_name', ''),
        facility.get('facility_type', ''),
        facility.get('specialties', ''),
    ]))
    label, conf = _type_clf.predict(text)
    return label, "", conf

def reclassify_all_facilities(min_confidence=0.0):
    conn = get_connection()
    rows = conn.execute("SELECT * FROM facilities WHERE status = 'active'").fetchall()
    stats = {"total": 0, "reclassified": 0, "unchanged": 0, "errors": 0}
    for row in rows:
        facility = dict(row)
        stats["total"] += 1
        try:
            new_type, _, conf = classify_facility_type_ml(facility)
            old_conf = facility.get("entity_confidence", 0) or 0
            if conf > old_conf and conf > min_confidence:
                update_facility(facility["location_id"], {"facility_type": new_type})
                stats["reclassified"] += 1
            else:
                stats["unchanged"] += 1
        except Exception:
            stats["errors"] += 1
    print(f"[MLClassifier] {stats}")
    return stats

def compute_entity_similarity(facility_a, facility_b):
    text_a = ' '.join(filter(None, [facility_a.get('facility_name', ''), facility_a.get('city', ''), facility_a.get('specialties', '')]))
    text_b = ' '.join(filter(None, [facility_b.get('facility_name', ''), facility_b.get('city', ''), facility_b.get('specialties', '')]))
    clf = TextClassifier()
    clf.idf = clf._compute_idf([text_a, text_b])
    tf_a = clf._compute_tf(clf._tokenize(text_a))
    tf_b = clf._compute_tf(clf._tokenize(text_b))
    vec_a = {w: v * clf.idf.get(w, 0) for w, v in tf_a.items()}
    vec_b = {w: v * clf.idf.get(w, 0) for w, v in tf_b.items()}
    return round(clf._cosine_sim(vec_a, vec_b), 4)

if __name__ == "__main__":
    clf = build_specialty_classifier()
    result = clf.predict("cardiology heart center cardiovascular")
    print(f"Specialty predict: {result}")
    tcf = build_facility_type_classifier()
    result = tcf.predict("urgent care walk-in clinic")
    print(f"Type predict: {result}")
    sim = compute_entity_similarity(
        {"facility_name": "Mayo Clinic Rochester", "city": "Rochester"},
        {"facility_name": "Mayo Clinic - Rochester Campus", "city": "Rochester"})
    print(f"Entity similarity: {sim}")
