"""Receipt schema, tolerant JSON parsing, and deterministic validation.

VisionPsy2 reads the photo. This module never trusts its arithmetic:
every line item is re-summed and compared with the printed total, so a
misread digit is flagged for human correction instead of silently
entering the books.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict


def parse_amount(value) -> float | None:
    """Parse Indonesian / international money strings.

    'Rp 45.000' -> 45000, '45.000,50' -> 45000.5, '$12.30' -> 12.3,
    '1,250' -> 1250, 45000 -> 45000.0, '' / None -> None.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    s = re.sub(r"(?i)(rp|idr|usd|usdt|\$|€)\.?", "", s).strip()
    s = s.replace(" ", "")
    if not re.search(r"\d", s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-+")
    if "," in s and "." in s:
        # Last separator is the decimal separator.
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        # '45,000' thousands vs '45,50' decimal
        s = s.replace(",", "") if len(tail) == 3 and head else s.replace(",", ".")
    elif s.count(".") >= 1:
        parts = s.split(".")
        # '45.000' / '1.250.000' thousands; '12.30' decimal
        if all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)
    try:
        out = float(s)
    except ValueError:
        return None
    return -out if neg else out


@dataclass
class Item:
    name: str
    qty: float = 1.0
    unit_price: float | None = None
    line_total: float | None = None

    def computed_total(self) -> float | None:
        if self.line_total is not None:
            return self.line_total
        if self.unit_price is not None:
            return self.qty * self.unit_price
        return None


@dataclass
class Receipt:
    merchant: str | None = None
    date: str | None = None
    currency: str = "IDR"
    items: list[Item] = field(default_factory=list)
    subtotal: float | None = None
    tax: float | None = None
    discount: float | None = None
    total: float | None = None
    payment_method: str | None = None
    raw_model_answer: str = ""

    def items_sum(self) -> float | None:
        totals = [i.computed_total() for i in self.items]
        if not totals or any(t is None for t in totals):
            return None
        return sum(totals)

    def expected_total(self) -> float | None:
        base = self.subtotal if self.subtotal is not None else self.items_sum()
        if base is None:
            return None
        return base + (self.tax or 0) - (self.discount or 0)

    def validate(self, tolerance: float = 1.0) -> list[dict]:
        """Return a list of issues; empty means internally consistent."""
        issues: list[dict] = []
        if not self.merchant:
            issues.append({"code": "missing_merchant", "severity": "warn",
                           "message": "Merchant name not read."})
        if not self.date:
            issues.append({"code": "missing_date", "severity": "warn",
                           "message": "Date not read."})
        if not self.items:
            issues.append({"code": "no_items", "severity": "error",
                           "message": "No line items extracted."})
        for i, item in enumerate(self.items):
            if item.unit_price is not None and item.line_total is not None:
                want = item.qty * item.unit_price
                if abs(want - item.line_total) > tolerance:
                    issues.append({
                        "code": "line_mismatch", "severity": "error", "index": i,
                        "message": f"{item.name}: {item.qty:g} x {item.unit_price:g} "
                                   f"= {want:g}, but line total reads {item.line_total:g}."})
            if item.computed_total() is None:
                issues.append({"code": "item_no_price", "severity": "warn", "index": i,
                               "message": f"{item.name}: no price read."})
        items_sum = self.items_sum()
        if items_sum is not None and self.subtotal is not None \
                and abs(items_sum - self.subtotal) > tolerance:
            issues.append({"code": "subtotal_mismatch", "severity": "error",
                           "message": f"Items sum to {items_sum:g}, "
                                      f"subtotal reads {self.subtotal:g}."})
        expected = self.expected_total()
        if expected is not None and self.total is not None \
                and abs(expected - self.total) > tolerance:
            issues.append({"code": "total_mismatch", "severity": "error",
                           "message": f"Expected total {expected:g} "
                                      f"(items/subtotal + tax - discount), "
                                      f"printed total reads {self.total:g}. "
                                      f"Difference {self.total - expected:+g}."})
        if self.total is None:
            issues.append({"code": "missing_total", "severity": "error",
                           "message": "Total not read."})
        return issues

    def to_dict(self) -> dict:
        d = asdict(self)
        d["items_sum"] = self.items_sum()
        d["expected_total"] = self.expected_total()
        d["issues"] = self.validate()
        d["status"] = "needs_review" if any(
            i["severity"] == "error" for i in d["issues"]) else "ok"
        return d


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model answer (fences tolerated)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidate = fence.group(1) if fence else text
    # Repair one observed VisionPsy2 defect: a stray quote after a number
    # before a delimiter, e.g. {"unit_price": 28000"} -> 28000}
    candidate = re.sub(r'(?<=[\s:])(\d+)"(?=\s*[}\]])', r"\1", candidate)
    # Repair literal \n escapes instead of real newlines (observed v2 run).
    if "\\n" in candidate and candidate.count("\n") < 2:
        candidate = candidate.replace("\\n", "\n")
    start = candidate.find("{")
    if start < 0:
        raise ValueError("model answer contains no JSON object")
    depth = 0
    for pos in range(start, len(candidate)):
        if candidate[pos] == "{":
            depth += 1
        elif candidate[pos] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(candidate[start:pos + 1])
    raise ValueError("model answer JSON is truncated")


def receipt_from_model_answer(answer: str) -> Receipt:
    data = extract_json(answer)
    items = []
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        items.append(Item(
            name=str(raw.get("name") or "item").strip(),
            qty=parse_amount(raw.get("qty")) or 1.0,
            unit_price=parse_amount(raw.get("unit_price")),
            line_total=parse_amount(raw.get("line_total")),
        ))
    return Receipt(
        merchant=(str(data["merchant"]).strip() if data.get("merchant") else None),
        date=(str(data["date"]).strip() if data.get("date") else None),
        currency=str(data.get("currency") or "IDR").strip().upper(),
        items=items,
        subtotal=parse_amount(data.get("subtotal")),
        tax=parse_amount(data.get("tax")),
        discount=(abs(parse_amount(data.get("discount")))
                  if parse_amount(data.get("discount")) is not None else None),
        total=parse_amount(data.get("total")),
        payment_method=(str(data["payment_method"]).strip()
                        if data.get("payment_method") else None),
        raw_model_answer=answer,
    )
