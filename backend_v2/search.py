"""The 19 ChefMate searches. Every function returns a list of result dicts."""
import models
from setup import ELSER_ID, MEDIA_INDEX, ML_INDEX, RECIPES_INDEX

SIZE = 8
HIDE = {"excludes": ["embedding", "title_sayt"]}
TEXT_FIELDS = ["title^3", "description", "ingredients"]


def _hits(es, **body):
    res = es.search(index=RECIPES_INDEX, source=HIDE, size=body.pop("size", SIZE), **body)
    out = []
    for h in res["hits"]["hits"]:
        out.append({"id": h["_id"], "score": h["_score"], **h["_source"], "sort": h.get("sort")})
    return out


def _filters(p):
    f = []
    if p.get("diet"):
        f.append({"term": {"diet": p["diet"]}})
    if p.get("max_minutes"):
        f.append({"range": {"minutes": {"lte": int(p["max_minutes"])}}})
    return f


def keyword(es, p):
    return _hits(es, query={"multi_match": {"query": p["q"], "fields": TEXT_FIELDS}})


def as_you_type(es, p):
    return _hits(es, query={"multi_match": {
        "query": p["q"], "type": "bool_prefix",
        "fields": ["title_sayt", "title_sayt._2gram", "title_sayt._3gram"]}})


def fuzzy(es, p):
    return _hits(es, query={"multi_match": {"query": p["q"], "fields": TEXT_FIELDS, "fuzziness": "AUTO"}})


def phrase(es, p):
    return _hits(es, query={"multi_match": {"query": p["q"], "fields": TEXT_FIELDS, "type": "phrase"}})


def wildcard(es, p):
    pattern = f"*{p['q']}*"   # match anywhere in the title; the user's own * and ? still work
    return _hits(es, query={"wildcard": {"title.raw": {"value": pattern, "case_insensitive": True}}})


def filtered(es, p):
    must = {"multi_match": {"query": p["q"], "fields": TEXT_FIELDS}} if p.get("q") else {"match_all": {}}
    return _hits(es, query={"bool": {"must": must, "filter": _filters(p)}})


def geo(es, p):
    point = {"lat": float(p["lat"]), "lon": float(p["lon"])}
    must = {"multi_match": {"query": p["q"], "fields": TEXT_FIELDS}} if p.get("q") else {"match_all": {}}
    rows = _hits(es,
                 query={"bool": {"must": must, "filter": {"geo_distance": {
                     "distance": f"{float(p.get('km') or 10)}km", "location": point}}}},
                 sort=[{"_geo_distance": {"location": point, "order": "asc", "unit": "km"}}])
    for r in rows:
        r["note"] = f"{r['sort'][0]:.1f} km away"
    return rows


def semantic(es, p):
    return _hits(es, knn={"field": "embedding", "query_vector": models.text_embedding(p["q"]),
                          "k": SIZE, "num_candidates": 100})


def hybrid(es, p, size=SIZE):
    """Reciprocal Rank Fusion, done here so it needs no license."""
    scores, docs = {}, {}
    for rows in (keyword(es, p), semantic(es, p)):
        for rank, row in enumerate(rows, 1):
            scores[row["id"]] = scores.get(row["id"], 0) + 1 / (60 + rank)
            docs[row["id"]] = row
    best = sorted(scores, key=scores.get, reverse=True)[:size]
    return [{**docs[i], "score": scores[i]} for i in best]


def _from_ml(es, query):
    res = es.search(index=ML_INDEX, query=query, size=SIZE, source=False)
    ids = [h["_id"] for h in res["hits"]["hits"]]
    if not ids:
        return []
    recipes = _recipes(es, ids)
    return [{"id": h["_id"], "score": h["_score"], **recipes[h["_id"]]}
            for h in res["hits"]["hits"] if h["_id"] in recipes]


def sparse(es, p):
    rows = _from_ml(es, {"sparse_vector": {"field": "sparse", "inference_id": ELSER_ID, "query": p["q"]}})
    # show the audience which related words ELSER added to the query
    out = es.inference.inference(task_type="sparse_embedding", inference_id=ELSER_ID, input=[p["q"]])
    tokens = out["sparse_embedding"][0]["embedding"]
    words = ", ".join(sorted(tokens, key=tokens.get, reverse=True)[:10])
    for r in rows:
        r["note"] = f"query expanded to: {words}"
    return rows


def semantic_text(es, p):
    return _from_ml(es, {"semantic": {"field": "story_semantic", "query": p["q"]}})


def rerank(es, p):
    rows = hybrid(es, p, size=15)
    if not rows:
        return []
    texts = [f"{r['title']}. {r['description']}" for r in rows]
    for before, (row, score) in enumerate(zip(rows, models.rerank_scores(p["q"], texts)), 1):
        row["score"], row["note"] = score, f"was #{before} before reranking"
    return sorted(rows, key=lambda r: r["score"], reverse=True)[:SIZE]


# ── media searches ───────────────────────────────────────────
def _recipes(es, ids):
    res = es.mget(index=RECIPES_INDEX, ids=list(dict.fromkeys(ids)), source_excludes=HIDE["excludes"])
    return {d["_id"]: d["_source"] for d in res["docs"] if d.get("found")}


