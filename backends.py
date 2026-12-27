"""Vision backends. VisionPsy2 does the reading; everything else is plumbing.

- TransformersBackend: official path, qvac/VisionPsy2-850M, image before
  text, enable_thinking=False (per the hackathon page and model card).
- LlamaCppBackend: local llama-server (GGUF) OpenAI-compatible endpoint,
  for phones / small machines.
- FixtureBackend: recorded answers for tests and the offline demo. It is
  always labelled as a fixture in output; it never pretends to be the model.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import urllib.request
from pathlib import Path

PROMPT = """Read this receipt photo and return ONLY a JSON object, no other text:
{"merchant": string|null, "date": "YYYY-MM-DD"|null, "currency": "IDR",
 "items": [{"name": string, "qty": number, "unit_price": number|null,
            "line_total": number|null}],
 "subtotal": number|null, "tax": number|null, "discount": number|null,
 "total": number|null, "payment_method": string|null}
Use plain numbers without thousand separators. If a field is unreadable,
use null instead of guessing.
qty is ONLY an explicit count like "x2"; numbers inside the product name
(5kg, 2L, 500mg, isi 10) are NOT qty, use qty 1 for those.
line_total is the printed amount for the line; unit_price = line_total / qty.
Always include line_total for every item. discount is a positive number."""


class FixtureBackend:
    name = "fixture (recorded answer, not the model)"

    def __init__(self, fixture_path: str | Path):
        self.answer = Path(fixture_path).read_text(encoding="utf-8")

    def read_receipt(self, image_path: str | Path) -> str:
        return self.answer


class LlamaCppBackend:
    """llama-server with VisionPsy2-850M-GGUF + mmproj, local only."""

    name = "qvac/VisionPsy2-850M-GGUF via llama.cpp (local)"

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        self.base_url = base_url.rstrip("/")

    def read_receipt(self, image_path: str | Path) -> str:
        path = Path(image_path)
        mime = mimetypes.guess_type(path.name)[0] or "image/png"
        b64 = base64.b64encode(path.read_bytes()).decode()
        payload = {
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url",
                     "image_url": {"url": f"data:{mime};base64,{b64}"}},
                    {"type": "text", "text": PROMPT},
                ],
            }],
            "temperature": 0,
            "max_tokens": 768,
        }
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.load(resp)
        return data["choices"][0]["message"]["content"]


class TransformersBackend:
    """Official Transformers path. Imports are lazy so the core app and
    tests run without torch installed."""

    name = "qvac/VisionPsy2-850M via Transformers (local)"

    def __init__(self, model_id: str = "qvac/VisionPsy2-850M"):
        self.model_id = model_id
        self._model = None
        self._processor = None

    def _load(self):
        if self._model is None:
            import torch
            from transformers import AutoProcessor, Qwen3_5ForConditionalGeneration

            self._processor = AutoProcessor.from_pretrained(self.model_id)
            self._model = Qwen3_5ForConditionalGeneration.from_pretrained(
                self.model_id, dtype=torch.bfloat16, device_map="auto")
            self._model.eval()

    def read_receipt(self, image_path: str | Path) -> str:
        import torch
        from PIL import Image

        self._load()
        image = Image.open(image_path).convert("RGB")
        messages = [{
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": PROMPT},
            ],
        }]
        text = self._processor.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True,
            enable_thinking=False)
        inputs = self._processor(
            text=[text], images=[image], return_tensors="pt").to(self._model.device)
        with torch.no_grad():
            out = self._model.generate(
                **inputs, max_new_tokens=768, do_sample=False)
        trimmed = out[:, inputs.input_ids.shape[1]:]
        return self._processor.batch_decode(
            trimmed, skip_special_tokens=True)[0].strip()
