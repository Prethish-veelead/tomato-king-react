"""
Excel writer (v4).

Layout for ALL sheet types (TK Fresh + Purchase Receipts):
  1. Title bar (blue)
  2. Line items table FIRST (blue column headers, auto-detected columns)
  3. Document Details section BELOW the table
  4. Signature image

Other features:
  • Dynamic column detection — no hardcoded column lists
  • "Not available" for missing fields (italic grey)
  • Currency-formatted Total Due / Subtotal (e.g. CAD 1,071.00)
  • Voided rows highlighted red in table
  • Raw OCR text NOT included (removed)
  • Summary sheet: stats block + rich document table with match status
"""
from __future__ import annotations

import re
import tempfile
from typing import List, Dict, Any, Optional

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ── Styling constants ─────────────────────────────────────────────────────────

FONT_NAME   = "Arial"
BLUE        = "0078D4"   # Microsoft blue
LIGHT_BLUE  = "DEEBF7"  # stats block background
GREY_FILL   = "F3F2F1"
GREY_DARK   = "E1DFDD"
RED_FILL    = "FFE0E0"
GREEN_FILL  = "E2EFDA"
AMBER_FILL  = "FFF2CC"

HEADER_FILL    = PatternFill("solid", fgColor=BLUE)
HEADER_FONT    = Font(name=FONT_NAME, bold=True, color="FFFFFF", size=11)
TITLE_FONT     = Font(name=FONT_NAME, bold=True, size=13, color="FFFFFF")
LABEL_FONT     = Font(name=FONT_NAME, bold=True, size=10)
BODY_FONT      = Font(name=FONT_NAME, size=10)
ITALIC_FONT    = Font(name=FONT_NAME, italic=True, size=9, color="666666")
LABEL_FILL     = PatternFill("solid", fgColor=GREY_FILL)
STATS_FILL     = PatternFill("solid", fgColor=LIGHT_BLUE)
VOIDED_FILL    = PatternFill("solid", fgColor=RED_FILL)
MATCH_FILL     = PatternFill("solid", fgColor=GREEN_FILL)
MISMATCH_FILL  = PatternFill("solid", fgColor=AMBER_FILL)
AI_FILL        = PatternFill("solid", fgColor="FFFACD")   # light yellow = AI-filled cell
AI_LOW_FILL    = PatternFill("solid", fgColor="FFE0E0")   # light red   = AI-filled but low confidence

BORDER = Border(
    left=Side(style="thin",   color="CCCCCC"),
    right=Side(style="thin",  color="CCCCCC"),
    top=Side(style="thin",    color="CCCCCC"),
    bottom=Side(style="thin", color="CCCCCC"),
)

# ── Dynamic column detection ─────────────────────────────────────────────────
# Keys to never show as line-item columns (internal fields)
_SKIP_KEYS = {"raw_text", "signature_image", "pages", "doc_type", "all_lines",
              "page_images", "page_texts", "id_hint", "tsv", "image", "size",
              "source_pdf", "lines"}

# Friendly display names for known keys
_FRIENDLY = {
    "item_code":    "Item Code",
    "item_no":      "Item No",
    "qty_ordered":  "Qty Ordered",
    "qty_shipped":  "Qty Shipped",
    "description":  "Description",
    "pack":         "Pack",
    "unit_price":   "Unit Price",
    "total":        "Total",
    "brand":        "Brand",
    "note":         "Note",
    "voided":       "Voided",
    "unit":         "Unit",
    "received":     "Received",
    "ordered":      "Ordered",
    "back_ordered": "Back Ordered",
}

# Column display order — keys listed here appear first, in this order
_PREFERRED_ORDER = [
    "item_code", "item_no",
    "qty_ordered", "qty_shipped", "received", "ordered", "back_ordered",
    "description", "pack", "unit", "unit_price", "total",
    "brand", "note", "voided",
]

