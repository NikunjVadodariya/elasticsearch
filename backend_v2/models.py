"""Embeddings and local models. Each model is downloaded and loaded on first use."""
import os
import subprocess
from functools import lru_cache

import numpy as np

CLIP_NAME = "openai/clip-vit-base-patch32"
CLAP_NAME = "laion/clap-htsat-unfused"
WHISPER_NAME = "openai/whisper-base"
RERANK_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache
def _openai():
    from openai import OpenAI
    return OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def text_embedding(text: str) -> list:
    return _openai().embeddings.create(input=text, model="text-embedding-3-small").data[0].embedding


def _unit(tensor) -> list:
    v = tensor[0].detach().numpy()
    return (v / np.linalg.norm(v)).tolist()


# ── CLIP: text and pictures in the same vector space ─────────
@lru_cache
def _clip():
    from transformers import CLIPModel, CLIPProcessor
    return CLIPModel.from_pretrained(CLIP_NAME).eval(), CLIPProcessor.from_pretrained(CLIP_NAME)


def clip_image(path) -> list:
    from PIL import Image
    model, proc = _clip()
    return _unit(model.get_image_features(**proc(images=Image.open(path).convert("RGB"), return_tensors="pt")))


def clip_text(text: str) -> list:
    model, proc = _clip()
    return _unit(model.get_text_features(**proc(text=[text], return_tensors="pt", truncation=True)))


def mix(a: list, b: list) -> list:
    v = np.array(a) + np.array(b)
    return (v / np.linalg.norm(v)).tolist()


# ── Audio helpers ────────────────────────────────────────────
def load_audio(path, rate: int) -> np.ndarray:
    """Any audio or video file -> mono float32 samples (needs ffmpeg). Empty if there is no audio."""
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
        capture_output=True)
    return np.frombuffer(out.stdout, dtype=np.float32).copy()


# ── CLAP: text and sounds in the same vector space ───────────
@lru_cache
def _clap():
    from transformers import ClapModel, ClapProcessor
    return ClapModel.from_pretrained(CLAP_NAME).eval(), ClapProcessor.from_pretrained(CLAP_NAME)


def clap_audio(path) -> list:
    model, proc = _clap()
    inputs = proc(audios=load_audio(path, 48000), sampling_rate=48000, return_tensors="pt")
    return _unit(model.get_audio_features(**inputs))


def clap_text(text: str) -> list:
    model, proc = _clap()
    return _unit(model.get_text_features(**proc(text=[text], return_tensors="pt", padding=True)))


# ── Whisper: speech -> text with timestamps ──────────────────
@lru_cache
def _whisper():
    from transformers import pipeline
    return pipeline("automatic-speech-recognition", model=WHISPER_NAME, chunk_length_s=30)


def transcribe(path) -> list:
    """[(start_second, sentence), ...]"""
    audio = load_audio(path, 16000)
    if audio.size == 0:
        return []
    out = _whisper()({"raw": audio, "sampling_rate": 16000}, return_timestamps=True, generate_kwargs={"language": "en"})
    return [(c["timestamp"][0] or 0.0, c["text"].strip()) for c in out.get("chunks", []) if c["text"].strip()]


# ── Reranker ─────────────────────────────────────────────────
@lru_cache
def _reranker():
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    # this model's safetensors file gives NaN scores with these versions, so load the .bin weights
    return (AutoModelForSequenceClassification.from_pretrained(RERANK_NAME, use_safetensors=False).eval(),
            AutoTokenizer.from_pretrained(RERANK_NAME))


def rerank_scores(query: str, texts: list) -> list:
    import torch
    model, tok = _reranker()
    with torch.no_grad():
        inputs = tok([query] * len(texts), texts, padding=True, truncation=True, return_tensors="pt")
        return model(**inputs).logits[:, 0].tolist()
