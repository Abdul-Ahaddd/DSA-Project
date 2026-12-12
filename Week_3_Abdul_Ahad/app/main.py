"""Entry point.

Local:        python -m app.main --index data/index --glove data/glove_subset.npz
Production:   uvicorn app.main:create_app_from_env --factory --host 0.0.0.0 --port $PORT
Environment:  SE_INDEX_DIR (default data/index)  SE_GLOVE_PATH (default data/glove_subset.npz)
              SE_PERSIST_DELTA (default 1; 0 = keep added documents only in RAM)
              SE_AUTOCOMPLETE_MAX_WORDS (default 40000; lower it to save RAM)
"""
from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import app  # noqa: F401
from app.api import create_app


def create_app_from_env():
    logging.basicConfig(level=logging.INFO)
    index = Path(os.environ.get("SE_INDEX_DIR", "data/index"))
    glove = Path(os.environ.get("SE_GLOVE_PATH", "data/glove_subset.npz"))
    return create_app(index, glove, persist_delta=os.environ.get("SE_PERSIST_DELTA", "1") != "0",
                      autocomplete_max_words=int(os.environ.get("SE_AUTOCOMPLETE_MAX_WORDS", "40000")))


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the search web application")
    ap.add_argument("--index", type=Path, default=Path("data/index"))
    ap.add_argument("--glove", type=Path, default=Path("data/glove_subset.npz"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-persist", action="store_true", help="do not write added documents to disk")
    a = ap.parse_args()
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    application = create_app(a.index, a.glove, persist_delta=not a.no_persist)
    print(f"\n  Open http://{a.host}:{a.port}/   (API docs: /docs)\n")
    uvicorn.run(application, host=a.host, port=a.port)


if __name__ == "__main__":
    main()