# Default column widths for known keys
_COL_WIDTHS = {
    "item_code": 16, "item_no": 12,
    "qty_ordered": 12, "qty_shipped": 12,
    "received": 10, "ordered": 10, "back_ordered": 12,
    "description": 38, "pack": 14,
    "unit": 8, "unit_price": 12, "total": 12,
    "brand": 18, "note": 30, "voided": 9,
}


def _detect_columns(line_items: List[Dict[str, Any]]) -> List[tuple]:
    """Return [(key, friendly_name, width), ...] from actual data keys.

    Ordering:  preferred-order keys first, then any extras alphabetically.
    All keys from every item are included so no column is ever missing.
    """
    if not line_items:
        return []

    # Collect every key across all items
    all_keys: set = set()
    for item in line_items:
        all_keys.update(k for k in item if k not in _SKIP_KEYS)

    # Sort: preferred order first, then leftovers alphabetically
    ordered = [k for k in _PREFERRED_ORDER if k in all_keys]
    extras  = sorted(all_keys - set(ordered))
    final   = ordered + extras

    cols = []
    for key in final:
        friendly = _FRIENDLY.get(key) or key.replace("_", " ").title()
        # Auto-width: max of default width or longest value across all items
        default_w = _COL_WIDTHS.get(key, 14)
        max_val_len = max(
            (len(str(item.get(key) or "")) for item in line_items),
            default=0
        )
        width = min(max(default_w, max_val_len + 2), 50)
        cols.append((key, friendly, width))

    return cols

TK_HEADER_FIELDS = [
    ("Invoice Number",  "invoice_number"),
    ("Invoice Date",    "invoice_date"),
    ("Salesman",        "salesman"),
    ("Customer ID",     "customer_id"),
    ("Territory",       "territory"),
    ("Delivery Slip",   "delivery_slip"),
    ("PO Number",       "po_number"),
    ("Terms",           "terms"),
    ("Vendor",          "vendor"),
    ("Bill To",         "bill_to"),
    ("Ship To",         "ship_to"),
    ("Currency",        "currency"),
    ("Subtotal",        "subtotal"),
    ("Total Due",       "total_due"),
    ("HST/GST Number",  "hst_gst_number"),
    ("Source Pages",    "_pages"),
]

PR_HEADER_FIELDS = [
    ("Purchase Receipt Number", "receipt_number"),
    ("Purchase Receipt Date",   "receipt_date"),
    ("PO Number",               "po_number"),
    ("PO Date",                 "po_date"),
    ("Vendor ID",               "vendor_id"),
    ("Vendor (Purchase From)",  "vendor"),
    ("Ship To",                 "ship_to"),
    ("Source Pages",            "_pages"),
]


# ── Public API ────────────────────────────────────────────────────────────────

