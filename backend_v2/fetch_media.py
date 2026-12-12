"""Download openly licensed demo media from Wikimedia Commons into sample_media/.

    python fetch_media.py     then     python seed.py

Authors and licenses are written to sample_media/CREDITS.md. Needs ffmpeg and macOS `say`.
"""
import html
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "sample_media"
API = "https://commons.wikimedia.org/w/api.php?"
UA = {"User-Agent": "ChefMateDemo/1.0 (local search demo)"}

# recipe -> what to search for. Two photos each.
PHOTOS = {
    "paneer-butter-masala": "paneer butter masala", "paneer-bhurji": "paneer bhurji",
    "butter-chicken": "butter chicken curry", "chicken-pepper-fry": "chicken pepper fry",
    "hyderabadi-biryani": "hyderabadi chicken biryani", "veg-biryani": "vegetable biryani",
    "aloo-paratha": "aloo paratha", "kerala-parotta": "kerala parotta",
    "moong-dal-khichdi": "khichdi", "tomato-soup": "tomato soup bowl", "onion-pakora": "onion pakora",
    "poha": "kanda poha", "samosa": "samosa", "puri-bhaji": "puri bhaji",
}
# search results that turned out to be a different dish
SKIP = {"images/chicken-pepper-fry-2.jpg", "images/tomato-soup-2.jpg"}
# local file name -> (Commons file, seconds to keep)
SOUNDS = {
    "onion-pakora": ("File:Frying fries going in and out of oil.ogg", 30),
    "moong-dal-khichdi": ("File:Boiling lentils.ogg", 15),
    "moong-dal-khichdi-2": ("File:WWS Whistlingkettle.ogg", 20),
    "tomato-soup": ("File:Het vermalen van fruit in een blender - SoundCloud - marloeskunst.ogg", 30),
}
VIDEOS = {
    "samosa": ("File:Sweet potatoes and Samosas.webm", 30),
    "aloo-paratha": ("File:Lalita preparing chapati on a wooden stove.webm", 90),
    "kerala-parotta": ("File:Making chapatis.webm", 60),
    "hyderabadi-biryani": ("File:Outdoor Biryani Cooking - Chendua - North 24 Parganas 20180107163051.webm", 35),
    "veg-biryani": ("File:En.Wikipedia-VideoWiki-Biryani.webm", 180),
}
NARRATION = ("Wash the poha and let it rest. Heat the oil and fry the peanuts. Add the chopped onion. "
             "Now add salt and turmeric. Finally squeeze some lemon on top.")


def get(url):
    for attempt in range(5):
        try:
            time.sleep(1.5)          # be polite to Commons
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(30 * (attempt + 1))
    raise RuntimeError("Wikimedia keeps rate-limiting; try again later.")


def query(**params):
    params.update(action="query", format="json", prop="imageinfo",
                  iiprop="url|mime|extmetadata", iiurlwidth=960)
    pages = json.loads(get(API + urllib.parse.urlencode(params))).get("query", {}).get("pages", {})
    return sorted(pages.values(), key=lambda p: p.get("index", 0))


def credit(credits, local, page):
    info = page["imageinfo"][0]
    meta = info.get("extmetadata", {})
    author = html.unescape(re.sub(r"<[^>]+>", "", meta.get("Artist", {}).get("value", "unknown"))).strip()
    credits.append(f"| {local} | [{page['title'][5:]}]({info['descriptionurl']}) | "
                   f"{' '.join(author.split())[:60]} | {meta.get('LicenseShortName', {}).get('value', '?')} |")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def photos(credits):
    for slug, term in PHOTOS.items():
        pages = query(generator="search", gsrnamespace=6, gsrlimit=8, gsrsearch=f"filetype:bitmap {term}")
        pages = [p for p in pages if p["imageinfo"][0]["mime"] == "image/jpeg"][:2]
        for n, page in enumerate(pages, 1):
            local = ROOT / "images" / (f"{slug}.jpg" if n == 1 else f"{slug}-{n}.jpg")
            if f"images/{local.name}" in SKIP:
                continue
            if not local.exists():
                local.write_bytes(get(page["imageinfo"][0]["thumburl"]))
            credit(credits, f"images/{local.name}", page)
        print(f"  🖼️  {slug}: {len(pages)} photo(s)")


def clips(credits, tmp):
    for table, folder, suffix, encode in (
        (SOUNDS, "sounds", ".m4a", ["-vn", "-c:a", "aac"]),
        (VIDEOS, "videos", ".mp4", ["-vf", "scale=640:-2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                    "-c:a", "aac", "-movflags", "+faststart"]),
    ):
        for name, (title, seconds) in table.items():
            page = query(titles=title)[0]
            local = ROOT / folder / f"{name}{suffix}"
            if not local.exists():
                raw = tmp / "download"
                raw.write_bytes(get(page["imageinfo"][0]["url"]))
                ffmpeg("-i", raw, "-t", seconds, *encode, local)
            credit(credits, f"{folder}/{local.name}", page)
            print(f"  🎞️  {folder}/{local.name}")


def narrated_clip(credits, tmp):
    """A video with spoken steps, made from our own poha photo, for the 'video: said' search."""
    photo, out = ROOT / "images" / "poha.jpg", ROOT / "videos" / "poha.mp4"
    if not photo.exists() or not shutil.which("say"):
        return
    if not out.exists():
        voice = tmp / "voice.aiff"
        subprocess.run(["say", "-r", "150", "-o", str(voice), NARRATION], check=True)
        ffmpeg("-loop", 1, "-i", photo, "-i", voice, "-shortest", "-vf", "scale=640:-2",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", out)
    credits.append("| videos/poha.mp4 | Generated here: poha.jpg plus a computer voice | — | as the photo |")


def main():
    for folder in ("images", "sounds", "videos"):
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
    credits = ["# Media credits", "", "Files are resized or trimmed from the originals.", "",
               "| File | Source | Author | License |", "|---|---|---|---|"]
    with tempfile.TemporaryDirectory() as tmp:
        photos(credits)
        clips(credits, Path(tmp))
        narrated_clip(credits, Path(tmp))
    (ROOT / "CREDITS.md").write_text("\n".join(credits) + "\n")
    print("🎉  Media ready. Now run: python seed.py")


if __name__ == "__main__":
    main()
