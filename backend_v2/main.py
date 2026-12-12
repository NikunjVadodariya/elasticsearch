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
    """Every recipe with all of its media: photos, sounds, voice notes (with words) and videos."""
    res = es.search(index=RECIPES_INDEX, size=100, source_excludes=["embedding", "title_sayt"],
                    sort=[{"title.raw": "asc"}])
    docs = es.search(index=MEDIA_INDEX, size=5000, sort=[{"start_sec": {"order": "asc", "missing": "_first"}}],
                     source_includes=["recipe_id", "kind", "url", "start_sec", "transcript"])["hits"]["hits"]
    media = {}
    for d in docs:
        m = d["_source"]
        box = media.setdefault(m["recipe_id"], {"photos": [], "sounds": [], "voice_notes": {}, "videos": {}})
        if m["kind"] == "image":
            box["photos"].append(m["url"])
        elif m["kind"] == "sound":
            box["sounds"].append(m["url"])
        elif m["kind"] == "speech":
            box["voice_notes"].setdefault(m["url"], []).append(m.get("transcript", ""))
        elif m["kind"] == "frame":
            box["videos"].setdefault(m["url"], [])
        elif m["kind"] == "video_speech":
            box["videos"].setdefault(m["url"], []).append(m.get("transcript", ""))
    out = []
    for h in res["hits"]["hits"]:
        box = media.get(h["_id"], {"photos": [], "sounds": [], "voice_notes": {}, "videos": {}})
        out.append({"id": h["_id"], **h["_source"], "media": {
            "photos": box["photos"], "sounds": box["sounds"],
            "voice_notes": [{"url": u, "text": " ".join(t)} for u, t in box["voice_notes"].items()],
            "videos": [{"url": u, "text": " ".join(t)} for u, t in box["videos"].items()],
        }})
    return out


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