def write_invoices_to_excel(invoices: List[Dict[str, Any]], output_path: str) -> None:
    wb = Workbook()
    wb.remove(wb.active)

    # Build summary last (needs totals from all sheets)
    summary_ws = wb.create_sheet("Summary")

    doc_rows = []
    for idx, inv in enumerate(invoices, start=1):
        sheet_name = _sheet_name(idx, inv)
        ws = wb.create_sheet(sheet_name)
        _write_invoice_sheet(ws, inv, idx)

        # Collect data for summary row
        from invoice_parser import validate_totals  # local import to avoid circular
        v = validate_totals(inv) if inv.get("doc_type") == "tk_fresh_invoice" else {}
        doc_rows.append({
            "sheet":       sheet_name,
            "doc_type":    inv.get("doc_type", "generic"),
            "doc_num":     inv.get("invoice_number") or inv.get("receipt_number") or "",
            "date":        inv.get("invoice_date") or inv.get("receipt_date") or "",
            "vendor":      inv.get("vendor", ""),
            "bill_to":     inv.get("bill_to", "") or inv.get("ship_to", ""),
            "total_print": inv.get("total_due") or "",
            "total_calc":  f"{v.get('calculated', ''):,.2f}" if v else "",
            "match":       v.get("match"),
            "diff":        v.get("diff"),
            "currency":    inv.get("currency", ""),
            "signature":   "Yes" if inv.get("signature_image") else "No",
            "pages":       ", ".join(str(p) for p in inv.get("pages", [])),
            "n_items":     len(inv.get("line_items") or []),
            "n_voided":    sum(1 for it in (inv.get("line_items") or []) if it.get("voided") == "Yes"),
            "linked_doc":  (inv.get("linked_invoice", {}) or {}).get("invoice_number")
                            or (inv.get("linked_purchase_receipt", {}) or {}).get("receipt_number")
                            or "",
            "link_conf":   (
                            (inv.get("linked_invoice", {}) or {}).get("confidence")
                            if (inv.get("linked_invoice", {}) or {}).get("confidence") is not None
                            else (inv.get("linked_purchase_receipt", {}) or {}).get("confidence")
                            if (inv.get("linked_purchase_receipt", {}) or {}).get("confidence") is not None
                            else ""
                            ),
            "link_reason": (inv.get("linked_invoice", {}) or {}).get("reason")
                            or (inv.get("linked_purchase_receipt", {}) or {}).get("reason")
                            or "",
            "link_status": inv.get("receipt_match_status") or ("linked" if inv.get("linked_invoice") or inv.get("linked_purchase_receipt") else ""),
        })

    _write_summary(summary_ws, invoices, doc_rows)

    recon_rows = _collect_reconciliation_groups(invoices)
    if recon_rows:
        recon_ws = wb.create_sheet("Reconciliation")
        _write_reconciliation_sheet(recon_ws, recon_rows)

    _autosize(summary_ws)
    wb.save(output_path)


# ── Summary sheet ─────────────────────────────────────────────────────────────

