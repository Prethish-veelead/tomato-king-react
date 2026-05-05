
"""
Invoice parser (v3) — precision-first, document-type aware.

Handles:
  • TK Fresh Produce invoices (tk_fresh_invoice)
  • Purchase Receipts (purchase_receipt)
  • Generic fallback

Key improvements over v2.1:
  • Struck-through (voided) row detection + flagging
  • Zero-total rows (bare '00') preserved correctly
  • Duplicate pack tokens from handwritten annotations → note field
  • RETURNED / VOIDED annotations extracted to note field
  • Checkmark noise between qty columns handled correctly
  • TOTAL DUE captured whether number is before OR after the keyword
  • Total validation: extracted vs calculated, returns match + diff
"""
from __future__ import annotations

import re
from typing import Dict, Any, List, Optional, Tuple


# ── Document-type detection ────────────────────────────────────────────────────

def detect_doc_type(text: str) -> str:
    t = text.lower()
    if "purchase receipt" in t and "receipt number" in t:
        return "purchase_receipt"
    if "tk fresh produce" in t or re.search(r"invoice:\s*\d{6,}", t):
        return "tk_fresh_invoice"
    return "generic"


# ── TK Fresh header regexes ────────────────────────────────────────────────────

RE_INVOICE_NUM = re.compile(r"Invoice:\s*([0-9]{5,12})", re.IGNORECASE)
RE_DATE        = re.compile(r"Date:\s*([0-9]{1,2}/[0-9]{1,2}/[0-9]{2,4})", re.IGNORECASE)
RE_SALESMAN    = re.compile(
    r"Salesman:\s*([A-Za-z][A-Za-z\s.'-]{2,30}?)(?=\s+(?:Territory|Cust\.?)|\n|$)",
    re.IGNORECASE,
)
RE_CUST_ID     = re.compile(r"Cust\.?\s*#:?\s*([A-Z0-9]{3,12})", re.IGNORECASE)
RE_TERRITORY   = re.compile(
    r"Territory:[^\S\n]*([A-Z0-9][A-Z0-9\-]{1,14})[^\S\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
RE_DEL_SLIP    = re.compile(r"^(\d{7,10})\s+\d{1,2}/\d{1,2}/\d{2,4}\s+", re.MULTILINE)
RE_PO_NUMBER   = re.compile(
    r"^\d{7,10}\s+\d{1,2}/\d{1,2}/\d{2,4}\s+"
    r"(?P<po>(?=[A-Z0-9]*\d)[A-Z0-9][A-Z0-9\-/]{2,20})\s+[A-Z]+\s+DELIVERY",
    re.MULTILINE | re.IGNORECASE,
)
RE_TERMS       = re.compile(r"(NET\s+\d+\s+DAYS)", re.IGNORECASE)
RE_HST_NUMBER  = re.compile(
    r"HST/GST Number\s+([0-9A-Z ]+?RT\s*[0-9OQIl]+)", re.IGNORECASE,
)

# TOTAL DUE — value can appear BEFORE or AFTER the keyword depending on OCR column order.
# Also handles OCR artefacts like "TAL_DUE" (TO dropped) and spaces around $.
RE_TOTAL_DUE_AFTER  = re.compile(
    r"(?:TOTAL?\s*_?\s*DUE|TAL[_\s]?DUE)\s*\$?\s*([0-9,]+\.[0-9]{2})",
    re.IGNORECASE,
)
RE_TOTAL_DUE_BEFORE = re.compile(
    # Matches "15,928.00  CONT.  00  TOTAL DUE" → captures full number before keyword
    r"([0-9]{1,3}(?:,[0-9]{3})+\.[0-9]{2}|[0-9]+\.[0-9]{2})"
    r"[^\n]{0,35}?(?:TOTAL?\s*_?\s*DUE|TAL[_\s]?DUE)",
    re.IGNORECASE,
)
RE_SUBTOTAL    = re.compile(
    r"([0-9,]+\.[0-9]{2})\s*(?:CONT\.?|\|)?\s*\n?\s*HST/GST", re.IGNORECASE,
)


# ── Line-item regexes ──────────────────────────────────────────────────────────

# Full row: CODE  middle...  UNIT_PRICE  TOTAL
# Total allows:
#   - normal: 1,280.00
#   - zero-shipped: .00  or  00
#   - European decimal comma: 1,350,00
#   - negative/returned: -1,350.00 or ~1,350,00- (various OCR renderings)
_PRICE = r"-?~?[0-9,]+[.,][0-9]{2}-?|\.00|\.0{2}|0{2}"

RE_LINE_ITEM = re.compile(
    r"^(?P<code>[A-Z][A-Z0-9#\-/]{2,15})\s+"
    r"(?P<middle>.+?)\s+"
    r"(?P<unit>\d{1,3}[.,]\d{2})\s+"
    r"(?P<total>" + _PRICE + r")\s*$"
)
# Fallback: item code OCR-dropped (e.g. due to scan defect), starts with digit
RE_LINE_ITEM_NO_CODE = re.compile(
    r"^(?P<middle>\d{1,3}\s+.+?)\s+"
    r"(?P<unit>\d{1,3}[.,]\d{2})\s+"
    r"(?P<total>" + _PRICE + r")\s*$"
)
# Struck-through / voided row: has some digits + text but missing trailing prices.
# Used as last-resort within the table region.
RE_STRUCK_ROW = re.compile(
    r"^([A-Z][A-Z0-9#\-]{2,15}\s+)?(\d{1,4})\s+"
    r"([A-Z][A-Z0-9\s/\-#\.]{3,})$",
    re.IGNORECASE,
)

RE_BRAND       = re.compile(r"^BRAND:\s*(.+?)$", re.IGNORECASE)

# Return note patterns — wider spelling + LR as OCR alias for LB
RE_RETURN_NOTE = re.compile(
    r"\b\d*\s*(?:RETURN\w{0,3}|RETUEN\w{0,3}|RETUNED|VOIDED?|CANCELLED?|CREDIT)\b",
    re.IGNORECASE,
)

# Numeric pack in description — also catches "LR" (common OCR misread of "LB")
RE_NUMERIC_PACK_IN_DESC = re.compile(
    r"(?<!\w)(\d+X\d+(?:\.\d+)?\s*(?:LB|LR|OZ|KG|G|CT|ML|L)"
    r"|\d+X\d+\s*[gG]"
    r"|\d+\s*(?:LB|LR|OZ|KG|G|CT|ML|L)"
    r"|\d+'S)(?!\w)",
    re.IGNORECASE,
)


# ── Qty helpers ────────────────────────────────────────────────────────────────

def _is_num_token(tok: str) -> bool:
    return bool(re.fullmatch(r"\d{1,4}[.,]?", tok))

def _is_word(tok: str) -> bool:
    """Return True only for tokens that are clearly real words (3+ alpha chars).
    Rejects common 2-char OCR checkmark noise like 'aa', 'va', 'Ay', 'v', 'V'.
    """
    return bool(re.fullmatch(r"[A-Za-z#/&]{3,}", tok))


def _split_middle(middle: str) -> Tuple[str, str, str, str]:
    """Parse 'qty_ord [noise/checkmarks] [qty_ship] description [pack]'.

    Improvements over v2.1:
      • Stops qty-scan at the FIRST 3-letter word (real description start)
      • Handles checkmark tokens like '1 ,', '2,', '\\/', 'v', 'V' etc
      • Returns (qty_ordered, qty_shipped, description, pack)
    """
    tokens = middle.split()
    qty_ord = qty_ship = ""
    start_idx = 0

    # Step 1: first numeric token = qty_ordered
    for i, tok in enumerate(tokens):
        if _is_num_token(tok):
            qty_ord = tok.rstrip(".,")
            start_idx = i + 1
            break

    # Step 2: walk forward looking for qty_ship, stopping at first real word
    desc_start = start_idx
    last_num: Optional[str] = None
    for j in range(start_idx, len(tokens)):
        tok = tokens[j]
        if _is_word(tok):          # hit description — stop
            desc_start = j
            break
        if _is_num_token(tok):
            last_num = tok.rstrip(".,")
        # else: short noise (checkmarks, punctuation) — skip
        desc_start = j + 1

    qty_ship = last_num if last_num else qty_ord

    rest = " ".join(tokens[desc_start:]).strip()

    # Strip any remaining leading noise tokens (1-2 char OCR artefacts like "aa", "va")
    # followed by a number (e.g. "aa 3 GRAPES" → should be just "GRAPES")
    rest = re.sub(r"^[A-Za-z]{1,2}\s+\d+\s+", "", rest).strip()
    # Strip any lone 1-2 char leading token that isn't a meaningful prefix
    rest = re.sub(r"^[A-Za-z]{1,2}\s+(?=[A-Z]{3})", "", rest).strip()

    description, pack = _split_desc_pack(rest)

    # Step 3: detect handwritten duplicate pack annotation left in description.
    # e.g. description = "BANANA #1 24 LB"  pack = "" → move "24 LB" to note.
    # We handle this in the caller by passing back via description.
    return qty_ord, qty_ship, description, pack


def _split_desc_pack(rest: str) -> Tuple[str, str]:
    """Separate trailing pack token from description.
    Returns (description, pack). Uses rightmost match so printed pack wins
    over any handwritten annotation that appeared earlier in the text.
    """
    patterns = [
        r"(\d+X\d+(?:\.\d+)?\s*(?:LB|OZ|KG|G|CT|ML|L))$",   # 40X12 OZ, 16X1.5 LB
        r"(\d+X\d+\s*[gG])$",                                  # 10X600 g
        r"(\d+/\d+\s*(?:BIN|CASE|CT|LB|OZ|KG))$",             # 1/2 BIN, 1/2 CT
        r"(\d+\s*(?:CT|LB|OZ|KG|G|ML|L))$",                   # 12 CT, 6 KG
        r"(\d+'S)$",                                            # 12'S
        r"(CASE|XL|EA|BOX|PCS|BAG|BIN)$",                     # bare word pack
        # Garbled OCR of NxN pack (e.g. "Yaxe CT" → OCR of "14X6 CT")
        # Must contain at least one digit so we don't eat word endings like "ERRIES OZ"
        r"([A-Za-z]*\d+[A-Za-z0-9]*\s*(?:CT|LB|OZ|KG|G|ML|L))$",
        # Bare unit with no leading number (OCR dropped the digit, e.g. "BLUEBERRIES OZ")
        r"\s((?:CT|LB|OZ|KG|G|ML|L))$",
    ]
    for pat in patterns:
        m = re.search(pat, rest, re.IGNORECASE)
        if m:
            return rest[:m.start()].strip(), m.group(1).strip()
    return rest, ""


def _extract_notes_from_desc(description: str) -> Tuple[str, str]:
    """Strip note-worthy tokens from description, return (clean_description, notes).

    Strips:
      - RETURNED / VOIDED / CANCELLED markers (even OCR-garbled versions)
      - Numeric pack tokens that are duplicated handwritten annotations
        e.g. "BANANA #1 24 LB" where "24 LB" is a handwritten annotation —
        the printed pack ("40 LB") was already removed by _split_desc_pack.

    Does NOT strip:
      - Bare-word tokens like BAG, CASE, XL that are part of product names.
    """
    notes = []

    # 1. Pull RETURNED / VOIDED / CANCELLED
    m = RE_RETURN_NOTE.search(description)
    if m:
        notes.append(m.group(0).strip())
        description = (description[:m.start()] + description[m.end():]).strip()

    # 2. Pull residual numeric pack tokens (handwritten annotations).
    #    These appear because the printed pack was already extracted by _split_desc_pack,
    #    leaving only the handwritten duplicate in the description.
    pack_matches = list(RE_NUMERIC_PACK_IN_DESC.finditer(description))
    # Remove from right-to-left to preserve string positions
    for pm in reversed(pack_matches):
        notes.append(f"annotated: {pm.group(1)}")
        description = (description[:pm.start()] + description[pm.end():]).strip()

    # 3. Catch OCR-garbled pack annotations at end of description.
    #    Handwritten "Go CT" → OCR reads "Bo CT"; "39 LB" → sometimes "Bq LB".
    #    Pattern: 1-3 non-whitespace chars + a unit word at the very end.
    m_garbled = re.search(
        r"\s+([A-Z0-9]{1,3})\s+(CT|LB|OZ|KG|G|ML|L)\s*$",
        description, re.IGNORECASE,
    )
    if m_garbled:
        notes.append(f"annotated: {m_garbled.group(1)} {m_garbled.group(2)}")
        description = description[:m_garbled.start()].strip()

    # 4. Strip OCR junk patterns: pipe chars and following garbage
    #    e.g. "|o Boxes CTS OB" from handwriting/stamps overlaid on description
    description = re.sub(r"\s*\|[^|]*$", "", description).strip()
    description = re.sub(r"\s*\|[^|]*", " ", description).strip()

    # 5. Strip trailing bare integers (handwritten annotations without a unit).
    #    e.g. "OKRA BULK INDIAN 12" → description="OKRA BULK INDIAN", note="annotated: 12"
    m_bare = re.search(r"\s+(\d{1,4})\s*$", description)
    if m_bare:
        notes.append(f"annotated: {m_bare.group(1)}")
        description = description[:m_bare.start()].strip()

    # 6. Strip short garbled token before a bare unit word at end of description.
    #    e.g. "AVOCADOS BAG Yaxe CT" → pack already extracted as "CT", but "Yaxe" remains.
    #    After pack extraction this surfaces as a trailing 2-6 char noise word.
    #    Only strip if the token looks like OCR noise (mixed case, or has digits).
    m_noise = re.search(
        r"\s+([A-Za-z]{2,6})\s*$", description
    )
    if m_noise:
        token = m_noise.group(1)
        # Only strip if it looks garbled: mixed case or short ambiguous cap sequence
        # (not an English word like BAG, OZ etc which are valid descriptions)
        real_words = {"BAG", "BOX", "CAN", "JAR", "JUG", "LBS", "BIN", "SET",
                      "CUT", "DRY", "RAW", "MIX", "RED", "NEW", "BIG"}
        if token.upper() not in real_words and not token.isupper():
            notes.append(f"annotated: {token}")
            description = description[:m_noise.start()].strip()

    # Clean up stray whitespace / single OCR artefact chars
    description = re.sub(r"\s{2,}", " ", description).strip()
    description = re.sub(r"^[\W_]+|[\W_]+$", "", description).strip()

    return description, " | ".join(notes)


# ── TK Fresh line-item extractor ───────────────────────────────────────────────

TABLE_START_MARKERS = ("ITEM CODE",)
# "DESCRIPTION" column header can be OCR-mangled in several ways:
#   • "DESCRIPT"      — truncated (handwriting overlay shortened it)
#   • "DESCRIP TON"   — split into two words by OCR (PDF-12 pattern)
#   • "DESCRIPTION"   — normal
# Minimum match: "DESCRIP" (7 chars).  Also accept the bare line containing
# "DESCRIP" and "TON" as separate tokens by checking them independently below.
_DESCRIPT_RE = re.compile(r"\bDESCRIP\w*\b", re.IGNORECASE)

TABLE_END_MARKERS   = (
    "PECO PALLETS", "SUB-TOTAL", "SUBTOTAL", "TOTAL DUE",
    "CUSTOMER COPY", "HST/GST NUMBER", "SHIPPING",
    "TOTAL CASES SHIPPED",
)


def _extract_tk_line_items(lines: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Extract line items from TK Fresh invoice with full v3 precision."""
    items: List[Dict[str, str]] = []
    in_table = False

    for ln in lines:
        raw = ln["text"]
        upper = raw.upper()

        # Pre-clean: strip leading/trailing em-dashes and stray chars OCR adds
        # to struck-through rows (e.g. "940.00-—" → "940.00-")
        raw = re.sub(r"[—–]+$", "", raw).strip()
        raw = re.sub(r"^[—–]+", "", raw).strip()
        upper = raw.upper()

        # Table start — require "ITEM CODE" + any "DESCRIP..." word.
        # Also handles OCR splitting "DESCRIPTION" → "DESCRIP" + "TON" on same line.
        if any(m in upper for m in TABLE_START_MARKERS) and (
            _DESCRIPT_RE.search(upper) or "DESCRIP" in upper
        ):
            in_table = True
            continue

        # Fallback: if we haven't entered the table yet but see a line that looks
        # exactly like an item row (item code + qty + description + price + total),
        # start capturing from here. Handles PDFs where Tesseract drops the header.
        if not in_table and RE_LINE_ITEM.match(raw):
            in_table = True
            # Fall through — don't continue, process this row below

        # Table end
        if in_table and any(m in upper for m in TABLE_END_MARKERS):
            in_table = False
            continue

        if not in_table:
            continue

        # Brand continuation → attach to previous item.
        # BUT: OCR sometimes merges "BRAND: TRIPPPLE" with the next item on the
        # same physical scan line, producing:
        #   "BRAND: TRIPPPLE WATSLO80 1 0 WATERMELON SEEDLESS BIN 80 CT 540.00 .00"
        # We must split the brand name from the embedded item row.
        mb = RE_BRAND.match(raw.strip())
        if mb and items:
            brand_raw = mb.group(1).strip()
            # Check if an item code is embedded inside the brand string.
            embedded_re = re.compile(
                r"^(.*?)\s*([A-Z][A-Z0-9#\-/]{3,15})\s+(\d.+)$", re.DOTALL
            )
            em = embedded_re.match(brand_raw)
            if em:
                real_brand    = em.group(1).strip().rstrip(":").strip()
                embedded_line = em.group(2) + " " + em.group(3)
                m_emb = RE_LINE_ITEM.match(embedded_line)
                if m_emb:
                    items[-1]["brand"] = _clean_brand(real_brand)
                    raw = embedded_line
                else:
                    items[-1]["brand"] = _clean_brand(brand_raw)
                    continue
            else:
                items[-1]["brand"] = _clean_brand(brand_raw)
                continue

        # ── Attempt 1: full item row ──────────────────────────────────────────
        m = RE_LINE_ITEM.match(raw)
        code = ""
        if m:
            code = m.group("code")
        else:
            # ── Attempt 2: item code OCR-dropped (scan defect) ────────────────
            m = RE_LINE_ITEM_NO_CODE.match(raw)

        if m:
            middle   = m.group("middle").strip()
            # Normalize unit price: handle European decimal comma (45,00 → 45.00)
            unit_raw = m.group("unit")
            if re.fullmatch(r"\d{1,3},\d{2}", unit_raw):
                unit_raw = unit_raw.replace(",", ".")
            else:
                unit_raw = unit_raw.replace(",", ".")
            total_raw = m.group("total")

            # ── Normalize total ───────────────────────────────────────────
            # Determine sign first
            is_negative = total_raw.startswith("-") or total_raw.startswith("~") \
                          or total_raw.endswith("-")
            # Strip sign chars and whitespace
            t = re.sub(r"[~\-\s]", "", total_raw)

            if re.fullmatch(r"0*\.?0{2}", t) or not t:
                total_norm = "0.00"
            elif re.fullmatch(r"\d{1,3},\d{2}", t):
                # European decimal: "66,00" → "66.00"
                total_norm = t.replace(",", ".")
            elif re.fullmatch(r"\d{1,3}(?:,\d{3})+,\d{2}", t):
                # European with thousands: "1,350,00" → "1350.00"
                parts = t.split(",")
                total_norm = "".join(parts[:-1]) + "." + parts[-1]
            else:
                # Standard thousands comma: "1,280.00" → "1280.00"
                total_norm = t.replace(",", "")

            if is_negative and total_norm != "0.00":
                total_norm = "-" + total_norm

            qty_ord, qty_ship, description, pack = _split_middle(middle)

            # Extract RETURNED/annotation notes from description
            description, note = _extract_notes_from_desc(description)

            items.append({
                "item_code":   code,
                "qty_ordered": qty_ord,
                "qty_shipped": qty_ship,
                "description": description,
                "pack":        pack,
                "unit_price":  unit_raw,
                "total":       total_norm,
                "brand":       "",
                "note":        note,
                "voided":      "No",
            })
            continue

        # ── Attempt 3: struck-through / voided row ────────────────────────────
        # Matches lines that look like a table row but prices are missing
        # (the strikethrough pen physically destroys the trailing columns).
        ms = RE_STRUCK_ROW.match(raw.strip())
        if ms:
            partial_code = (ms.group(1) or "").strip()
            partial_desc = ms.group(3).strip()
            # Only flag as voided if it looks like table content (not a header)
            if not any(h in raw.upper() for h in ("ORDERED", "SHIPPED", "CODE", "PRICE")):
                items.append({
                    "item_code":   partial_code,
                    "qty_ordered": ms.group(2),
                    "qty_shipped": ms.group(2),
                    "description": partial_desc + " [PARTIAL — strikethrough]",
                    "pack":        "",
                    "unit_price":  "",
                    "total":       "",
                    "brand":       "",
                    "note":        "Row appears struck-through on original document",
                    "voided":      "Yes",
                })
            continue

        # ── Attempt 4: item code + one price only (RETURNED row, total col lost) ──
        # Pattern: CODE  middle...  UNIT_PRICE  (no trailing total)
        RE_ONE_PRICE = re.compile(
            r"^(?P<code>[A-Z][A-Z0-9#\-/]{2,15})\s+"
            r"(?P<middle>.+?)\s+"
            r"(?P<unit>\d{1,3}[.,]\d{2})\s*$"
        )
        mp = RE_ONE_PRICE.match(raw)
        if mp:
            qty_ord, qty_ship, description, pack = _split_middle(mp.group("middle").strip())
            description, note = _extract_notes_from_desc(description)
            unit_raw = mp.group("unit")
            if re.fullmatch(r"\d{1,3},\d{2}", unit_raw):
                unit_raw = unit_raw.replace(",", ".")
            items.append({
                "item_code":   mp.group("code"),
                "qty_ordered": qty_ord,
                "qty_shipped": qty_ship,
                "description": description,
                "pack":        pack,
                "unit_price":  unit_raw,
                "total":       "",
                "brand":       "",
                "note":        (note + " | Total column unreadable" if note else "Total column unreadable").strip(" |"),
                "voided":      "Yes",
            })

    return items


# ── TK Fresh parser ────────────────────────────────────────────────────────────

def parse_tk_fresh(page_texts: List[str], lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    text = "\n".join(page_texts)

    # Try TOTAL DUE after keyword first, fall back to before keyword.
    # When BOTH match (OCR partial number after keyword), keep the LARGER value
    # which is the complete amount from before the keyword.
    total_after  = _first(RE_TOTAL_DUE_AFTER, text)
    total_before = _first(RE_TOTAL_DUE_BEFORE, text)

    def _to_float(s: str) -> float:
        try:
            return float(s.replace(",", ""))
        except Exception:
            return 0.0

    if total_after and total_before:
        total_due = total_after if _to_float(total_after) >= _to_float(total_before) else total_before
    else:
        total_due = total_after or total_before

    return {
        "doc_type":      "tk_fresh_invoice",
        "vendor":        "TK Fresh Produce Inc.",
        "invoice_number": _first(RE_INVOICE_NUM, text),
        "invoice_date":  _first(RE_DATE, text),
        "salesman":      _clean_name(_first(RE_SALESMAN, text)),
        "customer_id":   _first(RE_CUST_ID, text),
        "territory":     _first(RE_TERRITORY, text),
        "delivery_slip": _first(RE_DEL_SLIP, text),
        "po_number":     _first(RE_PO_NUMBER, text),
        "terms":         _first(RE_TERMS, text),
        "total_due":     total_due,
        "subtotal":      _first(RE_SUBTOTAL, text),
        "hst_gst_number": _normalize_hst(_first(RE_HST_NUMBER, text)),
        "currency":      "CAD",
        "bill_to":       _extract_address_block(text, "Bill To:"),
        "ship_to":       _extract_address_block(text, "Ship To:"),
        "line_items":    _extract_tk_line_items(lines),
        "raw_text":      text,
    }


# ── Total validation ───────────────────────────────────────────────────────────

def validate_totals(inv: Dict[str, Any]) -> Dict[str, Any]:
    """Compare the printed TOTAL DUE against the sum of non-voided line items.

    Returns a dict:
        extracted   : float | None  (printed on invoice)
        calculated  : float         (sum of line-item totals, voided excluded)
        match       : bool | None   (None if extracted is unavailable)
        diff        : float | None
        voided_total: float         (sum of voided items — informational)
        voided_count: int
    """
    # Parse printed total
    raw_total = (inv.get("total_due") or "").replace(",", "").replace("$", "").strip()
    try:
        extracted = round(float(raw_total), 2)
    except (ValueError, TypeError):
        extracted = None

    calculated   = 0.0
    voided_total = 0.0
    voided_count = 0

    for item in inv.get("line_items", []):
        raw = (item.get("total") or "").replace(",", "").strip()
        try:
            val = round(float(raw), 2)
        except (ValueError, TypeError):
            val = 0.0

        if item.get("voided", "No") == "Yes":
            voided_total += abs(val)
            voided_count += 1
        else:
            calculated += val  # negative totals (RETURNED) correctly reduce the sum

    calculated = round(calculated, 2)
    voided_total = round(voided_total, 2)

    if extracted is None:
        match = None
        diff  = None
    else:
        diff  = round(abs(extracted - calculated), 2)
        match = diff < 0.02   # 2-cent tolerance for rounding

    return {
        "extracted":    extracted,
        "calculated":   calculated,
        "match":        match,
        "diff":         diff,
        "voided_total": voided_total,
        "voided_count": voided_count,
    }


# ── Purchase Receipt parser ────────────────────────────────────────────────────

RE_PR_NUMBER  = re.compile(r"Purchase Receipt Number:\s*(\S+)", re.IGNORECASE)
RE_PR_DATE    = re.compile(r"Purchase Receipt Date:\s*(\S+)", re.IGNORECASE)
RE_PO_NUM_PR  = re.compile(r"P\.?\s*O\.?\s*Number\s*[:\-]?\s*(\S+)", re.IGNORECASE)
RE_PO_DATE    = re.compile(r"P\.?\s*O\.?\s*Date\s*[:\-]?\s*(\S+)", re.IGNORECASE)
RE_VENDOR_ID  = re.compile(r"Vendor\s*ID\s*(\S+)", re.IGNORECASE)

# Qty values can be comma-formatted (e.g. "2,100") — accept \d[\d,]* pattern.
# This is the root cause of the double-row merge bug: "2,100" didn't match \d+
# so item 40718 was treated as a description fragment and absorbed into item 40703.
_QTY = r"\d[\d,]*"   # matches 24, 2,100, 1,500 etc.

RE_PR_LINE    = re.compile(
    r"^(?P<code>\d{4,6})\s+(?P<desc>.+?)\s+"
    r"(?P<unit>PCS|LBS|BOX|EA|KG|CASE|OZ|BAG)\s+"
    r"(?P<received>" + _QTY + r")\s+(?P<ordered>" + _QTY + r")"
    r"(?:\s+(?P<bo>" + _QTY + r"))?\s*$",
    re.IGNORECASE,
)
RE_PR_LINE_EMPTY_DESC = re.compile(
    r"^(?P<code>\d{4,6})\s+(?P<unit>PCS|LBS|BOX|EA|KG|CASE|OZ|BAG)\s+"
    r"(?P<received>" + _QTY + r")\s+(?P<ordered>" + _QTY + r")"
    r"(?:\s+(?P<bo>" + _QTY + r"))?\s*$",
    re.IGNORECASE,
)


def parse_purchase_receipt(page_texts: List[str], lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    text = "\n".join(page_texts)

    # Pass 1: find table region
    table_start = None
    table_end   = len(lines)
    for i, ln in enumerate(lines):
        upper = ln["text"].strip().upper()
        if table_start is None and "ITEM NO" in upper and "DESCRIPTION" in upper:
            table_start = i + 1
        elif table_start is not None and re.search(
            r"^(total|received by|sub\s*total|signature|page\b)",
            ln["text"].strip(), re.IGNORECASE,
        ):
            table_end = i
            break

    if table_start is None:
        return _empty_pr(text)

    # Pass 2: identify item rows
    item_rows: List[Dict[str, Any]] = []
    for i in range(table_start, table_end):
        ln = lines[i]
        t  = ln["text"].strip()
        m  = RE_PR_LINE.match(t)
        if m:
            item_rows.append({
                "idx": i, "y": ln["y"],
                "code": m.group("code"), "desc": m.group("desc").strip(),
                "unit": m.group("unit").upper(),
                "received": m.group("received"), "ordered": m.group("ordered"),
                "bo": m.group("bo") or "", "fragments": [],
            })
            continue
        m2 = RE_PR_LINE_EMPTY_DESC.match(t)
        if m2:
            item_rows.append({
                "idx": i, "y": ln["y"],
                "code": m2.group("code"), "desc": "",
                "unit": m2.group("unit").upper(),
                "received": m2.group("received"), "ordered": m2.group("ordered"),
                "bo": m2.group("bo") or "", "fragments": [],
            })

    # Pass 3: attach non-item fragments to closest item by y-distance
    item_idxs = {r["idx"] for r in item_rows}
    for i in range(table_start, table_end):
        if i in item_idxs:
            continue
        t = lines[i]["text"].strip()
        if not t or len(t) < 2 or len(t) > 50:
            continue
        if re.fullmatch(r"[\d\s\-./]+", t):
            continue
        if re.fullmatch(r"[A-Za-z]{1,2}", t):
            continue
        if not item_rows:
            continue
        closest = min(item_rows, key=lambda r: abs(r["y"] - lines[i]["y"]))
        closest["fragments"].append((lines[i]["y"], t))

    # Assemble
    items = []
    for r in item_rows:
        above = [t for y, t in r["fragments"] if y < r["y"]]
        below = [t for y, t in r["fragments"] if y >= r["y"]]
        desc_parts = above + ([r["desc"]] if r["desc"] else []) + below
        items.append({
            "item_no":     r["code"],
            "description": " ".join(p for p in desc_parts if p).strip(),
            "unit":        r["unit"],
            "received":    r["received"],
            "ordered":     r["ordered"],
            "back_ordered": r["bo"],
        })

    return {
        "doc_type":       "purchase_receipt",
        "vendor":         _extract_pr_from_block(text) or "TOMATO KING 2010 INC.",
        "receipt_number": _first(RE_PR_NUMBER, text),
        "receipt_date":   _first(RE_PR_DATE, text),
        "po_number":      _first(RE_PO_NUM_PR, text),
        "po_date":        _first(RE_PO_DATE, text),
        "vendor_id":      _first(RE_VENDOR_ID, text),
        "ship_to":        _extract_pr_ship_to(text),
        "line_items":     items,
        "raw_text":       text,
    }


def _empty_pr(text: str) -> Dict[str, Any]:
    return {
        "doc_type": "purchase_receipt",
        "vendor": _extract_pr_from_block(text) or "TOMATO KING 2010 INC.",
        "receipt_number": _first(RE_PR_NUMBER, text),
        "receipt_date":   _first(RE_PR_DATE, text),
        "po_number":      _first(RE_PO_NUM_PR, text),
        "po_date":        _first(RE_PO_DATE, text),
        "vendor_id":      _first(RE_VENDOR_ID, text),
        "ship_to":        _extract_pr_ship_to(text),
        "line_items":     [],
        "raw_text":       text,
    }


# ── Generic fallback ───────────────────────────────────────────────────────────

def parse_generic(page_texts: List[str], lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    text = "\n".join(page_texts)
    total_due = _first(RE_TOTAL_DUE_AFTER, text) or _first(RE_TOTAL_DUE_BEFORE, text)
    return {
        "doc_type":      "generic",
        "vendor":        "",
        "invoice_number": _first(RE_INVOICE_NUM, text) or _first(RE_PR_NUMBER, text),
        "invoice_date":  _first(RE_DATE, text) or _first(RE_PR_DATE, text),
        "total_due":     total_due,
        "line_items":    [],
        "raw_text":      text,
    }


# ── Public dispatch ────────────────────────────────────────────────────────────

PARSERS = {
    "tk_fresh_invoice": parse_tk_fresh,
    "purchase_receipt": parse_purchase_receipt,
    "generic":          parse_generic,
}


def parse_document(page_texts: List[str], lines: List[Dict[str, Any]]) -> Dict[str, Any]:
    combined = "\n".join(page_texts)
    return PARSERS[detect_doc_type(combined)](page_texts, lines)


# ── Multi-invoice splitter ─────────────────────────────────────────────────────

def split_into_invoices(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups:    List[Dict[str, Any]] = []
    current:   Optional[Dict[str, Any]] = None
    last_id:   Optional[str] = None
    last_type: Optional[str] = None

    for page in pages:
        page_text = page["text"]
        doc_type  = detect_doc_type(page_text)
        page_id   = (
            _first(RE_INVOICE_NUM, page_text)
            or _first(RE_PR_NUMBER, page_text)
            or ""
        )

        is_new = (
            current is None
            or (page_id and last_id and page_id != last_id)
            or (last_type is not None and doc_type != last_type and doc_type != "generic")
        )

        if is_new:
            current = {
                "pages": [], "page_images": [], "page_texts": [],
                "all_lines": [], "doc_type": doc_type, "id_hint": page_id,
            }
            groups.append(current)

        current["pages"].append(page["page_num"])
        current["page_images"].append(page["image"])
        current["page_texts"].append(page_text)
        y_offset = sum(img.size[1] for img in current["page_images"][:-1])
        for ln in page["lines"]:
            current["all_lines"].append({
                "y": ln["y"] + y_offset,
                "text": ln["text"],
                "words": ln["words"],
                "page": page["page_num"],
            })
        if page_id:
            last_id = page_id
        last_type = doc_type

    return groups


# ── Helpers ────────────────────────────────────────────────────────────────────

def _first(pattern: re.Pattern, text: str) -> str:
    m = pattern.search(text)
    if not m:
        return ""
    try:
        return (m.group(m.lastgroup) if m.lastgroup else m.group(1)).strip()
    except (IndexError, KeyError):
        return m.group(0).strip()


def _clean_brand(raw: str) -> str:
    """Strip trailing OCR noise from brand names.

    Common patterns:
      "ST CARIOS ee"  → "ST CARIOS"   (trailing 2-char lowercase OCR noise)
      "ALLIANCE ="    → "ALLIANCE"    (trailing punctuation/symbols)
      "DOLE ="        → "DOLE"
    """
    if not raw:
        return raw
    # Strip trailing non-alphanumeric tokens (punctuation, single/double char noise)
    raw = re.sub(r"\s+[=\-~_.]+$", "", raw).strip()
    raw = re.sub(r"\s+[a-z]{1,3}$", "", raw).strip()   # trailing lowercase OCR artefact
    return raw


def _clean_name(raw: str) -> str:
    if not raw:
        return raw
    raw = re.split(
        r"\s+(?:Cust\.?|Territory|Bill|Ship|Date|Invoice)\b",
        raw.strip(), maxsplit=1,
    )[0]
    return raw.strip().rstrip(",.")


def _normalize_hst(raw: str) -> str:
    if not raw:
        return raw
    raw = raw.strip()
    m = re.search(r"^(.+?RT)\s*([0-9OQIl]+)$", raw, re.IGNORECASE)
    if not m:
        return raw
    prefix, suffix = m.group(1), m.group(2)
    suffix = (
        suffix.replace("O", "0").replace("Q", "0")
               .replace("I", "1").replace("l", "1")
    )
    return f"{prefix}{suffix}"


def _extract_address_block(text: str, label: str) -> str:
    """Extract address block, collapsing OCR side-by-side column duplication."""
    pattern = re.compile(
        re.escape(label) + r"\s*(.+?)(?=(?:Special Instructions|DEL\.|Bill To|Ship To|$))",
        re.IGNORECASE | re.DOTALL,
    )
    m = pattern.search(text)
    if not m:
        return ""
    raw_lines = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    raw_lines = [ln for ln in raw_lines if not re.fullmatch(r"[\d\s\-().+]+", ln)]
    cleaned = []
    for ln in raw_lines[:4]:
        parts = ln.split()
        mid = len(parts) // 2
        if len(parts) >= 2 and parts[:mid] == parts[mid:]:
            ln = " ".join(parts[:mid])
        cleaned.append(ln)
    return " | ".join(cleaned[:3])


def _extract_pr_from_block(text: str) -> str:
    m = re.search(
        r"Purchase\s*\n?\s*From:\s*(.+?)(?=Ship|Confirm|Receive|$)",
        text, re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return ""
    lines_ = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()][:4]
    return " | ".join(lines_)


def _extract_pr_ship_to(text: str) -> str:
    m = re.search(
        r"Ship\s*\n?\s*To:\s*(.+?)(?=Ship\s*Via|Confirm\s*To|Receive\s*By|Vendor|$)",
        text, re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return ""
    lines_ = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    lines_ = [ln for ln in lines_ if not re.fullmatch(r"[-0-9.\s]+", ln)]
    return " | ".join(lines_[:3])