def _media(es, **body):
    """Search the media index and keep the best moment per recipe."""
    res = es.search(index=MEDIA_INDEX, size=30, source_excludes=["embedding", "clip", "clap"], **body)
    best = {}
    for h in res["hits"]["hits"]:
        best.setdefault(h["_source"]["recipe_id"], h)
    if not best:
        return []
    recipes = _recipes(es, list(best))
    out = []
    for rid, h in list(best.items())[:SIZE]:
        if rid in recipes:
            m = h["_source"]
            out.append({"id": rid, "score": h["_score"], **recipes[rid], "media": {
                "kind": m["kind"], "url": m["url"], "start": m.get("start_sec"), "text": m.get("transcript")}})
    return out


def _knn(es, field, vec, kind):
    return _media(es, knn={"field": field, "query_vector": vec, "k": 30, "num_candidates": 200,
                           "filter": {"term": {"kind": kind}}})


def text_to_image(es, p):
    return _knn(es, "clip", models.clip_text(p["q"]), "image")


def image_to_image(es, p):
    return _knn(es, "clip", models.clip_image(p["file"]), "image")


def image_and_text(es, p):
    return _knn(es, "clip", models.mix(models.clip_image(p["file"]), models.clip_text(p["q"])), "image")


def _said(es, p, kind):
    flt = {"term": {"kind": kind}}
    return _media(es,
                  query={"bool": {"must": {"match": {"transcript": p["q"]}}, "filter": flt}},
                  knn={"field": "embedding", "query_vector": models.text_embedding(p["q"]),
                       "k": 10, "num_candidates": 100, "similarity": 0.3, "filter": flt})


def spoken_words(es, p):
    return _said(es, p, "speech")


def by_sound(es, p):
    vec = models.clap_audio(p["file"]) if p.get("file") else models.clap_text(p["q"])
    return _knn(es, "clap", vec, "sound")


def video_shown(es, p):
    return _knn(es, "clip", models.clip_text(p["q"]), "frame")


def video_said(es, p):
    return _said(es, p, "video_speech")


def _s(num, key, act, label, fn, needs, example, problem):
    return {"num": num, "key": key, "act": act, "label": label, "fn": fn,
            "needs": needs, "example": example, "problem": problem}


A1, A2, A3 = "Find the recipe", "Understand me", "Beyond text"
# needs: q = text, file = upload, q? / file? = optional, ml = trial license
SEARCHES = [
    _s(1, "keyword", A1, "Keyword", keyword, ["q"], "paneer", "I want a paneer recipe"),
    _s(2, "as-you-type", A1, "Search as you type", as_you_type, ["q"], "pan", "My hands are messy, typing is slow"),
    _s(3, "fuzzy", A1, "Fuzzy", fuzzy, ["q"], "biriyani", "People type 'biriyani'"),
    _s(4, "phrase", A1, "Phrase", phrase, ["q"], "butter chicken", "Butter chicken, not any chicken with butter"),
    _s(5, "wildcard", A1, "Wildcard", wildcard, ["q"], "par*t", "Was it parotta or paratha?"),
    _s(6, "filtered", A1, "Filtered", filtered, ["q?", "filters"], "", "I'm vegetarian and have 20 minutes"),
    _s(7, "geo", A1, "Geo distance", geo, ["q?", "geo"], "", "Which home cook is near me?"),
    _s(8, "semantic", A2, "Semantic", semantic, ["q"], "something light for a sick day", "No recipe says 'sick day'"),
    _s(9, "hybrid", A2, "Hybrid", hybrid, ["q"], "paneer for kids", "I want exact words AND meaning"),
    _s(10, "sparse", A2, "Sparse (ELSER)", sparse, ["q", "ml"], "monsoon snack", "Why did this recipe match?"),
    _s(11, "semantic-text", A2, "semantic_text", semantic_text, ["q", "ml"], "comfort food", "Managing vectors is too much work"),
    _s(12, "rerank", A2, "Reranking", rerank, ["q"], "quick breakfast without frying", "The best recipe is fifth"),
    _s(13, "text-to-image", A3, "Text → image", text_to_image, ["q"], "triangle shaped fried snack", "I know how it looks, not its name"),
    _s(14, "image-to-image", A3, "Image → image", image_to_image, ["file"], "", "I took a photo at a wedding"),
    _s(15, "image-and-text", A3, "Image + text", image_and_text, ["file", "q"], "with red gravy", "Like this, but different"),
    _s(16, "spoken-words", A3, "Voice notes", spoken_words, ["q"], "secret tip", "Grandma sends voice notes"),
    _s(17, "by-sound", A3, "By sound", by_sound, ["q?", "file?"], "pressure cooker whistle", "What's that sound?"),
    _s(18, "video-shown", A3, "Video: shown", video_shown, ["q"], "rolling flatbread", "Show me how to roll it"),
    _s(19, "video-said", A3, "Video: said", video_said, ["q"], "add salt", "When does the chef add salt?"),
]
BY_KEY = {s["key"]: s for s in SEARCHES}