def _write_summary(ws, invoices: List[Dict[str, Any]], doc_rows: List[Dict]) -> None:
    """New summary: stats block at top, rich document table below."""

    # ── Stats block ───────────────────────────────────────────────────────────
    total_pages    = sum(len(inv.get("pages") or []) for inv in invoices)
    tk_count       = sum(1 for d in doc_rows if d["doc_type"] == "tk_fresh_invoice")
    pr_count       = sum(1 for d in doc_rows if d["doc_type"] == "purchase_receipt")
    tk_items       = sum(d["n_items"] for d in doc_rows if d["doc_type"] == "tk_fresh_invoice")
    pr_items       = sum(d["n_items"] for d in doc_rows if d["doc_type"] == "purchase_receipt")
    voided_total   = sum(d["n_voided"] for d in doc_rows)
    sig_count      = sum(1 for inv in invoices if inv.get("signature_image"))
    mismatches     = sum(1 for d in doc_rows if d["match"] is False)

    stats = [
        ("Total PDF pages processed",                   total_pages, "All scanned images — OCR applied"),
        ("TK Fresh Produce invoices",                   tk_count,    "Scanned — OCR extracted"),
        ("Purchase Receipts",                           pr_count,    "Scanned — OCR extracted"),
        ("Invoice line items extracted",                tk_items,    "Regex parsed from OCR output"),
        ("Purchase Receipt line items extracted",       pr_items,    "Regex parsed from OCR output"),
        ("Voided / struck-through rows",                voided_total,"Flagged red in sheets, excluded from totals"),
        ("Signatures detected",                         sig_count,   "Embedded in individual sheets"),
        ("Total / Calculated mismatches",               mismatches,  "See ⚠️ rows in document table below"),
    ]

    # Title
    ws.cell(row=1, column=1, value="📊 Extraction Summary").font = TITLE_FONT
    ws.cell(row=1, column=1).fill = HEADER_FILL
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=4)
    ws.row_dimensions[1].height = 22

    # Stats table header
    for col, hdr in enumerate(["Metric", "Count", "Notes"], start=1):
        c = ws.cell(row=2, column=col, value=hdr)
        c.font   = LABEL_FONT
        c.fill   = STATS_FILL
        c.border = BORDER
        c.alignment = Alignment(vertical="center", horizontal="left")

    for i, (metric, count, notes) in enumerate(stats, start=3):
        ws.cell(row=i, column=1, value=metric).font  = BODY_FONT
        ws.cell(row=i, column=1).fill   = STATS_FILL
        ws.cell(row=i, column=1).border = BORDER
        ws.cell(row=i, column=2, value=count).font   = Font(name=FONT_NAME, bold=True, size=10)
        ws.cell(row=i, column=2).fill   = STATS_FILL
        ws.cell(row=i, column=2).border = BORDER
        ws.cell(row=i, column=2).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=i, column=3, value=notes).font   = ITALIC_FONT
        ws.cell(row=i, column=3).fill   = STATS_FILL
        ws.cell(row=i, column=3).border = BORDER

    # ── Document table ────────────────────────────────────────────────────────
    doc_table_row = len(stats) + 4   # leave a gap after stats block

    doc_headers = [
        "Sheet", "Doc Type", "Doc #", "Date", "Vendor",
        "Bill To / Ship To", "Printed Total", "Calculated Total",
        "✅ / ⚠️", "Diff", "Currency", "Signature",
        "Line Items", "Voided", "Source Pages", "Linked Doc", "Link Conf", "Link Status",
    ]
    for col_idx, hdr in enumerate(doc_headers, start=1):
        c = ws.cell(row=doc_table_row, column=col_idx, value=hdr)
        c.font   = HEADER_FONT
        c.fill   = HEADER_FILL
        c.border = BORDER
        c.alignment = Alignment(horizontal="left", vertical="center")

    ws.freeze_panes = ws.cell(row=doc_table_row + 1, column=1)

    for row_offset, d in enumerate(doc_rows):
        row = doc_table_row + 1 + row_offset
        values = [
            d["sheet"], d["doc_type"].replace("_", " ").title(), d["doc_num"],
            d["date"], d["vendor"], d["bill_to"],
            d["total_print"], d["total_calc"],
            ("✅ Match" if d["match"] is True
             else "⚠️ Mismatch" if d["match"] is False
             else "—"),
            f"{d['diff']:,.2f}" if d["diff"] is not None else "",
            d["currency"], d["signature"],
            d["n_items"], d["n_voided"], d["pages"], d["linked_doc"], d["link_conf"], d["link_status"],
        ]
        for col_idx, val in enumerate(values, start=1):
            c = ws.cell(row=row, column=col_idx, value=val)
            c.font   = BODY_FONT
            c.border = BORDER
            c.alignment = Alignment(vertical="top", wrap_text=True)

        # Colour-code the match column
        match_cell = ws.cell(row=row, column=9)
        if d["match"] is True:
            match_cell.fill = MATCH_FILL
        elif d["match"] is False:
            match_cell.fill = MISMATCH_FILL

    # Column widths for summary
    col_widths = [22, 20, 14, 12, 28, 28, 16, 16, 14, 8, 10, 10, 11, 8, 14, 16, 10, 12]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Stats block column widths
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 8
    ws.column_dimensions["C"].width = 45


