"""StrukCheck CLI: photo -> structured receipt -> validated export."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

from .backends import FixtureBackend, LlamaCppBackend, TransformersBackend
from .schema import Receipt, receipt_from_model_answer


def receipt_to_csv(receipt: Receipt) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["merchant", "date", "currency", "item", "qty",
                "unit_price", "line_total", "receipt_total", "status"])
    status = receipt.to_dict()["status"]
    for item in receipt.items:
        w.writerow([receipt.merchant, receipt.date, receipt.currency,
                    item.name, item.qty, item.unit_price,
                    item.computed_total(), receipt.total, status])
    return buf.getvalue()


def format_report(receipt: Receipt, backend_name: str, image: str) -> str:
    d = receipt.to_dict()
    lines = [
        f"Image   : {image}",
        f"Reader  : {backend_name}",
        f"Merchant: {receipt.merchant or '(unread)'}",
        f"Date    : {receipt.date or '(unread)'}",
        f"Currency: {receipt.currency}",
        "Items:",
    ]
    for item in receipt.items:
        lines.append(f"  - {item.name} x{item.qty:g} = "
                     f"{item.computed_total() if item.computed_total() is not None else '?'}")
    lines += [
        f"Items sum     : {d['items_sum']}",
        f"Expected total: {d['expected_total']}",
        f"Printed total : {receipt.total}",
        f"Status        : {d['status']}",
    ]
    if d["issues"]:
        lines.append("Issues (human correction needed):")
        lines += [f"  [{i['severity']}] {i['message']}" for i in d["issues"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="strukcheck", description=__doc__)
    ap.add_argument("image", help="receipt photo (png/jpg)")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--fixture", help="recorded model answer file (tests/demo)")
    group.add_argument("--llama-url", nargs="?", const="http://127.0.0.1:8080",
                       help="local llama-server base URL (GGUF)")
    group.add_argument("--transformers", action="store_true",
                       help="run qvac/VisionPsy2-850M with Transformers")
    ap.add_argument("--model", default="qvac/VisionPsy2-850M")
    ap.add_argument("--json", action="store_true", help="print JSON instead of report")
    ap.add_argument("--csv", metavar="PATH", help="also write items CSV to PATH")
    ap.add_argument("--save-answer", metavar="PATH",
                    help="save the raw model answer to PATH (for RESULTS.md)")
    args = ap.parse_args(argv)

    if args.fixture:
        backend = FixtureBackend(args.fixture)
    elif args.llama_url:
        backend = LlamaCppBackend(args.llama_url)
    else:
        backend = TransformersBackend(args.model)

    answer = backend.read_receipt(args.image)
    if args.save_answer:
        Path(args.save_answer).write_text(answer, encoding="utf-8")
    receipt = receipt_from_model_answer(answer)

    if args.csv:
        Path(args.csv).write_text(receipt_to_csv(receipt), encoding="utf-8")
    if args.json:
        out = receipt.to_dict()
        out["backend"] = backend.name
        out["image"] = args.image
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(format_report(receipt, backend.name, args.image))
    return 0 if receipt.to_dict()["status"] == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
