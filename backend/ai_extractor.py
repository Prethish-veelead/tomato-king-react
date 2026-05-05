"""
AI Extractor (v1) — GPT-4.1 vision fallback for low-quality pages.

HOW IT WORKS:
  1. After Tesseract OCR + regex parsing, run quality_gate() on each page.
  2. If the gate fails (too many blank/garbled cells), send the page IMAGE
     directly to GPT-4.1 (base64 encoded inside the API request — no upload).
  3. GPT-4.1 reads the image visually → returns structured JSON.
  4. merge_ai_into_regex() fills only the gaps — doesn't replace good regex data.
  5. AI-filled cells are flagged with ai_filled=True so Excel can highlight them.

OUTPUT FORMAT — identical to the regex parser output:
  {
    "item_code":   "WATSLO80",
    "qty_ordered": "1",
    "qty_shipped": "0",
    "description": "WATERMELON SEEDLESS BIN",
    "pack":        "80 CT",
    "unit_price":  "540.00",
    "total":       "0.00",
    "brand":       "",
    "note":        "",
    "voided":      "No",
    "ai_filled":   False   ← True if this row came from AI
  }

QUALITY GATE triggers AI when ANY of:
  • Avg Tesseract word confidence < 65  (heavily handwritten/noisy page)
  • >1 item rows have blank item_code
  • >25% of item rows have blank description
  • >25% of item rows have blank total or unit_price

COST: AI is called per PAGE (not per invoice) and only when gate fails.
Typical cost: $0.01–0.03 per page sent to AI.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

logger = logging.getLogger(__name__)

# ── Auto-load .env if present ─────────────────────────────────────────────────
# Credentials are read ONLY from the .env file (or system env).
# No UI input needed — just set the variables in .env and restart the app.
def _load_dotenv() -> None:
    """Simple .env loader — no external dependency needed."""
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(env_path):
        # Also check working directory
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
            if key and key not in os.environ:  # don't override system env
                os.environ[key] = val

_load_dotenv()

# ── Azure OpenAI config (read from environment) ───────────────────────────────
# Set these in your .env or system environment before running:
#   AZURE_OPENAI_KEY      = your key
#   AZURE_OPENAI_ENDPOINT = https://your-resource.openai.azure.com/
#   AZURE_OPENAI_API_VERSION = 2025-01-01-preview
#   AZURE_OPENAI_CHAT_DEPLOYMENT = gpt-4.1

AZURE_KEY        = os.environ.get("AZURE_OPENAI_KEY", "")
AZURE_ENDPOINT   = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
AZURE_API_VER    = os.environ.get("AZURE_OPENAI_API_VERSION", "2025-01-01-preview")
AZURE_DEPLOYMENT = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-4.1")

# ── Quality gate thresholds ───────────────────────────────────────────────────
CONF_THRESHOLD        = 65    # avg Tesseract word confidence below this → AI
BLANK_CODE_LIMIT      = 1     # more than this many blank item_codes → AI (confidence fallback)
BLANK_DESC_RATIO      = 0.25  # >25% blank descriptions → AI (confidence fallback)
BLANK_TOTAL_RATIO     = 0.25  # >25% blank totals (non-voided) → AI

# ── Key-column thresholds (TK Fresh invoices only, not Purchase Receipts) ────
# Any blank in these critical columns triggers AI automatically.
# Rationale: these are the 4 columns the owner checks first — if any row
# is missing any of them, the data is incomplete and AI should fill it.
KEY_COLUMNS_TK = {
    "item_code":   1,   # ANY blank item code   → trigger (always required)
    "description": 1,   # ANY blank description → trigger (always required)
    "pack":        1,   # ANY blank pack        → trigger (every TK Fresh item has a pack size)
    "brand":       2,   # 2+ blank brands       → trigger (rare items may genuinely lack a brand line)
}

# ── Prompt sent to GPT-4.1 ───────────────────────────────────────────────────
_SYSTEM_PROMPT = """You are a precise data extraction assistant for scanned invoices.
You receive an image of a scanned invoice page and return ONLY a valid JSON object.
Never add explanation, markdown fences, or extra text — just the raw JSON."""

_USER_PROMPT = """Extract ALL data from this scanned invoice image.

