"""ChefMate API: 19 kinds of search over one recipe app."""
import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from elasticsearch import ApiError, NotFoundError
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import media
import search
from setup import BASE_DIR, MEDIA_INDEX, RECIPES_INDEX, create_base_indices, get_client

es = get_client()
UPLOADS = BASE_DIR / "uploads"
UPLOADS.mkdir(exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_base_indices(es)
    yield


app = FastAPI(title="ChefMate", lifespan=lifespan)
app.mount("/media/sample", StaticFiles(directory=BASE_DIR / "sample_media"), name="sample")
app.mount("/media/uploads", StaticFiles(directory=UPLOADS), name="uploads")


@app.get("/")
def home():
    return FileResponse(BASE_DIR / "frontend" / "index.html")


@app.get("/doc")
def slides():
    return FileResponse(BASE_DIR / "presentation" / "ChefMate_19_Searches.html")


@app.get("/searches")
def searches():
    return [{k: v for k, v in s.items() if k != "fn"} for s in search.SEARCHES]


@app.get("/recipes")
def recipes():
    """All recipes, each with a count of the media attached to it."""
    res = es.search(index=RECIPES_INDEX, size=100, source_excludes=["embedding", "title_sayt"],
                    sort=[{"title.raw": "asc"}])
    agg = es.search(index=MEDIA_INDEX, size=0, aggs={"r": {
        "terms": {"field": "recipe_id", "size": 200},
        "aggs": {"k": {"terms": {"field": "kind"}, "aggs": {"files": {"cardinality": {"field": "url"}}}}}}})
    names = {"image": "photos", "sound": "sounds", "speech": "voice_notes", "frame": "videos"}
    counts = {}
    for b in agg["aggregations"]["r"]["buckets"]:
        counts[b["key"]] = {names[k["key"]]: k["files"]["value"] for k in b["k"]["buckets"] if k["key"] in names}
    return [{"id": h["_id"], **h["_source"], "media": counts.get(h["_id"], {})} for h in res["hits"]["hits"]]


def _save(upload: UploadFile, folder: Path) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in media.IMAGE_EXT | media.AUDIO_EXT | media.VIDEO_EXT:
        raise HTTPException(400, f"Unsupported file type: {suffix or 'unknown'}")
    path = folder / f"{uuid.uuid4().hex}{suffix}"   # never trust the client's file name
    with path.open("wb") as out:
        shutil.copyfileobj(upload.file, out)
    return path


# Plain `def`: FastAPI runs it in a worker thread, so slow models don't block the server.
@app.post("/search/{key}")
def run_search(key: str, q: str = Form(""), diet: str = Form(""), max_minutes: str = Form(""),
               lat: str = Form(""), lon: str = Form(""), km: str = Form(""),
               file: UploadFile | None = File(None)):
    spec = search.BY_KEY.get(key)
    if not spec:
        raise HTTPException(404, "Unknown search type")
    needs = spec["needs"]
    if "q" in needs and not q.strip():
        raise HTTPException(400, "Type something to search for.")
    if "file" in needs and file is None:
        raise HTTPException(400, "Choose a file first.")
    if key == "by-sound" and not q.strip() and file is None:
        raise HTTPException(400, "Describe a sound or choose a recording.")
    if key == "geo" and not (lat and lon):
        raise HTTPException(400, "A location is needed.")

    with tempfile.TemporaryDirectory() as tmp:
        params = {"q": q.strip(), "diet": diet, "max_minutes": max_minutes, "lat": lat, "lon": lon, "km": km,
                  "file": _save(file, Path(tmp)) if file else None}
        try:
            return {"results": spec["fn"](es, params)}
        except (ApiError, NotFoundError) as e:
            hint = " Run: python setup.py --ml, then python seed.py" if "ml" in needs else ""
            raise HTTPException(500, f"Elasticsearch: {e}.{hint}")


@app.post("/recipes/{recipe_id}/media")
def add_media(recipe_id: str, kind: str = Form(...), file: UploadFile = File(...)):
    """Live upload during the demo: kind = image | voice | sound | video."""
    if kind not in media.INDEXERS:
        raise HTTPException(400, "kind must be image, voice, sound or video")
    if not es.exists(index=RECIPES_INDEX, id=recipe_id):
        raise HTTPException(404, "Unknown recipe")
    allowed = {"image": media.IMAGE_EXT, "voice": media.AUDIO_EXT | media.VIDEO_EXT,
               "sound": media.AUDIO_EXT, "video": media.VIDEO_EXT}[kind]
    if Path(file.filename or "").suffix.lower() not in allowed:
        raise HTTPException(400, f"That file type can't be used as {kind}.")
    path = _save(file, UPLOADS)
    media.INDEXERS[kind](es, recipe_id, path, f"/media/uploads/{path.name}")
    es.indices.refresh(index=MEDIA_INDEX)
    return {"ok": True}
