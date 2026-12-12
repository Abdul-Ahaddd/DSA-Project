"""Week 3 package: semantic search, autocomplete, API and web application (Abdul Ahad Mehmood).

Uses Week 2's `engine` (and through it Week 1's `src`).  They are found next to this folder in the
repo (../Week_2_Amman, ../Week_1_Aisha) or in the bundled unmodified copies in week_deps/ (standalone ZIP).
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _ensure_engine_on_path() -> None:
    try:
        import engine.search_engine  # noqa: F401
        return
    except ImportError:
        pass
    for cand in (_ROOT.parent / "Week_2_Amman", _ROOT / "week_deps"):
        if (cand / "engine" / "__init__.py").exists():
            sys.path.append(str(cand))
            import engine.search_engine  # noqa: F401
            return
    raise ImportError("Week 2 package 'engine' not found (expected ../Week_2_Amman or ./week_deps)")


_ensure_engine_on_path()