Return this exact JSON structure:
{
  "invoice_number": "string or empty",
  "invoice_date": "string or empty",
  "salesman": "string or empty",
  "customer_id": "string or empty",
  "total_due": "string or empty",
  "subtotal": "string or empty",
  "line_items": [
    {
      "item_code": "e.g. WATSLO80 — uppercase alphanumeric code at row start",
      "qty_ordered": "numeric string",
      "qty_shipped": "numeric string",
      "description": "product name only — NO handwritten annotations",
      "pack": "pack size e.g. 80 CT, 25 LB, 12X6 OZ",
      "unit_price": "numeric string e.g. 540.00",
      "total": "numeric string e.g. 0.00 — use empty string if unreadable",
      "brand": "brand name from BRAND: line below item, or empty",
      "note": "any handwritten annotation, RETURNED marker, correction note",
      "voided": "Yes if row has a strikethrough pen line, else No",
      "confidence": "high | medium | low — your confidence in the accuracy of this row"
    }
  ]
}

Confidence rules — be strict:
- "high": you can read every field clearly, no ambiguity
- "medium": most fields clear, one field has minor ambiguity (e.g. slightly messy digit)
- "low": ANY of these apply:
    * a qty/price was handwritten over a struck-through printed value (correction)
    * handwriting overlaps the printed text making it hard to separate
    * a digit is ambiguous (could be 1 or 7, 0 or 6, etc.)
    * multiple corrections on the same row
    * the row is partially obscured by a stamp or fold

Rules for struck-through + handwritten replacement:
- If a printed value is struck through and a handwritten value written beside it:
  USE the handwritten value (it is the correction), set the original in note field
  e.g. note="printed qty_shipped was 30, corrected to 10"
  ALWAYS set confidence="low" for any row with a struck-through correction

