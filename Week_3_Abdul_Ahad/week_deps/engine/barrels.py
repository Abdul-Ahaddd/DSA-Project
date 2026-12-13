"""Barrels: the inverted index split into small binary files, range-partitioned by word id.

    barrel_id = word_id // barrel_size          (barrel_size comes from manifest.json, default 2000)

Because ids are dense and assigned in first-seen order, barrel k holds the words with ids in
[k*size, (k+1)*size).  New words get new (larger) ids, so a new barrel simply appears - nothing is
re-hashed and old barrels never move  (=> "support future index expansion").

FILE FORMAT  barrels/barrel_NNNN.bin   (little endian)
  header     : magic b"BRL1" | version u16 | barrel_id u32 | term_count u32          (14 bytes)
  directory  : term_count rows, sorted by word_id: word_id u32 | offset u64 | length u32 | df u32   (20 bytes each)
               (offset is absolute within the file)  -> binary search, then ONE seek + read per term
  postings   : for each term, df postings, each = varints:
               doc_id delta (first one from 0) | tf | fields | n_positions | position deltas (first absolute)
Varint = LEB128 (7 bits per byte, high bit = "more bytes follow").
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import time
from pathlib import Path

import engine  # noqa: F401  (puts Week 1 on sys.path)
from shared.config import BARRELS_DIR, BARREL_SIZE, INDEX_VERSION, INVERTED_RAW_FILE, MANIFEST_FILE
from shared.errors import FormatVersionError, IndexNotFoundError
from src.inverted_index import iter_inverted_raw

MAGIC = b"BRL1"
FORMAT_VERSION = 1
HEADER = struct.Struct("<4sHII")
DIR_ROW = struct.Struct("<IQII")


def barrel_filename(barrel_id: int) -> str:
    return f"barrel_{barrel_id:04d}.bin"


# ----------------------------------------------------------------------------- varint codec
def _put(out: bytearray, v: int) -> None:
    while v >= 128:
        out.append((v & 127) | 128)
        v >>= 7
    out.append(v)


def _get(buf: bytes, pos: int) -> tuple[int, int]:
    """Slow path (multi-byte varint). Returns (value, new_pos)."""
    b = buf[pos]
    pos += 1
    v = b & 127
    shift = 7
    while b & 128:
        b = buf[pos]
        pos += 1
        v |= (b & 127) << shift
        shift += 7
    return v, pos


def encode_postings(postings: list) -> bytes:
    """postings: [[doc_id, tf, fields, [positions]], ...] sorted by doc_id -> bytes."""
    out = bytearray()
    prev = 0
    for doc_id, tf, fields, positions in postings:
        _put(out, doc_id - prev)
        prev = doc_id
        _put(out, tf)
        _put(out, fields)
        _put(out, len(positions))
        last = 0
        for p in positions:
            _put(out, p - last)
            last = p
    return bytes(out)


def decode_postings(buf: bytes, df: int) -> tuple[list, list, list, list]:
    """bytes -> (doc_ids, tfs, fields, positions) as four parallel lists (hot path, hand-inlined)."""
    doc_ids, tfs, fields, positions = [0] * df, [0] * df, [0] * df, [None] * df
    pos = 0
    doc = 0
    for i in range(df):
        b = buf[pos]
        if b < 128:
            pos += 1
            doc += b
        else:
            d, pos = _get(buf, pos)
            doc += d
        doc_ids[i] = doc
        b = buf[pos]
        if b < 128:
            pos += 1
            tfs[i] = b
        else:
            tfs[i], pos = _get(buf, pos)
        fields[i] = buf[pos]          # fields is 0..3, always one byte
        pos += 1
        n = buf[pos]                  # <= 32 positions, always one byte
        pos += 1
        plist = [0] * n
        last = 0
        for j in range(n):
            b = buf[pos]
            if b < 128:
                pos += 1
                last += b
            else:
                d, pos = _get(buf, pos)
                last += d
            plist[j] = last
        positions[i] = plist
    return doc_ids, tfs, fields, positions


# ----------------------------------------------------------------------------- writing
def _write_barrel(path: Path, barrel_id: int, terms: list[tuple[int, int, bytes]]) -> int:
    """terms: [(word_id, df, encoded_bytes)] sorted by word_id. Written to tmp then os.replace (atomic)."""
    base = HEADER.size + DIR_ROW.size * len(terms)
    rows, offset = bytearray(), base
    for wid, df, data in terms:
        rows += DIR_ROW.pack(wid, offset, len(data), df)
        offset += len(data)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as fh:
        fh.write(HEADER.pack(MAGIC, FORMAT_VERSION, barrel_id, len(terms)))
        fh.write(rows)
        for _, _, data in terms:
            fh.write(data)
    os.replace(tmp, path)
    return offset


def build_barrels(index_dir: Path, barrel_size: int = BARREL_SIZE) -> dict:
    """Stream inverted_raw.jsonl (sorted by word id) into barrel files.  RAM = one barrel's postings."""
    index_dir = Path(index_dir)
    raw = index_dir / INVERTED_RAW_FILE
    if not raw.exists():
        raise IndexNotFoundError(f"{raw} not found - run the Week 1 index builder first")
    manifest_path = index_dir / MANIFEST_FILE
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("index_version") != INDEX_VERSION:
        raise FormatVersionError("index_version mismatch")
    out_dir = index_dir / BARRELS_DIR
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("barrel_*"):
        old.unlink()
    t0 = time.perf_counter()
    sizes: dict[str, int] = {}
    current, terms, n_terms, n_postings = -1, [], 0, 0
    for rec in iter_inverted_raw(raw):
        b = rec["w"] // barrel_size
        if b != current:
            if terms:
                sizes[barrel_filename(current)] = _write_barrel(out_dir / barrel_filename(current), current, terms)
            current, terms = b, []
        terms.append((rec["w"], rec["df"], encode_postings(rec["p"])))
        n_terms += 1
        n_postings += rec["df"]
    if terms:
        sizes[barrel_filename(current)] = _write_barrel(out_dir / barrel_filename(current), current, terms)
    manifest.update({"stage": "week2_barrels", "barrel_size": barrel_size, "barrel_count": len(sizes),
                     "barrel_bytes": sum(sizes.values())})
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"barrels": len(sizes), "terms": n_terms, "postings": n_postings,
            "barrel_bytes": sum(sizes.values()), "seconds": round(time.perf_counter() - t0, 2)}


