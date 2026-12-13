"""BarrelManager: selective loading of barrels.

Nothing is loaded at start-up.  For a word we compute  barrel_id = word_id // barrel_size , load only
that barrel's small *directory* (header + 20 bytes per term, ~40 KB for 2000 terms) into an LRU cache,
binary-search the word id in it and do ONE seek + read for exactly that term's postings.
The postings of the other ~thousands of terms in the barrel are never read.
"""
from __future__ import annotations

import bisect
import struct
import threading
from array import array
from collections import OrderedDict
from pathlib import Path

import engine  # noqa: F401
from engine.barrels import DIR_ROW, FORMAT_VERSION, HEADER, MAGIC, barrel_filename, decode_postings
from shared.contracts import Posting
from shared.errors import FormatVersionError, IndexNotFoundError


class _Directory:
    __slots__ = ("word_ids", "offsets", "lengths", "dfs")

    def __init__(self, word_ids, offsets, lengths, dfs):
        self.word_ids, self.offsets, self.lengths, self.dfs = word_ids, offsets, lengths, dfs

    def find(self, word_id: int) -> int:
        i = bisect.bisect_left(self.word_ids, word_id)
        return i if i < len(self.word_ids) and self.word_ids[i] == word_id else -1


class BarrelManager:
    def __init__(self, barrels_dir: Path, barrel_size: int, max_cached: int = 256) -> None:
        self.dir = Path(barrels_dir)
        if not self.dir.is_dir():
            raise IndexNotFoundError(f"barrels directory not found: {self.dir} (run python -m engine.barrels)")
        self.barrel_size = barrel_size
        self.max_cached = max(1, max_cached)
        self._cache: "OrderedDict[int, _Directory | None]" = OrderedDict()
        self._lock = threading.Lock()
        self.directory_loads = 0         # statistics: how many barrel directories were read from disk
        self.term_reads = 0              # statistics: how many posting blobs were read

    # ---- addressing
    def barrel_for(self, word_id: int) -> int:
        return word_id // self.barrel_size

    # ---- directory cache
    def _directory(self, barrel_id: int) -> "_Directory | None":
        with self._lock:
            if barrel_id in self._cache:
                self._cache.move_to_end(barrel_id)
                return self._cache[barrel_id]
        path = self.dir / barrel_filename(barrel_id)
        if not path.exists():
            d = None
        else:
            with open(path, "rb") as fh:
                magic, ver, bid, n = HEADER.unpack(fh.read(HEADER.size))
                if magic != MAGIC or ver != FORMAT_VERSION or bid != barrel_id:
                    raise FormatVersionError(f"bad barrel file {path.name}")
                rows = fh.read(DIR_ROW.size * n)
            wids, offs, lens, dfs = array("I"), array("Q"), array("I"), array("I")
            for w, o, l, df in DIR_ROW.iter_unpack(rows):
                wids.append(w); offs.append(o); lens.append(l); dfs.append(df)
            d = _Directory(wids, offs, lens, dfs)
            self.directory_loads += 1
        with self._lock:
            self._cache[barrel_id] = d
            while len(self._cache) > self.max_cached:
                self._cache.popitem(last=False)
        return d

    # ---- lookups
    def doc_freq(self, word_id: int) -> int:
        d = self._directory(self.barrel_for(word_id))
        if d is None:
            return 0
        i = d.find(word_id)
        return d.dfs[i] if i >= 0 else 0

    def get_term(self, word_id: int):
        """-> (doc_ids, tfs, fields, positions) parallel lists, or None if the word has no postings."""
        bid = self.barrel_for(word_id)
        d = self._directory(bid)
        if d is None:
            return None
        i = d.find(word_id)
        if i < 0:
            return None
        with open(self.dir / barrel_filename(bid), "rb") as fh:
            fh.seek(d.offsets[i])
            data = fh.read(d.lengths[i])
        self.term_reads += 1
        return decode_postings(data, d.dfs[i])

    def get_postings(self, word_id: int) -> list[Posting]:
        """Contract method: postings of one word as Posting objects (empty list if none)."""
        t = self.get_term(word_id)
        if t is None:
            return []
        ids, tfs, fl, pos = t
        return [Posting(ids[i], tfs[i], fl[i], pos[i]) for i in range(len(ids))]

    # ---- whole-vocabulary views (reads directories only, never postings)
    def barrel_ids(self) -> list[int]:
        return sorted(int(p.stem.split("_")[1]) for p in self.dir.glob("barrel_*.bin"))

    def iter_word_df(self):
        for bid in self.barrel_ids():
            d = self._directory(bid)
            for i in range(len(d.word_ids)):
                yield d.word_ids[i], d.dfs[i]

    def total_terms(self) -> int:
        return sum(len(self._directory(b).word_ids) for b in self.barrel_ids())

    def cached_barrels(self) -> list[int]:
        with self._lock:
            return sorted(k for k, v in self._cache.items() if v is not None)
