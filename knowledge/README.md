# Knowledge base format

Every `.md` file under `knowledge/` (except this README) is ingested by
`src/muletrace/ingest/knowledge.py`. Target: 40–60 chunks, 8 typologies, 12–15 red flags.

## Front matter (applies to every chunk in the file)

```yaml
---
source: law            # law | guidance | fatf | internal
doc: Luật Phòng, chống rửa tiền 2022
url: https://vbpl.vn/...           # original source
lang: vi               # vi | en  (English parallel files use the same article labels)
typologies: [structuring]          # -> (Chunk)-[:DESCRIBES]->(Typology)
red_flags: [RF-STRUCT]             # -> (Chunk)-[:DEFINES]->(RedFlag)
---
```

## Chunking

- Laws: one chunk per `## Điều N` (or `### Khoản N` when an article is long). The heading
  becomes `Chunk.article`. Aim for 100–300 words.
- `red-flags.md`: one chunk per `## RF-CODE: title` heading; the code in the heading is
  the red flag it DEFINES (front matter `red_flags` is not used there).
- "theo quy định tại Điều X" in the text creates `(Chunk)-[:REFERS_TO]->(Chunk)`.

## Rules

- Verify every legal article against the original text (vbpl.vn or thuvienphapluat.vn)
  before it is cited. Record the URL.
- The 10 million VND biometric threshold comes from a State Bank of Vietnam rule, not
  from the AML Law: cite the actual SBV document.
- FATF material: summarise in your own words with a link. Never copy text verbatim.
- File names: `law-pcrt-2022/dieu-27.vi.md`, `law-pcrt-2022/dieu-27.en.md`,
  `fatf-typologies/structuring.en.md`.
