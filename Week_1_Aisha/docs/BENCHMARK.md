# Week 1 build benchmark (SYNTHETIC data, measured)

| Item | Value |
|---|---|
| Data | synthetic Stack-Exchange-format XML from `scripts/generate_synthetic.py --docs 30000` (168 MB Posts.xml, avg ~600 tokens/doc, Zipf vocabulary of 30k words) |
| Hardware | 1 vCPU, 4 GB RAM, Linux container, Python 3.12.3 |
| Documents / tokens / postings | 30,000 / 18,109,461 / 11,044,721 |
| Build time | 104 s (chunk 5000) / 110 s (chunk 1000) |
| Peak RSS | **446 MB** with `inverted_chunk_docs=5000`; **120 MB** with `inverted_chunk_docs=1000` (the new default) |
| Reproducibility | two builds, and builds with different chunk sizes, produce byte-identical `inverted_raw.jsonl` (same SHA-256) |
| Output size | forward 199 MB, inverted_raw 210 MB, documents.bin 44 MB (zlib), lexicon 0.4 MB |

Limitations of this measurement
* Synthetic text only validates scalability and memory. Real-data quirks are covered only by the hand-written sample.
* The real 64,407-question dump has NOT yet been run: **no claim is made about it**. Linear extrapolation suggests ~4 min and similar memory, but this is an estimate, not a measurement.
* Memory is bounded by `inverted_chunk_docs` (inverted chunk) and by dataset size / `num_buckets` (XML join bucket); it does not grow with total dataset size.
