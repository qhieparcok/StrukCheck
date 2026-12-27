# Results — Track 01 Everyday Apps

Three synthetic receipts (`samples/`, ground truth in
`samples/ground_truth.json`). No personal data in any image.
Raw model answers are saved verbatim in `results-raw/`; nothing is
edited before validation.

## Live VisionPsy2 run (2026-12-27, local GGUF)

Model `qvac/VisionPsy2-850M-GGUF` q4_k_m-imat + Q8 mmproj, llama.cpp
llama-server b13368, 2 CPU threads, temperature 0, ~30 s per image.
Full commands, hashes and timings: `results-raw/run-summary.txt`.

**Merchant, date, subtotal, tax/discount and total: correct on 3/3**
(clean 150000, blurry 73000, warung 44000) — including the tricky
rotated/blurred/faded pharmacy receipt.

What the model still gets wrong, honestly:

| Case | Model mistake | Final result |
|---|---|---|
| `clean.png` | qty taken from product names (`Beras 5kg` → qty 5, `Telur 10 butir` → qty 10); stray quote in JSON; `line_total` omitted (run 1) | needs_review, line mismatch flagged |
| `blurry.png` **tricky** | `Paracetamol 500mg` → qty 500, `Masker isi 10` → qty 10; unit_price = line total | needs_review, items sum vs subtotal flagged |
| `warung.png` | same qty-from-name pattern; stray quote in JSON (run 1) | needs_review |

Run 2 with a sharpened prompt (qty only from explicit `x2`, always
include `line_total`, discount positive) fixed most quantities
(Beras/Minyak/Paracetamol back to qty 1) and all `line_total`s, but
`Telur 10 butir` / `Masker isi 10` still read as qty 10 and
`Vitamin C x2` still doubles its line total. The validator catches
every one of these by arithmetic cross-check and routes the receipt
to a human instead of booking wrong numbers. That is the product:
local vision for reading, deterministic code for trust.

Two parser repairs came directly from these runs and are covered by
tests: stray quote after a number (`28000"}`) and negative discount
normalisation.

## Pipeline verification (fixture answers, labelled as such)

9 unit tests, all passing (`python3 -m unittest discover -s tests`):
Indonesian/international money parsing, clean + tax receipts validate
ok, a simulated misread total (78000 vs 73000) is caught as
`needs_review`, fenced JSON, CSV export, and the real stray-quote
defect above.

## What we would like Research to improve

- Numbers inside product names (`5kg`, `500mg`, `isi 10`) are the
  model's biggest structured-output weakness at 850M: they leak into
  `qty`. A layout-aware training signal would help every receipt app.
- Per-field unreadable confidence on faded thermal paper, so apps can
  ask for a retake instead of a correction.