def _collect_reconciliation_groups(invoices: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: List[Dict[str, Any]] = []
    for inv in invoices:
        match = inv.get("linked_invoice") or inv.get("linked_purchase_receipt") or {}
        if not match.get("linked"):
            continue
        groups.append({
            "invoice_number": match.get("invoice_number") or inv.get("invoice_number", ""),
            "receipt_number": match.get("receipt_number") or inv.get("receipt_number", ""),
            "date": match.get("invoice_date") or match.get("receipt_date") or inv.get("date") or inv.get("invoice_date") or inv.get("receipt_date") or "",
            "confidence": match.get("confidence", 0),
            "reason": match.get("reason", ""),
            "rows": match.get("reconciliation_rows") or [],
            "totals": match.get("totals") or {},
            "missing": match.get("ordered_but_not_received") or [],
        })
    return groups


def _write_reconciliation_sheet(ws, groups: List[Dict[str, Any]]) -> None:
    ws.cell(row=1, column=1, value="Item Reconciliation").font = TITLE_FONT
    ws.cell(row=1, column=1).fill = HEADER_FILL
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)
    ws.row_dimensions[1].height = 22

    r = 3
    headers = ["Item", "Invoice Qty", "PR Qty", "Unit", "Status", "Note", "Invoice #", "Receipt #", "Date"]

    for group in groups:
        left = group["invoice_number"] or "Invoice"
        right = group["receipt_number"] or "Receipt"
        ws.cell(row=r, column=1, value=f"{left}  <->  {right}").font = Font(
            name=FONT_NAME, bold=True, size=11
        )
        ws.cell(row=r + 1, column=1, value=f"Match confidence: {group['confidence']}%").font = ITALIC_FONT
        r += 2

        for col_idx, hdr in enumerate(headers, start=1):
            c = ws.cell(row=r, column=col_idx, value=hdr)
            c.font = HEADER_FONT
            c.fill = HEADER_FILL
            c.border = BORDER
            c.alignment = Alignment(horizontal="left", vertical="center")
        r += 1

        start_row = r
        for row in group["rows"]:
            values = [
                row.get("invoice_description") or row.get("receipt_description") or "Unknown item",
                row.get("invoice_qty", 0),
                row.get("pr_qty", 0),
                row.get("unit", ""),
                row.get("status", "MATCH"),
                row.get("conversion_note", ""),
                group["invoice_number"],
                group["receipt_number"],
                group["date"],
            ]
            for col_idx, val in enumerate(values, start=1):
                c = ws.cell(row=r, column=col_idx, value=val)
                c.font = BODY_FONT
                c.border = BORDER
                c.alignment = Alignment(vertical="top", wrap_text=True)
            status_cell = ws.cell(row=r, column=5)
            if str(row.get("status", "")).upper() == "MATCH":
                status_cell.fill = MATCH_FILL
            elif str(row.get("status", "")).upper() in ("PARTIAL", "CLOSE MATCH"):
                status_cell.fill = MISMATCH_FILL
            else:
                status_cell.fill = AMBER_FILL
            r += 1

        totals = group["totals"]
        ws.cell(row=r, column=1, value="Total Check").font = LABEL_FONT
        ws.cell(row=r, column=2, value=totals.get("invoice_total_qty", 0)).font = BODY_FONT
        ws.cell(row=r, column=3, value=totals.get("pr_total_qty", 0)).font = BODY_FONT
        ws.cell(row=r, column=4, value=totals.get("unit", "")).font = BODY_FONT
        ws.cell(row=r, column=5, value=totals.get("status", "MISMATCH")).font = BODY_FONT
        for col in range(1, 6):
            ws.cell(row=r, column=col).border = BORDER
            ws.cell(row=r, column=col).fill = STATS_FILL
        r += 2

        if group["missing"]:
            ws.cell(row=r, column=1, value="Items ordered but not received").font = LABEL_FONT
            r += 1
            for miss in group["missing"]:
                note = str(miss.get("note") or "").strip()
                label = f"{miss.get('invoice_description', '')} ({miss.get('invoice_code', '')})"
                text = f"ordered {miss.get('invoice_qty', 0)}, received {miss.get('pr_qty', 0)}"
                if note:
                    text = f"{text} - {note}"
                ws.cell(row=r, column=1, value=label).font = BODY_FONT
                ws.cell(row=r, column=2, value=text).font = BODY_FONT
                ws.cell(row=r, column=1).border = BORDER
                ws.cell(row=r, column=2).border = BORDER
                r += 1

        r += 2

    for col_idx, width in enumerate([36, 12, 12, 12, 14, 36, 14, 14, 12], start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width


# ── Per-invoice sheet ─────────────────────────────────────────────────────────

def _write_invoice_sheet(ws, inv: Dict[str, Any], idx: int) -> None:
    """All document types: title → line items table FIRST → details below → signature."""
    line_items = inv.get("line_items") or []
    cols       = _detect_columns(line_items)
    n_cols     = max(len(cols), 5)   # at least 5 cols wide for title merge
    doc_type   = inv.get("doc_type", "generic")

    r = 1
    # ── Title ─────────────────────────────────────────────────────────────────
    _write_title(ws, _title_for(inv, idx), r, cols=n_cols)
    r = 3

    # ── Line items table FIRST ────────────────────────────────────────────────
    if cols and line_items:
        r = _write_line_items(ws, inv, cols, r)
        r += 3
    else:
        ws.cell(row=r, column=1,
                value="No line items detected").font = ITALIC_FONT
        r += 2

    # ── Document details BELOW ────────────────────────────────────────────────
    ws.cell(row=r, column=1, value="Document Details").font = Font(
        name=FONT_NAME, bold=True, size=11
    )
    ws.cell(row=r, column=1).fill = LABEL_FILL
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
    r += 1

    if doc_type == "tk_fresh_invoice":
        fields = TK_HEADER_FIELDS
    elif doc_type == "purchase_receipt":
        fields = PR_HEADER_FIELDS
    else:
        fields = [
            ("Invoice Number", "invoice_number"),
            ("Invoice Date",   "invoice_date"),
            ("Total Due",      "total_due"),
            ("Source Pages",   "_pages"),
        ]
    r = _write_header_fields(ws, inv, fields, r)
    r += 2

    # ── Signature ─────────────────────────────────────────────────────────────
    _write_signature(ws, inv, r)

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 44


# ── Building blocks ───────────────────────────────────────────────────────────

def _write_title(ws, title: str, row: int, cols: int = 5) -> None:
    c = ws.cell(row=row, column=1, value=title)
    c.font = TITLE_FONT
    c.fill = HEADER_FILL
    c.alignment = Alignment(vertical="center")
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=cols)
    ws.row_dimensions[row].height = 22


