"""
AI-assisted document matcher.

Matches Purchase Receipts against TK Fresh invoices by comparing document
metadata and line items. The AI is used to align items even when the codes
are different between the two documents.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def _load_dotenv() -> None:
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(env_path):
        env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.exists(env_path):
        return

    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_dotenv()

AZURE_KEY = os.environ.get("AZURE_OPENAI_KEY", "")
AZURE_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
AZURE_API_VER = os.environ.get("AZURE_OPENAI_API_VERSION", "2025-01-01-preview")
AZURE_DEPLOYMENT = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-4.1")


def _norm_text(value: Any) -> str:
    text = str(value or "").lower().strip()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_date(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%m-%d-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _dates_match(left: Any, right: Any) -> bool:
    if not left or not right:
        return True
    ldt = _parse_date(left)
    rdt = _parse_date(right)
    if ldt and rdt:
        return ldt.date() == rdt.date()
    return _norm_text(left) == _norm_text(right)


def _vendor_similarity(a: Any, b: Any) -> float:
    left = set(_norm_text(a).split())
    right = set(_norm_text(b).split())
    if not left or not right:
        return 0.0
    return len(left & right) / max(len(left | right), 1)


def _safe_decimal(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text


def _summarize_tk_invoice(inv: Dict[str, Any], idx: int) -> Dict[str, Any]:
    items = []
    for row in inv.get("line_items") or []:
        items.append(
            {
                "item_code": row.get("item_code", ""),
                "description": row.get("description", ""),
                "pack": row.get("pack", ""),
                "qty_ordered": row.get("qty_ordered", ""),
                "qty_shipped": row.get("qty_shipped", ""),
                "unit_price": _safe_decimal(row.get("unit_price", "")),
                "total": _safe_decimal(row.get("total", "")),
                "brand": row.get("brand", ""),
                "note": row.get("note", ""),
                "voided": row.get("voided", "No"),
            }
        )

    return {
        "candidate_id": f"INV-{idx}",
        "sheet": inv.get("sheet_name") or inv.get("invoice_number") or f"Document {idx}",
        "invoice_number": inv.get("invoice_number", ""),
        "date": inv.get("invoice_date") or inv.get("date") or "",
        "vendor": inv.get("vendor", ""),
        "customer_id": inv.get("customer_id", ""),
        "total_due": _safe_decimal(inv.get("total_due", "")),
        "line_items": items,
    }


def _summarize_receipt(inv: Dict[str, Any]) -> Dict[str, Any]:
    items = []
    for row in inv.get("line_items") or []:
        items.append(
            {
                "item_no": row.get("item_no", ""),
                "description": row.get("description", ""),
                "unit": row.get("unit", ""),
                "received": row.get("received", ""),
                "ordered": row.get("ordered", ""),
                "back_ordered": row.get("back_ordered", ""),
            }
        )

    return {
        "receipt_number": inv.get("receipt_number", ""),
        "receipt_date": inv.get("receipt_date", ""),
        "vendor": inv.get("vendor", ""),
        "vendor_id": inv.get("vendor_id", ""),
        "po_number": inv.get("po_number", ""),
        "po_date": inv.get("po_date", ""),
        "ship_to": inv.get("ship_to", ""),
        "line_items": items,
    }


def _build_match_prompt(receipt: Dict[str, Any], candidates: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    payload = {
        "purchase_receipt": receipt,
        "invoice_candidates": candidates,
        "task": (
            "Choose the single best matching invoice for this purchase receipt. "
            "The item codes may be different, so match rows by product meaning, "
            "description, pack/unit, and quantities. Skip invoices whose date does "
            "not match the receipt date. Return only JSON."
        ),
        "output_schema": {
            "linked": "boolean",
            "best_candidate_id": "string or null",
            "confidence": "integer 0-100",
            "reason": "short explanation",
            "reconciliation_rows": [
                {
                    "receipt_item_no": "string",
                    "receipt_description": "string",
                    "invoice_code": "string",
                    "invoice_description": "string",
                    "invoice_qty": "numeric string, use 0 if missing",
                    "pr_qty": "numeric string, use 0 if missing",
                    "unit": "string",
                    "conversion_note": "string",
                    "status": "MATCH | NOT RECEIVED | PARTIAL | CLOSE MATCH",
                }
            ],
            "ordered_but_not_received": [
                {
                    "invoice_code": "string",
                    "invoice_description": "string",
                    "invoice_qty": "numeric string, use 0 if missing",
                    "pr_qty": "numeric string, use 0 if missing",
                    "unit": "string",
                    "note": "short explanation",
                    "status": "NOT RECEIVED",
                }
            ],
            "totals": {
                "invoice_total_qty": "numeric string",
                "pr_total_qty": "numeric string",
                "unit": "string",
                "status": "MATCH | MISMATCH",
            }
        },
    }

    return [
        {
            "role": "system",
            "content": (
                "You are a strict document matching assistant. "
                "Compare one purchase receipt against invoice candidates and return only valid JSON."
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _parse_json_response(text: str) -> Optional[Dict[str, Any]]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                return None
    return None


def _call_ai_matcher(receipt: Dict[str, Any], candidates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not AZURE_KEY or not AZURE_ENDPOINT:
        logger.warning("Matcher: Azure OpenAI env vars are not configured")
        return None

    try:
        from openai import AzureOpenAI
    except ImportError:
        logger.error("Matcher: openai package not installed")
        return None

    client = AzureOpenAI(
        api_key=AZURE_KEY,
        azure_endpoint=AZURE_ENDPOINT,
        api_version=AZURE_API_VER,
    )

    try:
        response = client.chat.completions.create(
            model=AZURE_DEPLOYMENT,
            messages=_build_match_prompt(receipt, candidates),
            max_tokens=2500,
            temperature=0,
        )
    except Exception as exc:
        logger.error("Matcher: AI request failed: %s", exc)
        return None

    content = response.choices[0].message.content or ""
    return _parse_json_response(content)


def _best_candidate(receipt: Dict[str, Any], invoices: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    receipt_date = receipt.get("receipt_date") or receipt.get("date")
    receipt_vendor = receipt.get("vendor") or receipt.get("vendor_id")

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for idx, inv in enumerate(invoices):
        if inv.get("doc_type") != "tk_fresh_invoice":
            continue
        if not inv.get("line_items"):
            continue

        invoice_date = inv.get("invoice_date") or inv.get("date")
        if receipt_date and invoice_date and not _dates_match(receipt_date, invoice_date):
            continue

        score = 0.0
        if receipt_date and invoice_date and _dates_match(receipt_date, invoice_date):
            score += 3.0
        score += _vendor_similarity(receipt_vendor, inv.get("vendor"))
        score += min(len(inv.get("line_items") or []) / 10.0, 1.0)
        inv["_match_candidate_id"] = f"INV-{idx}"
        inv["_match_candidate_index"] = idx
        scored.append((score, inv))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [inv for _, inv in scored[:5]]


def _num(value: Any) -> float:
    text = str(value or "").strip().replace(",", "")
    if not text:
        return 0.0
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if not m:
        return 0.0
    try:
        return float(m.group(0))
    except ValueError:
        return 0.0


def _find_by_code_or_desc(items: List[Dict[str, Any]], code_keys: Tuple[str, ...], desc_keys: Tuple[str, ...], code: str, desc: str) -> Optional[Dict[str, Any]]:
    code_norm = _norm_text(code)
    desc_norm = _norm_text(desc)
    for item in items:
        item_code = _norm_text(next((item.get(k, "") for k in code_keys), ""))
        item_desc = _norm_text(next((item.get(k, "") for k in desc_keys), ""))
        if code_norm and item_code and code_norm == item_code:
            return item
        if desc_norm and item_desc and desc_norm == item_desc:
            return item
    return None


def _invoice_qty(row: Optional[Dict[str, Any]]) -> float:
    if not row:
        return 0.0
    shipped = _num(row.get("qty_shipped"))
    ordered = _num(row.get("qty_ordered"))
    return shipped if shipped or row.get("qty_shipped") not in (None, "") else ordered


def _pr_qty(row: Optional[Dict[str, Any]]) -> float:
    if not row:
        return 0.0
    received = _num(row.get("received"))
    ordered = _num(row.get("ordered"))
    return received if received or row.get("received") not in (None, "") else ordered


def _build_reconciliation(receipt: Dict[str, Any], invoice: Dict[str, Any], ai_result: Dict[str, Any]) -> Dict[str, Any]:
    receipt_items = receipt.get("line_items") or []
    invoice_items = invoice.get("line_items") or []
    rec_rows: List[Dict[str, Any]] = []
    matched_invoice_codes: set[str] = set()
    matched_receipt_nos: set[str] = set()

    raw_rows = ai_result.get("reconciliation_rows") or ai_result.get("item_matches") or []
    for idx, raw in enumerate(raw_rows):
        receipt_code = str(raw.get("receipt_item_no") or raw.get("receipt_code") or "").strip()
        receipt_desc = str(raw.get("receipt_description") or raw.get("receipt_item_description") or "").strip()
        invoice_code = str(raw.get("invoice_code") or raw.get("item_code") or "").strip()
        invoice_desc = str(raw.get("invoice_description") or raw.get("description") or "").strip()

        receipt_row = _find_by_code_or_desc(receipt_items, ("item_no",), ("description",), receipt_code, receipt_desc)
        invoice_row = _find_by_code_or_desc(invoice_items, ("item_code",), ("description",), invoice_code, invoice_desc)

        inv_qty = _invoice_qty(invoice_row)
        pr_qty = _pr_qty(receipt_row)
        if raw.get("invoice_qty") not in (None, ""):
            inv_qty = _num(raw.get("invoice_qty"))
        if raw.get("pr_qty") not in (None, ""):
            pr_qty = _num(raw.get("pr_qty"))

        unit = str(raw.get("unit") or (receipt_row or {}).get("unit") or (invoice_row or {}).get("pack") or "").strip()
        note = str(raw.get("conversion_note") or raw.get("note") or "").strip()
        status = str(raw.get("status") or "").strip().upper() or ("MATCH" if inv_qty == pr_qty else "PARTIAL")

        rec_rows.append({
            "receipt_item_no": receipt_code or (receipt_row or {}).get("item_no", ""),
            "receipt_description": receipt_desc or (receipt_row or {}).get("description", ""),
            "invoice_code": invoice_code or (invoice_row or {}).get("item_code", ""),
            "invoice_description": invoice_desc or (invoice_row or {}).get("description", ""),
            "invoice_qty": round(inv_qty, 3),
            "pr_qty": round(pr_qty, 3),
            "unit": unit,
            "conversion_note": note,
            "status": status,
        })

        if invoice_code:
            matched_invoice_codes.add(invoice_code)
        if receipt_code:
            matched_receipt_nos.add(receipt_code)

    for row in invoice_items:
        code = str(row.get("item_code", "")).strip()
        if code and code not in matched_invoice_codes and _invoice_qty(row) > 0:
            rec_rows.append({
                "receipt_item_no": "",
                "receipt_description": "",
                "invoice_code": code,
                "invoice_description": row.get("description", ""),
                "invoice_qty": round(_invoice_qty(row), 3),
                "pr_qty": 0,
                "unit": str(row.get("pack", "") or ""),
                "conversion_note": "ordered but not received",
                "status": "NOT RECEIVED",
            })

    invoice_total_qty = round(sum(r["invoice_qty"] for r in rec_rows), 3)
    pr_total_qty = round(sum(r["pr_qty"] for r in rec_rows), 3)
    unit = str((ai_result.get("totals") or {}).get("unit") or "").strip()
    if not unit:
        unit = next((r["unit"] for r in rec_rows if r["unit"]), "")
    totals = {
        "invoice_total_qty": invoice_total_qty,
        "pr_total_qty": pr_total_qty,
        "unit": unit,
        "status": "MATCH" if abs(invoice_total_qty - pr_total_qty) < 0.01 else "MISMATCH",
    }
    if ai_result.get("totals"):
        for key in ("invoice_total_qty", "pr_total_qty", "unit", "status"):
            if ai_result["totals"].get(key) not in (None, ""):
                totals[key] = ai_result["totals"][key]

    ordered_not_received = ai_result.get("ordered_but_not_received") or []
    if not ordered_not_received:
        ordered_not_received = [
            {
                "invoice_code": r["invoice_code"],
                "invoice_description": r["invoice_description"],
                "invoice_qty": r["invoice_qty"],
                "pr_qty": r["pr_qty"],
                "unit": r["unit"],
                "note": r["conversion_note"] or "ordered but not received",
                "status": r["status"],
            }
            for r in rec_rows if r["status"] == "NOT RECEIVED"
        ]

    return {
        "reconciliation_rows": rec_rows,
        "ordered_but_not_received": ordered_not_received,
        "totals": totals,
    }


def _apply_match_result(
    receipt: Dict[str, Any],
    invoice: Dict[str, Any],
    ai_result: Dict[str, Any],
) -> None:
    recon = _build_reconciliation(receipt, invoice, ai_result)
    confidence = ai_result.get("confidence")
    try:
        confidence_int = int(confidence)
    except (TypeError, ValueError):
        confidence_int = 0

    linked = bool(ai_result.get("linked")) and confidence_int >= 70
    if not linked:
        receipt["receipt_match_status"] = "unmatched"
        receipt["discrepancy_report"] = {
            "linked": False,
            "confidence": confidence_int,
            "reason": ai_result.get("reason", ""),
            **recon,
        }
        return

    linked_summary = {
        "linked": True,
        "invoice_number": invoice.get("invoice_number", ""),
        "invoice_date": invoice.get("invoice_date") or invoice.get("date") or "",
        "receipt_number": receipt.get("receipt_number", ""),
        "receipt_date": receipt.get("receipt_date") or receipt.get("date") or "",
        "sheet": invoice.get("sheet_name") or invoice.get("invoice_number") or "",
        "confidence": confidence_int,
        "reason": ai_result.get("reason", ""),
        "best_candidate_id": ai_result.get("best_candidate_id", ""),
        **recon,
    }
    receipt["receipt_match_status"] = "linked"
    receipt["linked_invoice"] = linked_summary
    receipt["discrepancy_report"] = linked_summary
    invoice["linked_purchase_receipt"] = {
        "linked": True,
        "invoice_number": invoice.get("invoice_number", ""),
        "invoice_date": invoice.get("invoice_date") or invoice.get("date") or "",
        "receipt_number": receipt.get("receipt_number", ""),
        "receipt_date": receipt.get("receipt_date") or receipt.get("date") or "",
        "confidence": confidence_int,
        "reason": ai_result.get("reason", ""),
        "best_candidate_id": ai_result.get("best_candidate_id", ""),
        **recon,
    }


def attach_ai_receipt_matches(invoices: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Match purchase receipts to TK Fresh invoices using AI.

    The function mutates the invoice list in place and also returns it for
    convenience.
    """
    if not invoices:
        return invoices

    receipts = [inv for inv in invoices if inv.get("doc_type") == "purchase_receipt"]
    if not receipts:
        return invoices

    for receipt in receipts:
        if not receipt.get("line_items"):
            receipt["receipt_match_status"] = "unmatched"
            continue

        candidates = _best_candidate(receipt, invoices)
        if not candidates:
            receipt["receipt_match_status"] = "unmatched"
            receipt["discrepancy_report"] = {
                "linked": False,
                "confidence": 0,
                "reason": "No invoice candidate with a matching date was found",
                "item_matches": [],
                "missing_in_pr": [],
                "missing_in_invoice": [],
            }
            continue

        receipt_summary = _summarize_receipt(receipt)
        candidate_summaries = [ _summarize_tk_invoice(inv, inv.get("_match_candidate_index", idx)) for idx, inv in enumerate(candidates) ]

        ai_result = _call_ai_matcher(receipt_summary, candidate_summaries)
        if not ai_result:
            receipt["receipt_match_status"] = "unmatched"
            receipt["discrepancy_report"] = {
                "linked": False,
                "confidence": 0,
                "reason": "AI matcher unavailable or failed",
                "item_matches": [],
                "missing_in_pr": [],
                "missing_in_invoice": [],
            }
            continue

        chosen_id = str(ai_result.get("best_candidate_id") or "").strip()
        target_invoice = next((inv for inv in candidates if inv.get("_match_candidate_id") == chosen_id), None)
        if target_invoice is None and candidates:
            target_invoice = candidates[0]

        if target_invoice is None:
            receipt["receipt_match_status"] = "unmatched"
            receipt["discrepancy_report"] = {
                "linked": False,
                "confidence": int(ai_result.get("confidence") or 0),
                "reason": ai_result.get("reason", ""),
                "item_matches": ai_result.get("item_matches") or [],
                "missing_in_pr": ai_result.get("missing_in_pr") or [],
                "missing_in_invoice": ai_result.get("missing_in_invoice") or [],
            }
            continue

        _apply_match_result(receipt, target_invoice, ai_result)

    for inv in invoices:
        inv.pop("_match_candidate_id", None)
        inv.pop("_match_candidate_index", None)

    return invoices