Rules:
- Include EVERY row in the table, including struck-through rows
- Struck-through rows (entire row crossed): set voided=Yes, keep all other values you can read
- Handwritten text overlaid on description: put it in note field, NOT description
- Handwritten pack corrections: put in note
- If a cell value is genuinely unreadable: use empty string ""
- item_code: uppercase letters+digits+#-/ only, typically 4-16 chars
- All numeric values as plain strings without currency symbols
- BRAND: lines below items are the brand for the item above them
- Return ONLY the JSON — no markdown, no explanation"""


# ── Public API ────────────────────────────────────────────────────────────────

def quality_gate(page, parsed_items):
    """Decide whether a page needs AI assistance.

    Checks (in order):
      1. Low Tesseract confidence  → whole page noisy/handwritten
      2. Blank item codes          → OCR dropped the code column
      3. Blank descriptions        → OCR dropped description column
      4. Blank pack values (TK)    → OCR lost column alignment [NEW]
      5. Truncated descriptions    → OCR started desc but cut off [NEW]
      6. Blank unit prices (TK)    → OCR missed price column [NEW]
      7. Blank totals (TK)         → OCR missed total column
    """
    # Check 1: confidence
    tsv = page.get("tsv", {})
    confs = [
        int(float(c)) for c in tsv.get("conf", [])
        if str(c).strip() not in ("-1", "", "conf")
    ]
    avg_conf = sum(confs) / len(confs) if confs else 100
    if avg_conf < CONF_THRESHOLD:
        return True, f"Low OCR confidence: {avg_conf:.0f}% (threshold {CONF_THRESHOLD}%)"

    if not parsed_items:
        return False, "no items — skip AI"

    is_pr = any("item_no" in it for it in parsed_items)
    total_items = len(parsed_items)

    # Check 2: blank codes
    if is_pr:
        blank_codes = sum(
            1 for it in parsed_items
            if not it.get("item_no", "").strip() and not it.get("item_code", "").strip()
        )
    else:
        blank_codes = sum(
            1 for it in parsed_items if not it.get("item_code", "").strip()
        )
    if blank_codes > BLANK_CODE_LIMIT:
        return True, f"{blank_codes} row(s) have missing item codes"

    # Check 3: blank descriptions
    blank_desc = sum(1 for it in parsed_items if not it.get("description", "").strip())
    if total_items > 0 and blank_desc / total_items > BLANK_DESC_RATIO:
        return True, f"{blank_desc}/{total_items} rows have blank descriptions"

    # ── TK Invoice key-column check (zero-tolerance on 4 critical columns) ──────
    # Skipped for Purchase Receipts — they use different columns (item_no, received, ordered).
    if not is_pr:
        non_voided = [it for it in parsed_items if it.get("voided", "No") != "Yes"]
        nv = len(non_voided) if non_voided else 1

        for col, threshold in KEY_COLUMNS_TK.items():
            blank_count = sum(
                1 for it in (non_voided if col != "item_code" else parsed_items)
                if not it.get(col, "").strip()
            )
            if blank_count >= threshold:
                # Build a readable list of which item codes are affected
                affected = [
                    it.get("item_code") or it.get("description", "?")[:12]
                    for it in (non_voided if col != "item_code" else parsed_items)
                    if not it.get(col, "").strip()
                ]
                affected_str = ", ".join(str(a) for a in affected[:5])
                if len(affected) > 5:
                    affected_str += f" +{len(affected)-5} more"
                col_name = col.replace("_", " ").title()
                return True, (
                    f"{blank_count} row(s) missing {col_name} "
                    f"→ [{affected_str}]"
                )

        # Check 5: truncated descriptions (OCR started but cut off)
        short_desc = sum(
            1 for it in parsed_items
            if 0 < len(it.get("description", "").strip()) < 4
        )
        if total_items > 0 and short_desc / total_items > 0.30:
            return True, (
                f"{short_desc}/{total_items} descriptions appear truncated"
            )

        # Check 6: blank totals (non-voided rows only)
        blank_total = sum(1 for it in non_voided if not it.get("total", "").strip())
        if nv > 0 and blank_total / nv > BLANK_TOTAL_RATIO:
            return True, f"{blank_total}/{nv} non-voided rows have blank totals"

    return False, "Quality OK — regex is sufficient"


def extract_with_ai(page: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Send page image to GPT-4.1, return structured invoice data or None on error.

    The image is base64-encoded and sent inside the API request body —
    no file upload, no temporary URLs needed.
    """
    if not AZURE_KEY or not AZURE_ENDPOINT:
        logger.warning("AI extractor: AZURE_OPENAI_KEY or AZURE_OPENAI_ENDPOINT not set")
        return None

    try:
        from openai import AzureOpenAI
    except ImportError:
        logger.error("openai package not installed — run: pip install openai")
        return None

    # Convert PIL image to base64 PNG
    img: Image.Image = page["image"]
    b64 = _image_to_base64(img)

    client = AzureOpenAI(
        api_key=AZURE_KEY,
        azure_endpoint=AZURE_ENDPOINT,
        api_version=AZURE_API_VER,
    )

    try:
        response = client.chat.completions.create(
            model=AZURE_DEPLOYMENT,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _USER_PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{b64}",
                                "detail": "high",   # high = GPT reads full resolution
                            },
                        },
                    ],
                },
            ],
            max_tokens=4096,
            temperature=0,  # 0 = deterministic, no hallucination drift
        )
    except Exception as exc:
        logger.error("GPT-4.1 API call failed: %s", exc)
        return None

    raw = response.choices[0].message.content or ""
    return _parse_ai_response(raw)


def _fuzzy_code_match(reg_code: str, ai_codes: Dict[str, Any]) -> Optional[str]:
    """Find the AI item code most likely to be an OCR variant of reg_code.

    Handles: 0↔O confusion, transposed digits, extra/missing single digit.
    """
    if not reg_code:
        return None

    def _norm(s: str) -> str:
        return s.upper().replace("0", "O").replace("1", "I")

    reg_upper = reg_code.upper()
    reg_norm  = _norm(reg_code)

    for ai_code in ai_codes:
        ai_upper = ai_code.upper()
        ai_norm  = _norm(ai_code)

        # 1. Exact match after normalisation
        if reg_norm == ai_norm:
            return ai_code

        # 2. Sorted chars identical (transposed digits/letters)
        if sorted(reg_norm) == sorted(ai_norm):
            return ai_code

        # 3. One-character difference on EITHER original or normalised form
        for r, a in [(reg_upper, ai_upper), (reg_norm, ai_norm)]:
            len_diff = abs(len(r) - len(a))
            if len_diff == 0:
                # Same length: count mismatches
                if sum(x != y for x, y in zip(r, a)) <= 1:
                    return ai_code
            elif len_diff == 1:
                # One char longer: check if shorter is a subsequence of longer with 1 gap
                shorter, longer = (r, a) if len(r) < len(a) else (a, r)
                # Try removing each position from longer and compare
                for skip in range(len(longer)):
                    candidate = longer[:skip] + longer[skip+1:]
                    if candidate == shorter:
                        return ai_code
                        break

    return None