def verify_barrels(index_dir: Path) -> list[str]:
    """Compare every barrel term with inverted_raw.jsonl (streaming). Returns a list of errors."""
    from engine.barrel_manager import BarrelManager
    index_dir = Path(index_dir)
    manifest = json.loads((index_dir / MANIFEST_FILE).read_text(encoding="utf-8"))
    size = manifest["barrel_size"]
    bm = BarrelManager(index_dir / BARRELS_DIR, size)
    errors, seen = [], 0
    for rec in iter_inverted_raw(index_dir / INVERTED_RAW_FILE):
        seen += 1
        got = bm.get_term(rec["w"])
        if got is None:
            errors.append(f"word {rec['w']} missing from barrel {rec['w'] // size}")
            continue
        ids, tfs, fl, pos = got
        exp = rec["p"]
        if (len(ids) != rec["df"] or ids != [p[0] for p in exp] or tfs != [p[1] for p in exp]
                or fl != [p[2] for p in exp] or pos != [p[3] for p in exp]):
            errors.append(f"word {rec['w']}: postings differ from inverted_raw")
        if bm.doc_freq(rec["w"]) != rec["df"]:
            errors.append(f"word {rec['w']}: directory df mismatch")
        if len(errors) > 20:
            break
    if seen != bm.total_terms():
        errors.append(f"term count mismatch: raw={seen} barrels={bm.total_terms()}")
    return errors


def main() -> None:
    ap = argparse.ArgumentParser(description="Partition inverted_raw.jsonl into barrel files")
    ap.add_argument("--index", required=True, type=Path)
    ap.add_argument("--barrel-size", type=int, default=BARREL_SIZE)
    ap.add_argument("--verify", action="store_true", help="re-read every barrel and compare with inverted_raw.jsonl")
    a = ap.parse_args()
    print(json.dumps(build_barrels(a.index, a.barrel_size), indent=2))
    if a.verify:
        errs = verify_barrels(a.index)
        print("VERIFY OK: barrels match inverted_raw.jsonl" if not errs else "\n".join(errs))
        raise SystemExit(1 if errs else 0)


if __name__ == "__main__":
    main()
