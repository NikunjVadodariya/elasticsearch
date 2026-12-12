"""Remove ALL indices from the LOCAL Elasticsearch, then run setup again.

    python reset.py            asks for confirmation
    python reset.py --yes      no question
    python reset.py --ml       recreate the ELSER index too
"""
import shutil
import sys
from urllib.parse import urlparse

import setup


def main():
    # Safety: never wipe a remote/cloud cluster by mistake.
    if urlparse(setup.ES_HOST).hostname not in ("localhost", "127.0.0.1"):
        sys.exit(f"❌  Refusing to reset a non-local cluster: {setup.ES_HOST}")

    es = setup.get_client()
    rows = es.cat.indices(format="json", expand_wildcards="open,closed")
    names = [r["index"] for r in rows if not r["index"].startswith(".")]  # keep Kibana/system indices
    print(f"Indices on {setup.ES_HOST}: {', '.join(names) or '(none)'}")

    if "--yes" not in sys.argv and input("Delete all of them? Type 'yes': ").strip() != "yes":
        sys.exit("Cancelled.")

    for name in names:
        es.indices.delete(index=name)
        print(f"  🗑️  Deleted {name}")
    shutil.rmtree(setup.BASE_DIR / "uploads", ignore_errors=True)
    (setup.BASE_DIR / "uploads").mkdir()

    setup.main(ml="--ml" in sys.argv)


if __name__ == "__main__":
    main()