def _write_header_fields(ws, inv: Dict[str, Any],
                          fields: List, start_row: int) -> int:
    r = start_row
    currency = inv.get("currency", "")

    for label, key in fields:
        if key == "_pages":
            value = ", ".join(str(p) for p in inv.get("pages", []))
        else:
            value = inv.get(key)

        # "Not available" for genuinely empty/missing fields
        if value is None or (isinstance(value, str) and not value.strip()):
            display = "Not available"
        else:
            display = str(value).replace("\n", " ").replace("\r", "").strip()
            # Currency formatting for total/subtotal fields
            if key in ("total_due", "subtotal") and display not in ("Not available",):
                try:
                    num = float(display.replace(",", ""))
                    display = f"{currency} {num:,.2f}" if currency else f"{num:,.2f}"
                except (ValueError, TypeError):
                    pass

        lc = ws.cell(row=r, column=1, value=label)
        lc.font      = LABEL_FONT
        lc.fill      = LABEL_FILL
        lc.alignment = Alignment(vertical="top", wrap_text=True)

        vc = ws.cell(row=r, column=2, value=display)
        vc.font      = BODY_FONT
        vc.alignment = Alignment(vertical="top", wrap_text=True)
        if display == "Not available":
            vc.font = ITALIC_FONT
        r += 1
    return r


