"""Shared test helpers: build small indexes (Week 1 pipeline + Week 2 barrels)."""
import xml.etree.ElementTree as ET
from pathlib import Path

import engine  # noqa: F401
from engine.barrels import build_barrels
from shared.config import BuildConfig
from src.index_builder import build_all

DATA = Path(__file__).resolve().parent / "data"


def build_sample_index(out: Path, barrel_size: int = 50) -> Path:
    build_all(DATA / "Posts.xml", DATA / "Users.xml", out, BuildConfig(num_buckets=4))
    build_barrels(out, barrel_size)
    return out


def build_custom_index(out: Path, rows: list[dict], barrel_size: int = 50) -> Path:
    """rows: dicts with Id, Title, Body, Tags, Score, ViewCount, AnswerCount, CreationDate (strings/ints)."""
    root = ET.Element("posts")
    for r in rows:
        a = {"PostTypeId": "1", "Score": "0", "ViewCount": "0", "AnswerCount": "0", "Tags": "",
             "CreationDate": "2015-01-01T00:00:00.000"}
        a.update({k: str(v) for k, v in r.items()})
        ET.SubElement(root, "row", a)
    posts = out.parent / (out.name + "_Posts.xml")
    ET.ElementTree(root).write(posts, encoding="utf-8", xml_declaration=True)
    build_all(posts, None, out, BuildConfig(num_buckets=4))
    build_barrels(out, barrel_size)
    return out
