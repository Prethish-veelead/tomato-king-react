"""  
OCR-first document extractor (v2).

Supports scanned PDFs and standalone image uploads.
Returns full page text (for regex parsing) + line-grouped TSV (for table/signature
extraction) + the original page image (for cropping signatures).

Requires: tesseract-ocr on PATH. PyMuPDF handles PDF rendering without Poppler on Windows.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Dict, Any

import fitz  # PyMuPDF — no Poppler required on Windows
import pytesseract
from pytesseract import Output
from PIL import Image, ImageOps, ImageSequence
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

logger = logging.getLogger(__name__)

DEFAULT_DPI = 300
TESSERACT_CONFIG = "--oem 1 --psm 6"
MIN_CONFIDENCE = 30


def extract_pdf_content(pdf_path: str, dpi: int = DEFAULT_DPI) -> List[Dict[str, Any]]:
    """Backward-compatible wrapper for PDF inputs."""
    return extract_file_content(pdf_path, dpi=dpi)


def extract_file_content(file_path: str, dpi: int = DEFAULT_DPI) -> List[Dict[str, Any]]:
    """OCR a PDF or image file and return one page dict per rendered page/frame."""
    suffix = Path(file_path).suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf_content(file_path, dpi=dpi)
    return _extract_image_content(file_path)


def _extract_pdf_content(pdf_path: str, dpi: int = DEFAULT_DPI) -> List[Dict[str, Any]]:
    """Render every page of a PDF with PyMuPDF, then OCR with Tesseract.
    No Poppler required — works on Windows, macOS, and Linux.
    """
    doc = fitz.open(pdf_path)
    zoom = dpi / 72.0          # PDF points are 72 dpi; scale up to target dpi
    mat = fitz.Matrix(zoom, zoom)
    pages = []

    for page_num in range(len(doc)):
        fitz_page = doc[page_num]
        pix = fitz_page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        full_text = pytesseract.image_to_string(img, config=TESSERACT_CONFIG)
        tsv = pytesseract.image_to_data(
            img, output_type=Output.DICT, config=TESSERACT_CONFIG
        )
        lines = _group_words_into_lines(tsv)

        # Compute average word confidence for this page (used by AI quality gate)
        confs = [
            int(float(c)) for c in tsv.get("conf", [])
            if str(c).strip() not in ("-1", "", "conf")
        ]
        avg_confidence = round(sum(confs) / len(confs), 1) if confs else 100.0

        pages.append({
            "page_num":       page_num + 1,
            "image":          img,
            "size":           img.size,
            "text":           full_text,
            "lines":          lines,
            "tsv":            tsv,
            "avg_confidence": avg_confidence,  # NEW: used by AI quality gate
        })

    doc.close()
    return pages


def _extract_image_content(image_path: str) -> List[Dict[str, Any]]:
    """OCR a standalone image file. Multi-frame images become multiple pages."""
    pages: List[Dict[str, Any]] = []
    with Image.open(image_path) as img:
        for page_num, frame in enumerate(ImageSequence.Iterator(img), start=1):
            page_img = ImageOps.exif_transpose(frame).convert("RGB")

            full_text = pytesseract.image_to_string(page_img, config=TESSERACT_CONFIG)
            tsv = pytesseract.image_to_data(
                page_img, output_type=Output.DICT, config=TESSERACT_CONFIG
            )
            lines = _group_words_into_lines(tsv)

            confs = [
                int(float(c)) for c in tsv.get("conf", [])
                if str(c).strip() not in ("-1", "", "conf")
            ]
            avg_confidence = round(sum(confs) / len(confs), 1) if confs else 100.0

            pages.append({
                "page_num":       page_num,
                "image":          page_img,
                "size":           page_img.size,
                "text":           full_text,
                "lines":          lines,
                "tsv":            tsv,
                "avg_confidence": avg_confidence,
            })

    return pages


def _group_words_into_lines(tsv: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Cluster Tesseract words into text lines using (block, par, line) keys."""
    buckets: Dict[tuple, List[Dict[str, Any]]] = {}
    for i in range(len(tsv["text"])):
        text = tsv["text"][i].strip()
        if not text:
            continue
        try:
            conf = int(float(tsv["conf"][i]))
        except (ValueError, TypeError):
            conf = -1
        if conf != -1 and conf < MIN_CONFIDENCE:
            continue
        key = (tsv["block_num"][i], tsv["par_num"][i], tsv["line_num"][i])
        buckets.setdefault(key, []).append({
            "text": text,
            "left": tsv["left"][i],
            "top": tsv["top"][i],
            "width": tsv["width"][i],
            "height": tsv["height"][i],
            "conf": conf,
        })

    lines = []
    for words in buckets.values():
        words.sort(key=lambda w: w["left"])
        avg_top = sum(w["top"] for w in words) / len(words)
        line_text = " ".join(w["text"] for w in words)
        lines.append({"y": avg_top, "text": line_text, "words": words})

    lines.sort(key=lambda ln: ln["y"])
    return lines
