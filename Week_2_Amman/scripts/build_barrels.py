"""Thin wrapper:  python scripts/build_barrels.py --index data/index [--verify]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.barrels import main  # noqa: E402

main()