def _write_line_items(ws, inv: Dict[str, Any],
                       cols: List[tuple], start_row: int) -> int:
    """Write line items table. cols = [(key, friendly_name, width), ...]"""
    line_items = inv.get("line_items") or []
    r = start_row

    if not cols or not line_items:
        return r

    # Column headers — blue fill
    for c_idx, (_, header, width) in enumerate(cols, start=1):
        cell = ws.cell(row=r, column=c_idx, value=header)
        cell.font      = HEADER_FONT
        cell.fill      = HEADER_FILL
        cell.border    = BORDER
        cell.alignment = Alignment(vertical="center", horizontal="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c_idx)].width = width
    ws.row_dimensions[r].height = 18
    r += 1

    # Data rows — no cell-level wrap (prevents double-row visual bug)
    for item in line_items:
        is_voided   = str(item.get("voided",        "No")).lower() in ("yes", "true", "1")
        is_ai_row   = str(item.get("ai_filled",    False)).lower() in ("true", "yes", "1")
        ai_conf     = str(item.get("ai_confidence", "high")).strip().lower()
        is_ai_low   = is_ai_row and ai_conf == "low"

        for c_idx, (key, _, _) in enumerate(cols, start=1):
            raw_val = item.get(key, "") or ""
            if isinstance(raw_val, str):
                raw_val = raw_val.replace("\n", " ").replace("\r", "").strip()
            cell = ws.cell(row=r, column=c_idx, value=raw_val)
            cell.font      = BODY_FONT
            cell.border    = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=False)
            if is_voided:
                cell.fill = VOIDED_FILL
            elif is_ai_low:
                cell.fill = AI_LOW_FILL  # red = AI filled but low confidence, verify manually
            elif is_ai_row:
                cell.fill = AI_FILL      # yellow = AI filled with good confidence
        r += 1

    return r


def _write_signature(ws, inv: Dict[str, Any], start_row: int) -> int:
    r = start_row
    if inv.get("signature_image"):
        ws.cell(row=r, column=1, value="Customer Signature").font = Font(
            name=FONT_NAME, bold=True, size=11
        )
        r += 1
        try:
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
            tmp.write(inv["signature_image"])
            tmp.flush()
            tmp.close()
            xl_img = XLImage(tmp.name)
            max_w, max_h = 360, 140
            ratio = min(max_w / xl_img.width, max_h / xl_img.height, 1.0)
            xl_img.width  = int(xl_img.width  * ratio)
            xl_img.height = int(xl_img.height * ratio)
            ws.add_image(xl_img, f"A{r}")
            r += 8
        except Exception:
            ws.cell(row=r, column=1, value="[Signature image could not be embedded]")
            r += 1
    else:
        ws.cell(row=r, column=1, value="No signature detected").font = ITALIC_FONT
        r += 1
    return r


# ── Helpers ───────────────────────────────────────────────────────────────────

def _title_for(inv: Dict[str, Any], idx: int) -> str:
    doc_type = inv.get("doc_type", "")
    if doc_type == "tk_fresh_invoice":
        return f"Invoice {idx} — TK Fresh Produce #{inv.get('invoice_number', '')}"
    if doc_type == "purchase_receipt":
        return f"Document {idx} — Purchase Receipt {inv.get('receipt_number', '')}"
    return f"Document {idx}"


def _sheet_name(idx: int, inv: Dict[str, Any]) -> str:
    base = inv.get("invoice_number") or inv.get("receipt_number") or f"Doc{idx}"
    base = re.sub(r"[:\\/?*\[\]]", "-", str(base))
    name = f"{idx:02d}_{base}"
    return name[:31]


def _autosize(ws, max_width: int = 55) -> None:
    for col in ws.columns:
        try:
            letter = get_column_letter(col[0].column)
        except AttributeError:
            continue
        max_len = 0
        for c in col:
            try:
                val = "" if c.value is None else str(c.value)
            except Exception:
                val = ""
            max_len = max(max_len, min(len(val), max_width))
        ws.column_dimensions[letter].width = min(max_len + 2, max_width)
