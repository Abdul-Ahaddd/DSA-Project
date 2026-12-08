"""Print the top results for a list of queries:  python scripts/demo_queries.py data/index "git merge" "singleton pattern" """
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.search_engine import EngineConfig, SearchEngine  # noqa: E402

eng = SearchEngine(Path(sys.argv[1]), EngineConfig(persist_delta=False))
for q in sys.argv[2:]:
    r = eng.search(q, page_size=5)
    print(f"\n=== {q!r}: {r.total_hits} hits, {r.took_ms} ms, barrels {r.barrels_loaded}")
    for h in r.hits:
        print(f"  {h.score:8.3f}  {h.title[:80]}  | tags={','.join(h.tags[:4])} views={h.view_count}")
