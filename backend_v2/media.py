"""Turn an image / sound / voice note / video into searchable documents."""
import subprocess
import tempfile
from pathlib import Path

import models
from setup import MEDIA_INDEX

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aiff", ".ogg", ".webm"}
VIDEO_EXT = {".mp4", ".mov", ".mkv"}
FRAME_EVERY_SEC = 3


def _add(es, **doc):
    es.index(index=MEDIA_INDEX, document=doc, refresh=True)


def _add_speech(es, recipe_id, url, path, kind):
    for start, sentence in models.transcribe(path):
        _add(es, recipe_id=recipe_id, kind=kind, url=url, start_sec=start,
             transcript=sentence, embedding=models.text_embedding(sentence))


def index_image(es, recipe_id, path, url):
    _add(es, recipe_id=recipe_id, kind="image", url=url, clip=models.clip_image(path))


def index_voice(es, recipe_id, path, url):
    _add_speech(es, recipe_id, url, path, "speech")


def index_sound(es, recipe_id, path, url):
    _add(es, recipe_id=recipe_id, kind="sound", url=url, clap=models.clap_audio(path))


def index_video(es, recipe_id, path, url):
    # what is SHOWN: one frame every few seconds
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps=1/{FRAME_EVERY_SEC}",
                        str(Path(tmp) / "f%04d.jpg")], check=True)
        for n, frame in enumerate(sorted(Path(tmp).glob("f*.jpg"))):
            _add(es, recipe_id=recipe_id, kind="frame", url=url,
                 start_sec=n * FRAME_EVERY_SEC, clip=models.clip_image(frame))
    # what is SAID
    _add_speech(es, recipe_id, url, path, "video_speech")


INDEXERS = {"image": index_image, "voice": index_voice, "sound": index_sound, "video": index_video}
