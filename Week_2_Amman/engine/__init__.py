"""Week 2 package: barrels, retrieval, ranking (Amman Tahir).

Week 2 reuses Week 1's tokenizer / lexicon / document store.  Those live in Week 1's package
named `src`.  This bootstrap finds it either next to this folder (repo layout:
../Week_1_Aisha) or in the bundled copy (week1_deps/, used when this ZIP is run alone).
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def _ensure_week1_on_path() -> None:
    try:
        import src.preprocessing  # noqa: F401
        return
    except ImportError:
        pass
    for cand in (_ROOT.parent / "Week_1_Aisha", _ROOT / "week1_deps"):
        if (cand / "src" / "preprocessing.py").exists():
            sys.path.append(str(cand))
            return
    raise ImportError("Week 1 package 'src' not found (expected ../Week_1_Aisha or ./week1_deps)")


_ensure_week1_on_path()