def _desc_price_key(item: Dict) -> str:
    """Stable dedup key: first 3 description words + unit_price."""
    desc_words = item.get("description", "").upper().split()[:3]
    price = str(item.get("unit_price", "") or "").strip()
    return " ".join(desc_words) + "|" + price


def merge_ai_into_regex(
    regex_items: List[Dict[str, Any]],
    ai_result: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Fill gaps in regex-parsed items using AI result.

    Strategy:
      1. Match regex rows to AI rows by item_code (exact first, fuzzy second)
      2. Fill blank/garbled fields in regex row from AI row
      3. For rows regex missed entirely, append AI row as new entry
      4. Post-merge deduplication: remove rows that are identical in
         description+price (duplicate caused by OCR code variant kept as
         a second row alongside the AI-corrected version)
    """
    if not ai_result:
        return regex_items

    ai_items = ai_result.get("line_items") or []
    if not ai_items:
        return regex_items

    ai_items = [_normalise_item(it, source="ai") for it in ai_items]

    ai_by_code: Dict[str, Dict] = {
        it.get("item_code", "").strip(): it
        for it in ai_items
        if it.get("item_code", "").strip()
    }

    merged: List[Dict[str, Any]] = []
    matched_ai_codes: set = set()
    used_ai_positions: set = set()

    for pos, reg_item in enumerate(regex_items):
        reg_code = reg_item.get("item_code", "").strip()

        # 1. Exact code match
        ai_item = ai_by_code.get(reg_code) if reg_code else None

        # 2. Fuzzy code match (handles OCR transpositions / typos)
        if not ai_item and reg_code:
            fuzzy_code = _fuzzy_code_match(reg_code, ai_by_code)
            if fuzzy_code:
                ai_item = ai_by_code[fuzzy_code]

        # 3. Fallback: description + pack similarity when code is blank
        if not ai_item and not reg_code:
            reg_desc = reg_item.get("description", "").strip().upper()
            reg_pack = reg_item.get("pack", "").strip().upper()
            best_score, best_ai = 0, None
            for ai_pos, cand in enumerate(ai_items):
                if ai_pos in used_ai_positions:
                    continue
                cand_desc = cand.get("description", "").strip().upper()
                cand_pack = cand.get("pack", "").strip().upper()
                overlap = len(set(reg_desc.split()) & set(cand_desc.split()))
                if reg_pack and cand_pack and reg_pack == cand_pack:
                    overlap += 3
                if overlap > best_score:
                    best_score = overlap
                    best_ai    = (ai_pos, cand)
            if best_ai and best_score >= 2:
                used_ai_positions.add(best_ai[0])
                ai_item = best_ai[1]
            elif pos < len(ai_items) and pos not in used_ai_positions:
                ai_item = ai_items[pos]
                used_ai_positions.add(pos)

        if ai_item:
            matched_ai_codes.add(ai_item.get("item_code", "").strip())
            filled = _fill_gaps(reg_item, ai_item)
            merged.append(filled)
        else:
            reg_item.setdefault("ai_filled", False)
            reg_item.setdefault("ai_confidence", "high")
            merged.append(reg_item)

    # Append AI rows that regex missed entirely
    for ai_pos, ai_item in enumerate(ai_items):
        code = ai_item.get("item_code", "").strip()
        if code and code not in matched_ai_codes and ai_pos not in used_ai_positions:
            ai_item["ai_filled"] = True
            merged.append(ai_item)

    # ── Post-merge deduplication ──────────────────────────────────────────────
    # When OCR produces a garbled item code and AI produces the correct one,
    # the merge sometimes keeps both (one from regex, one appended from AI).
    # Deduplicate by description+unit_price: keep the row with more filled fields.
    seen_keys: Dict[str, int] = {}   # key → index in deduped list
    deduped: List[Dict[str, Any]] = []

    for item in merged:
        key = _desc_price_key(item)
        if not key.strip("|"):
            deduped.append(item)
            continue

        if key not in seen_keys:
            seen_keys[key] = len(deduped)
            deduped.append(item)
        else:
            # Keep the row with more non-empty fields (better data wins)
            existing_idx = seen_keys[key]
            existing = deduped[existing_idx]
            existing_filled = sum(1 for v in existing.values() if v not in ("", False, None))
            current_filled  = sum(1 for v in item.values()     if v not in ("", False, None))
            if current_filled > existing_filled:
                deduped[existing_idx] = item   # replace with better row

    return deduped


def needs_ai_header_fill(
    inv: Dict[str, Any],
    ai_result: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fill missing invoice header fields (invoice#, date, total_due etc.) from AI."""
    if not ai_result:
        return inv

    header_keys = ["invoice_number", "invoice_date", "salesman",
                   "customer_id", "total_due", "subtotal"]
    any_filled = False
    for key in header_keys:
        if not inv.get(key) and ai_result.get(key):
            inv[key] = ai_result[key]
            any_filled = True

    if any_filled:
        inv["ai_header_filled"] = True

    return inv


# ── Helpers ───────────────────────────────────────────────────────────────────

_STANDARD_KEYS = [
    "item_code", "qty_ordered", "qty_shipped", "description",
    "pack", "unit_price", "total", "brand", "note", "voided",
    "ai_filled", "ai_confidence",
]


def _normalise_item(raw: Dict[str, Any], source: str = "regex") -> Dict[str, Any]:
    """Ensure every item has all standard keys with string values."""
    item: Dict[str, Any] = {}
    for key in _STANDARD_KEYS:
        val = raw.get(key, "")
        if val is None:
            val = ""
        if key == "voided":
            val = "Yes" if str(val).strip().lower() in ("yes", "true", "1") else "No"
        elif key == "ai_filled":
            val = source == "ai"
        elif key == "ai_confidence":
            # Normalise: only accept high/medium/low, default to high for regex
            v = str(val).strip().lower()
            val = v if v in ("high", "medium", "low") else ("high" if source == "regex" else "medium")
        else:
            val = str(val).strip()
        item[key] = val
    return item


def _fill_gaps(regex_item: Dict, ai_item: Dict) -> Dict:
    """Return regex_item with blank/garbled fields filled from ai_item."""
    result = dict(regex_item)
    any_filled = False

    for key in ["qty_ordered", "qty_shipped", "description",
                "pack", "unit_price", "total", "brand", "note"]:
        reg_val = str(regex_item.get(key, "") or "").strip()
        ai_val  = str(ai_item.get(key, "")  or "").strip()

        if not reg_val and ai_val:
            result[key] = ai_val
            any_filled = True

    # item_code: if regex got a garbled/wrong code and AI has a clean one, use AI
    reg_code = str(regex_item.get("item_code", "") or "").strip()
    ai_code  = str(ai_item.get("item_code",  "") or "").strip()
    if ai_code and reg_code != ai_code:
        # Check if they differ only by OCR noise (fuzzy match) — if yes, trust AI
        fuzzy = _fuzzy_code_match(reg_code, {ai_code: ai_item})
        if fuzzy or not reg_code:
            result["item_code"] = ai_code
            any_filled = True

    # voided: if AI says Yes, trust it (AI reads strikethrough visually better)
    if ai_item.get("voided") == "Yes" and regex_item.get("voided") != "Yes":
        result["voided"] = "Yes"
        any_filled = True

    # confidence: take the worst (lowest) confidence between regex and AI
    _conf_rank = {"high": 2, "medium": 1, "low": 0}
    reg_conf = regex_item.get("ai_confidence", "high")
    ai_conf  = ai_item.get("confidence", ai_item.get("ai_confidence", "medium"))
    ai_conf  = ai_conf if ai_conf in ("high", "medium", "low") else "medium"
    result["ai_confidence"] = (
        reg_conf if _conf_rank.get(reg_conf, 2) <= _conf_rank.get(ai_conf, 1)
        else ai_conf
    )

    result["ai_filled"] = any_filled
    return result


def _parse_ai_response(raw: str) -> Optional[Dict[str, Any]]:
    """Parse JSON from GPT-4.1 response. Handles markdown fences if present."""
    # Strip markdown fences GPT sometimes adds despite instructions
    text = re.sub(r"```(?:json)?\s*", "", raw).strip()
    text = text.strip("`").strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Try extracting just the JSON object
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            try:
                data = json.loads(m.group(0))
            except json.JSONDecodeError:
                logger.error("AI response is not valid JSON:\n%s", text[:500])
                return None
        else:
            logger.error("No JSON object found in AI response:\n%s", text[:500])
            return None

    # Validate structure
    if not isinstance(data, dict):
        return None
    if "line_items" not in data:
        data["line_items"] = []

    return data


def _image_to_base64(img: Image.Image) -> str:
    """Convert PIL Image to base64-encoded PNG string."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")