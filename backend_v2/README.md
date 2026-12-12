# ChefMate: 19 searches (backend_v2)

## Run (first time, in this order)
    cd ../../elasticsearch_db && docker compose up -d      # 1. Elasticsearch :9200, Kibana :5601
    cd ../elasticsearch/backend_v2
    python3.11 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt                         # 2. needs ffmpeg: brew install ffmpeg
    python setup.py --ml                                    # 3. create indices + ELSER (starts the 30-day trial)
    python fetch_media.py                                   # 4. download photos, sounds, videos (once)
    python seed.py                                          # 5. load recipes + media into Elasticsearch
    python run.py                                           # 6. app :8001, slides :8001/doc

Skip step 3's `--ml` to avoid starting the trial: searches 10 and 11 will then be empty, the other 17 work.
Without step 4, searches 13-19 find nothing. `OPENAI_API_KEY` is read from the project's root `.env`.

Next time you only need steps 1 and 6.

## Searches 10 and 11 (ELSER, semantic_text)
Set up in step 3 above. If you skipped it, run `python setup.py --ml` then `python seed.py`.
Needs Elasticsearch 8.19 or later on Apple Silicon: ELSER crashes on 8.15.1.

## Sample media (searches 13-19)
Step 4 above downloads openly licensed photos, sounds and videos from Wikimedia Commons.
Authors and licenses are listed in `sample_media/CREDITS.md`. To add your own, name each file after a
recipe id from `seed.py` (add -2, -3 for more), e.g. `sample_media/images/puri-bhaji-3.jpg`.

## Live upload (during the talk)
Open http://localhost:8001 and click **Browse recipes & upload** (or go to `/#browse`). Pick a recipe, choose
Photo / Voice note / Sound / Video, select a file and click Upload. It is searchable as soon as it says "Added".
Photos and sounds take about a second, voice notes a few seconds, videos up to a minute.
Uploaded files are kept in `uploads/`; `reset.py` clears that folder.

## Reset
    python reset.py          # deletes ALL non-system indices on the LOCAL server, then runs setup
    python seed.py

## Slides
`presentation/` holds the HTML, PDF and PPTX. Edit `build.js`, then `npm install pptxgenjs && node build.js`
and print the HTML to PDF from Chrome.
