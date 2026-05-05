"""
Signature extractor (v3) — two-pass, offline, zero-cost.

Pass 1 (fast):  TSV keyword anchor.
  Locate "CUSTOMER" / "SIGNATURE" / "SIGNED" in the bottom 40% of the page
  via Tesseract word coordinates, crop the region to the right & below.
  Works when the signature is placed next to its printed label.

Pass 2 (fallback):  OpenCV connected-component scoring.
  Runs when Pass 1 finds nothing (or finds a blank region).
  Every dark ink region is scored on four properties:
    • Ink density     — signatures are sparse (0.05–0.30); dense = text/stamp
    • Page position   — prefer bottom 55–96% of page
    • Aspect ratio    — not a hairline rule (< 0.15) or wide banner (> 15)
    • Size            — neither tiny noise nor full-page content
  The top-scored component + any neighbours within 80px are merged and cropped.

No model downloads.  No internet.  Works offline on Windows/macOS/Linux.
"""
from __future__ import annotations

import io
from typing import Optional, Dict, Any, List, Tuple

import cv2
import numpy as np
from PIL import Image

# ── Pass 1 constants ──────────────────────────────────────────────────────────
SIGNATURE_ANCHORS  = {"CUSTOMER", "SIGNATURE", "SIGN", "SIGNED", "AUTHORIZED"}
BOTTOM_FRACTION    = 0.60   # only look at anchors in the bottom 40%

# ── Pass 2 constants ──────────────────────────────────────────────────────────
MIN_AREA           = 800    # px² — ignore specks
MAX_AREA_FRACTION  = 0.06   # ignore regions > 6% of page (large text blocks)
MIN_SCORE          = 5      # minimum score to be considered a candidate
CLUSTER_GAP_PX     = 120    # merge components whose bounding boxes are ≤ N px apart
PADDING_PX         = 18     # padding around the final crop

# Minimum size for a "real" region (Pass 1 validity check)
MIN_CROP_INK_RATIO = 0.005  # at least 0.5% of the crop must be dark ink


# ── Public API ────────────────────────────────────────────────────────────────

def extract_signature_from_page(page: Dict[str, Any]) -> Optional[bytes]:
    """Try Pass 1 then Pass 2. Return PNG bytes or None."""
    img: Image.Image = page["image"]

    sig = _pass1_keyword_anchor(img, page["tsv"])
    if sig and _has_ink(sig):
        return _pil_to_png(sig)

    sig = _pass2_opencv_scoring(img)
    if sig and _has_ink(sig):
        return _pil_to_png(sig)

    return None


def extract_signatures_for_invoice(pages: List[Dict[str, Any]]) -> Optional[bytes]:
    """Scan all pages; return first signature found."""
    for page in pages:
        sig = extract_signature_from_page(page)
        if sig:
            return sig
    return None


# ── Pass 1 — TSV keyword anchor ───────────────────────────────────────────────

def _pass1_keyword_anchor(img: Image.Image, tsv: Dict[str, Any]) -> Optional[Image.Image]:
    """Locate rightmost CUSTOMER/SIGNATURE anchor in bottom 40% of page, crop right+below."""
    W, H = img.size
    best = None

    for i in range(len(tsv["text"])):
        word = tsv["text"][i].strip().upper().rstrip(":.")
        if word not in SIGNATURE_ANCHORS:
            continue
        top = tsv["top"][i]
        if top < H * BOTTOM_FRACTION:
            continue
        left = tsv["left"][i]
        if best is None or left > best["left"]:
            best = {
                "left": left,
                "top":  top,
                "width": tsv["width"][i],
                "height": tsv["height"][i],
            }

    if best is None:
        return None

    h = best["height"]
    crop_left   = best["left"] + best["width"] + 10
    crop_top    = max(0, best["top"] - int(h * 2))
    crop_right  = W - 20
    crop_bottom = min(H, best["top"] + int(h * 5))

    if crop_right - crop_left < 80 or crop_bottom - crop_top < 40:
        return None

    return img.crop((crop_left, crop_top, crop_right, crop_bottom))


# ── Pass 2 — OpenCV connected-component scoring ───────────────────────────────

