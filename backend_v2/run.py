import uvicorn

from setup import main as run_setup

if __name__ == "__main__":
    run_setup()
    print("🌐  ChefMate: http://localhost:8001   Slides: http://localhost:8001/doc")
    uvicorn.run("main:app", host="127.0.0.1", port=8001, reload=True, reload_includes=["*.py"],
                reload_excludes=[".venv/*"])
