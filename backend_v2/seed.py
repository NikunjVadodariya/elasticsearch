"""Add the sample data: recipes, plus every media file found in sample_media/.

Media files are matched to a recipe by name, e.g. sample_media/images/paneer-butter-masala.jpg
(add -2, -3 … for more). Voice notes are generated with the macOS `say` command if missing.
"""
import re
import shutil
import subprocess

from elasticsearch import ApiError

import media
import models
from setup import (BASE_DIR, ELSER_ID, MEDIA_INDEX, ML_INDEX, RECIPES_INDEX,
                   create_base_indices, get_client)

AHM = (23.0225, 72.5714)   # Ahmedabad; cooks are spread around it


def r(slug, title, desc, ingredients, cook, diet, minutes, dlat, dlon, voice=None):
    return slug, dict(title=title, description=desc, ingredients=ingredients, cook=cook, diet=diet,
                      minutes=minutes, location={"lat": AHM[0] + dlat, "lon": AHM[1] + dlon}), voice


RECIPES = [
    r("paneer-butter-masala", "Paneer Butter Masala", "Soft paneer cubes in a creamy tomato gravy. A mild favourite with children.",
      "paneer, tomato, butter, cream, cashew", "Meena", "veg", 40, 0.01, 0.01,
      "My secret tip. Soak the cashews in warm milk and add salt only at the end."),
    r("paneer-bhurji", "Paneer Bhurji", "Scrambled paneer with onion and spices, ready in minutes for breakfast.",
      "paneer, onion, tomato, green chilli", "Ravi", "veg", 15, 0.05, -0.02),
    r("butter-chicken", "Butter Chicken", "Tandoori chicken simmered in a rich butter and tomato sauce.",
      "chicken, butter, tomato, cream", "Imran", "non-veg", 60, -0.03, 0.04),
    r("chicken-pepper-fry", "Chicken Pepper Fry", "Dry spicy chicken tossed in butter with crushed black pepper.",
      "chicken, black pepper, butter, curry leaves", "Joseph", "non-veg", 45, 0.20, 0.15),
    r("hyderabadi-biryani", "Hyderabadi Biryani", "Layered basmati rice and marinated meat cooked slowly on dum.",
      "basmati rice, chicken, saffron, yoghurt", "Imran", "non-veg", 90, -0.03, 0.04),
    r("veg-biryani", "Vegetable Biryani", "Fragrant rice with mixed vegetables and whole spices.",
      "basmati rice, carrot, beans, peas", "Meena", "veg", 50, 0.01, 0.01),
    r("aloo-paratha", "Aloo Paratha", "Flatbread stuffed with spiced potato, cooked on a griddle with ghee.",
      "wheat flour, potato, ghee", "Harpreet", "veg", 35, 0.08, 0.06,
      "Roll it gently from the edges so the potato does not come out."),
    r("kerala-parotta", "Kerala Parotta", "Flaky layered flatbread, stretched and coiled by hand.",
      "maida, oil, sugar", "Joseph", "veg", 120, 0.20, 0.15),
    r("moong-dal-khichdi", "Moong Dal Khichdi", "Soft rice and lentils, gentle on the stomach when you are unwell.",
      "rice, moong dal, turmeric, ghee", "Kanta", "veg", 25, -0.01, -0.01,
      "When someone has a fever, keep it very soft and skip the chilli."),
    r("tomato-soup", "Tomato Soup", "Warm light soup for a cold evening.", "tomato, garlic, pepper",
      "Ravi", "veg", 20, 0.05, -0.02),
    r("onion-pakora", "Onion Pakora", "Crispy fritters, best with hot tea while it rains.",
      "onion, gram flour, oil", "Kanta", "veg", 20, -0.01, -0.01),
    r("poha", "Kanda Poha", "Flattened rice with onion and peanuts, a quick breakfast that is not fried.",
      "poha, onion, peanuts, lemon", "Sneha", "veg", 15, 0.02, 0.03),
    r("samosa", "Samosa", "Triangle pastry filled with potato and peas, deep fried until golden.",
      "maida, potato, peas, oil", "Harpreet", "veg", 75, 0.08, 0.06),
    r("puri-bhaji", "Puri Bhaji", "Round golden puffed fried bread with potato curry.",
      "wheat flour, potato, oil", "Sneha", "veg", 40, 0.02, 0.03),
]

FOLDERS = {"images": "image", "voice": "voice", "sounds": "sound", "videos": "video"}
EXTS = {"image": media.IMAGE_EXT, "voice": media.AUDIO_EXT, "sound": media.AUDIO_EXT, "video": media.VIDEO_EXT}


def generate_voice_notes():
    if not shutil.which("say"):
        return
    out = BASE_DIR / "sample_media" / "voice" / "generated"
    out.mkdir(parents=True, exist_ok=True)
    for slug, _, voice in RECIPES:
        if voice and not (out / f"{slug}.m4a").exists():
            subprocess.run(["say", "-o", str(out / f"{slug}.m4a"), "--data-format=aac", voice], check=True)


def main():
    es = get_client()
    create_base_indices(es)
    has_ml = bool(es.indices.exists(index=ML_INDEX))

    for slug, doc, _ in RECIPES:
        story = f"{doc['title']}. {doc['description']} Ingredients: {doc['ingredients']}."
        es.index(index=RECIPES_INDEX, id=slug,
                 document={**doc, "title_sayt": doc["title"], "embedding": models.text_embedding(story)})
        if has_ml:
            try:
                out = es.options(request_timeout=300).inference.inference(
                    task_type="sparse_embedding", inference_id=ELSER_ID, input=[story])
                es.options(request_timeout=300).index(
                    index=ML_INDEX, id=slug,
                    document={"sparse": out["sparse_embedding"][0]["embedding"], "story_semantic": story})
            except ApiError as e:   # don't let a broken ML model block the other 17 searches
                has_ml = False
                print(f"  ⚠️  ELSER failed, searches 10 and 11 will be empty: {e.message}")
        print(f"  🍲  {doc['title']}")
    es.indices.refresh(index=RECIPES_INDEX)

    generate_voice_notes()
    es.delete_by_query(index=MEDIA_INDEX, query={"match_all": {}}, refresh=True, conflicts="proceed")
    slugs = {s for s, _, _ in RECIPES}
    for folder, kind in FOLDERS.items():
        root = BASE_DIR / "sample_media" / folder
        found = 0
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in EXTS[kind]:
                continue
            slug = path.stem if path.stem in slugs else re.sub(r"-\d+$", "", path.stem)
            if slug not in slugs:
                print(f"  ⚠️  {path.name}: no recipe called '{slug}', skipped")
                continue
            url = "/media/sample/" + path.relative_to(BASE_DIR / "sample_media").as_posix()
            media.INDEXERS[kind](es, slug, path, url)
            found += 1
        print(f"  📁  sample_media/{folder}: {found} file(s)" + ("" if found else "  ← add files to demo this"))
    if not has_ml:
        print("  ℹ️  Searches 10 and 11 need: python setup.py --ml, then python seed.py again")
    print("🎉  Sample data added.")


if __name__ == "__main__":
    main()