def _pass2_opencv_scoring(img: Image.Image) -> Optional[Image.Image]:
    """Score every dark ink region; return a crop around the best candidate."""
    arr  = np.array(img)
    H, W = arr.shape[:2]
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    # Otsu binarization — robust to scan brightness variation
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    n_labels, _labels, stats, _centroids = cv2.connectedComponentsWithStats(
        bw, connectivity=8
    )

    MAX_AREA = W * H * MAX_AREA_FRACTION
    candidates: List[Tuple[int, int, int, int, int, int]] = []  # (score, x, y, w, h, label_idx)

    for i in range(1, n_labels):   # skip background (label 0)
        x, y, w, h, area = stats[i]
        s = _score_component(x, y, w, h, area, W, H, MAX_AREA)
        if s >= MIN_SCORE:
            candidates.append((s, x, y, w, h, i))

    if not candidates:
        return None

    candidates.sort(reverse=True)  # highest score first
    best_score, bx, by, bw, bh, _ = candidates[0]

    # Collect all components within CLUSTER_GAP_PX of the best one and merge
    merged_x1, merged_y1 = bx, by
    merged_x2, merged_y2 = bx + bw, by + bh

    for score, x, y, w, h, _ in candidates[1:]:
        # Only merge if reasonably close (gap ≤ CLUSTER_GAP_PX) and score decent
        gap_x = max(0, max(merged_x1, x) - min(merged_x2, x + w))
        gap_y = max(0, max(merged_y1, y) - min(merged_y2, y + h))
        if gap_x <= CLUSTER_GAP_PX and gap_y <= CLUSTER_GAP_PX and score >= MIN_SCORE - 2:
            merged_x1 = min(merged_x1, x)
            merged_y1 = min(merged_y1, y)
            merged_x2 = max(merged_x2, x + w)
            merged_y2 = max(merged_y2, y + h)

    # Add padding and clamp to image bounds
    x1 = max(0,  merged_x1 - PADDING_PX)
    y1 = max(0,  merged_y1 - PADDING_PX)
    x2 = min(W,  merged_x2 + PADDING_PX)
    y2 = min(H,  merged_y2 + PADDING_PX)

    if x2 - x1 < 40 or y2 - y1 < 20:
        return None

    return img.crop((x1, y1, x2, y2))


def _score_component(x: int, y: int, w: int, h: int,
                     area: int, W: int, H: int, max_area: float) -> int:
    """Score a connected component on signature-likeness. Higher = more signature-like."""
    if area < MIN_AREA or area > max_area:
        return -99

    aspect  = w / h if h > 0 else 0
    density = area / (w * h) if w * h > 0 else 0

    # Reject hairline rules and wide banners
    if aspect > 15 or aspect < 0.15:
        return -99

    score = 0

    # 1. Ink density — signatures are sparse (0.05–0.30); printed text is dense (0.5+)
    if 0.05 <= density <= 0.30:
        score += 4
    elif 0.30 < density <= 0.45:
        score += 1
    else:
        score -= 3   # too dense = text/logo

    # 2. Vertical position — prefer bottom 55–96% of page
    y_frac = (y + h / 2) / H
    if 0.55 <= y_frac <= 0.96:
        score += 3
    elif y_frac < 0.30:
        score -= 1   # top of page = likely logo/header

    # 3. Aspect ratio — not a thin vertical stroke, not a wide table rule
    if 0.4 <= aspect <= 6.0:
        score += 2
    else:
        score -= 2

    # 4. Height — signatures need some minimum physical height
    if h >= 80:
        score += 2
    elif h >= 50:
        score += 2
    elif h >= 30:
        score += 1
    else:
        score -= 1

    # 5. Horizontal position — right half of page preferred
    x_frac = (x + w / 2) / W
    if x_frac >= 0.45:
        score += 1

    return score


# ── Helpers ───────────────────────────────────────────────────────────────────

def _has_ink(crop: Image.Image, min_ratio: float = MIN_CROP_INK_RATIO) -> bool:
    """Return True only if the cropped region has meaningful dark ink (not blank)."""
    arr  = np.array(crop.convert("L"))
    _, bw = cv2.threshold(arr, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink_ratio = bw.sum() / 255 / max(bw.size, 1)
    return ink_ratio >= min_ratio


def _pil_to_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()