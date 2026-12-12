"""ChefMate: settings, index mappings and index creation.

    python setup.py         create the indices (no license needed)
    python setup.py --ml    also start the 30-day trial and set up ELSER (searches 10 and 11)
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from elasticsearch import Elasticsearch

BASE_DIR = Path(__file__).resolve().parent
# Root .env is read only for OPENAI_API_KEY. v2 deliberately ignores ELASTICSEARCH_HOST
# (that one points at v1's cloud cluster) and uses V2_ES_HOST, local by default.
load_dotenv(BASE_DIR.parent / ".env")

ES_HOST = os.getenv("V2_ES_HOST", "http://localhost:9200")

RECIPES_INDEX = "chefmate_recipes"
MEDIA_INDEX = "chefmate_media"
ML_INDEX = "chefmate_ml"
ELSER_ID = "chefmate-elser"

TEXT_DIMS = 1536   # OpenAI text-embedding-3-small
CLIP_DIMS = 512    # images and video frames
CLAP_DIMS = 512    # sounds


def vector(dims):
    return {"type": "dense_vector", "dims": dims, "index": True, "similarity": "cosine"}


RECIPES_MAPPING = {
    "settings": {
        "number_of_replicas": 0,
        "analysis": {"normalizer": {"lower": {"type": "custom", "filter": ["lowercase"]}}},
    },
    "mappings": {"properties": {
        "title": {"type": "text", "fields": {"raw": {"type": "keyword", "normalizer": "lower"}}},
        "title_sayt": {"type": "search_as_you_type"},
        "description": {"type": "text"},
        "ingredients": {"type": "text"},
        "cook": {"type": "keyword"},
        "diet": {"type": "keyword"},
        "minutes": {"type": "integer"},
        "location": {"type": "geo_point"},
        "embedding": vector(TEXT_DIMS),
    }},
}

MEDIA_MAPPING = {
    "settings": {"number_of_replicas": 0},
    "mappings": {"properties": {
        "recipe_id": {"type": "keyword"},
        "kind": {"type": "keyword"},          # image | frame | speech | video_speech | sound
        "url": {"type": "keyword"},
        "start_sec": {"type": "float"},
        "transcript": {"type": "text"},
        "embedding": vector(TEXT_DIMS),       # meaning of the transcript
        "clip": vector(CLIP_DIMS),
        "clap": vector(CLAP_DIMS),
    }},
}

ML_MAPPING = {
    "settings": {"number_of_replicas": 0},
    "mappings": {"properties": {
        "sparse": {"type": "sparse_vector"},
        "story_semantic": {"type": "semantic_text", "inference_id": ELSER_ID},
    }},
}


def get_client() -> Elasticsearch:
    return Elasticsearch(ES_HOST, request_timeout=120)


def create_index_if_not_exists(es, name, config):
    if es.indices.exists(index=name):
        print(f"  ⏭️  Index '{name}' already exists — skipping.")
    else:
        es.indices.create(index=name, settings=config.get("settings"), mappings=config["mappings"])
        print(f"  ✅  Index '{name}' created.")


def create_base_indices(es):
    create_index_if_not_exists(es, RECIPES_INDEX, RECIPES_MAPPING)
    create_index_if_not_exists(es, MEDIA_INDEX, MEDIA_MAPPING)


def setup_ml(es):
    """ELSER needs a trial (or paid) license and ML enabled in the Docker image."""
    if es.license.get()["license"]["type"] == "basic":
        print("  🔑  Starting the 30-day trial license…")
        es.license.post_start_trial(acknowledge=True)
    try:
        es.inference.get(inference_id=ELSER_ID)
    except Exception:
        print("  ⬇️  Creating the ELSER endpoint (downloads the model, can take several minutes)…")
        es.options(request_timeout=900).inference.put(
            task_type="sparse_embedding",
            inference_id=ELSER_ID,
            inference_config={"service": "elser", "service_settings": {"num_allocations": 1, "num_threads": 1}},
        )
    create_index_if_not_exists(es, ML_INDEX, ML_MAPPING)


def main(ml: bool = False):
    es = get_client()
    if not es.ping():
        sys.exit(f"  ❌  Elasticsearch is not reachable at {ES_HOST}. Start it with: docker compose up -d")
    print(f"  ✅  Connected to {ES_HOST}")
    create_base_indices(es)
    if ml:
        setup_ml(es)
    print("🎉  Setup complete.")


if __name__ == "__main__":
    main(ml="--ml" in sys.argv)
