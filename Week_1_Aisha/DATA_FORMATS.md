# Week 1 On-Disk Formats (index_version = 1)

All text files are UTF-8. Index directory layout:
```
manifest.json  lexicon.json  inverted_raw.jsonl  documents.bin  doc_offsets.bin  doc_meta.jsonl
forward/fwd_0000.jsonl ...
```
**manifest.json** `{index_version, tokenizer_version, stage:"week1_raw", barrel_size, doc_count, vocab_size, total_tokens, avg_doc_len, next_dynamic_doc_id, checksums{}, built_at}`

**lexicon.json** `{"index_version":1,"tokenizer_version":"1","size":N,"words":[w0,w1,...]}`  (list index = word_id)

**forward/fwd_NNNN.jsonl** one line per document: `{"d":doc_id,"len":tokens,"t":[[word_id,tf,fields,[positions]],...]}`  (t sorted by word_id)

**inverted_raw.jsonl** one line per word, sorted by word_id: `{"w":word_id,"df":n,"cf":total_tf,"p":[[doc_id,tf,fields,[positions]],...]}` (p sorted by doc_id)

`fields` bit flags: 1 = occurs in title, 2 = occurs in tags. `positions` = up to 32 token indexes in the stream title+tags+body+answers.

**documents.bin** concatenated `zlib(JSON(DocumentRecord))`. **doc_offsets.bin** rows of struct `<IQI` (doc_id u32, offset u64, length u32), sorted by doc_id.

**doc_meta.jsonl** per line: `{"d":id,"t":title,"s":score,"v":views,"a":answers,"g":[tags],"c":iso_date,"len":tokens,"u":author_name,"x":is_dynamic}`

Doc ids = original Stack Exchange question Id; dynamic documents (Week 2) start at 1,000,000,000.

Licence: derived from Stack Exchange data, CC BY-SA 4.0. Only public display names are stored; no e-mails or private profile fields.
The bundled `sample_data/` is original synthetic text written in Stack Exchange XML format (not copied from Stack Exchange).
