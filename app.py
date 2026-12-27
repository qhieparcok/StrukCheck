"""Tiny local web UI (stdlib only): upload a receipt, see the verdict.

Usage:
  python3 -m strukcheck.app --llama-url http://127.0.0.1:8080
  python3 -m strukcheck.app --fixture fixtures/clean.json   # offline demo
Then open http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import html
import json
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .backends import FixtureBackend, LlamaCppBackend
from .cli import format_report
from .schema import receipt_from_model_answer

PAGE = """<!doctype html><meta charset="utf-8"><title>StrukCheck</title>
<body style="font-family:system-ui;max-width:720px;margin:40px auto;padding:0 16px">
<h1>StrukCheck</h1>
<p>Receipt photo &rarr; VisionPsy2 (local) &rarr; arithmetic-checked data.</p>
<form method="post" enctype="multipart/form-data">
<input type="file" name="photo" accept="image/*" required>
<button>Check receipt</button></form>
<pre style="background:#111;color:#eee;padding:16px;border-radius:8px;overflow:auto">{result}</pre>
</body>"""


def make_handler(backend):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def do_GET(self):
            self._send(PAGE.format(result="Waiting for a receipt photo."))

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            # Minimal multipart extraction: first file part's bytes.
            head, _, rest = body.partition(b"\r\n\r\n")
            data = rest.rsplit(b"\r\n--", 1)[0]
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
                fh.write(data)
                tmp = fh.name
            try:
                answer = backend.read_receipt(tmp)
                receipt = receipt_from_model_answer(answer)
                report = format_report(receipt, backend.name, "uploaded photo")
                report += "\n\nJSON:\n" + json.dumps(
                    receipt.to_dict(), indent=2, ensure_ascii=False)
            except Exception as exc:  # show, don't crash the demo
                report = f"Could not read that photo: {exc}"
            finally:
                Path(tmp).unlink(missing_ok=True)
            self._send(PAGE.format(result=html.escape(report)))

        def _send(self, page: str):
            raw = page.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--fixture")
    group.add_argument("--llama-url", nargs="?", const="http://127.0.0.1:8080")
    args = ap.parse_args()
    backend = FixtureBackend(args.fixture) if args.fixture \
        else LlamaCppBackend(args.llama_url)
    print(f"StrukCheck UI on http://127.0.0.1:{args.port}  reader: {backend.name}")
    HTTPServer(("127.0.0.1", args.port), make_handler(backend)).serve_forever()


if __name__ == "__main__":
    main()
