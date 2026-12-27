# StrukCheck — receipt photos you can trust

**VisionPsy Hackathon · Track 01 Everyday Apps**

Small shops, food stalls and families in Indonesia still type receipts into
spreadsheets by hand. StrukCheck turns a receipt photo into structured data
with **QVAC VisionPsy2-850M running locally** — then, crucially, it does not
trust the model's arithmetic. Every line item is re-summed and compared with
the printed total. If a digit was misread on a blurry photo, the receipt is
flagged `needs_review` with the exact difference instead of silently entering
the books.

```
photo ──► VisionPsy2-850M (local) ──► JSON ──► deterministic validator
                                                    │            │
                                              status ok    needs_review
                                                    │     (human correction)
                                                    └──► CSV / JSON export
```

## Who it helps

- Warung / small-shop owners digitising daily purchases and sales.
- Families tracking household spending from minimarket receipts.
- Anyone who cannot send financial photos to a cloud OCR service: the model
  runs on-device (GGUF via llama.cpp, or Transformers), no account, no API key.

## What VisionPsy2 does here

VisionPsy2 is the only reader: it sees the photo and returns merchant, date,
items, quantities, prices, subtotal, tax, discount, total and payment method
as JSON (prompt in `strukcheck/backends.py`, image before text,
`enable_thinking=False` as the model card recommends). Everything after that
is deterministic code: Indonesian money parsing (`Rp 45.000`, `45.000,50`),
line/subtotal/total cross-checks, and CSV export.

## Run it

Core app + tests need only Python ≥ 3.10 (Pillow only to regenerate samples):

```bash
python3 -m unittest discover -s tests -v
python3 samples/make_samples.py        # regenerate the 3 sample receipts

# Offline demo with a recorded answer (labelled as fixture, not the model):
python3 -m strukcheck.cli samples/clean.png  --fixture fixtures/clean.json
python3 -m strukcheck.cli samples/blurry.png --fixture fixtures/blurry-misread.json
# second command exits 2: validator catches the misread total
```

With the real model, llama.cpp GGUF path (small machines / phones):

```bash
# download qvac/VisionPsy2-850M-GGUF (q4_k_m-imat + mmproj) from Hugging Face
llama-server -m VisionPsy2-850M-q4_k_m-imat.gguf \
             --mmproj mmproj-VisionPsy2-850M-q8.gguf --port 8080
python3 -m strukcheck.cli samples/clean.png --llama-url http://127.0.0.1:8080 \
        --csv clean.csv --save-answer clean-answer.txt
```

Or the official Transformers path:

```bash
pip install "transformers>=5.9" torch torchvision pillow
python3 -m strukcheck.cli samples/clean.png --transformers
```

## Samples and results

`samples/` holds three synthetic, shareable receipts (no personal data):
a clean minimarket receipt, a warung receipt with 10% tax, and the tricky
case — a rotated, blurred, faded pharmacy receipt. Ground truth is in
`samples/ground_truth.json`; outcomes are reported in `RESULTS.md`,
including what the model got wrong.

## Device / model / prompt

- Model: `qvac/VisionPsy2-850M` (Transformers) or
  `qvac/VisionPsy2-850M-GGUF` q4_k_m-imat + Q8 mmproj (llama.cpp).
- Prompt: fixed JSON schema, plain numbers, `null` instead of guessing
  (full text in `strukcheck/backends.py`).
- Reused: VisionPsy2 weights and its official examples' calling pattern.
  Built for this hackathon: schema, money parser, validator, CLI, samples,
  tests, demo.

## Limits, honestly

- Handwriting, torn paper and extreme glare will still produce `null`s and
  `needs_review` flags — by design, a human confirms those.
- One receipt per photo; multi-page invoices are out of scope.
- Currency defaults to IDR; the parser also handles USD/EUR formats.
