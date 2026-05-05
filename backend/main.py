# """
# TomatoKing Extractor - FastAPI backend.

# This wraps the existing OCR/parsing pipeline in a small REST API so the React
# frontend can upload files, poll progress, fetch results, and download Excel.
# """

# from __future__ import annotations

# import tempfile
# import threading
# import uuid
# from pathlib import Path

# from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
# from fastapi.middleware.cors import CORSMiddleware
# from fastapi.responses import FileResponse
# import uvicorn

# app = FastAPI(title="TomatoKing Extractor API", version="1.0.0")

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=["http://localhost:5173", "http://localhost:3000"],
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )

# jobs: dict[str, dict] = {}

# UPLOAD_DIR = Path(tempfile.gettempdir()) / "tomato_king_uploads"
# OUTPUT_DIR = Path(tempfile.gettempdir()) / "tomato_king_outputs"
# UPLOAD_DIR.mkdir(exist_ok=True)
# OUTPUT_DIR.mkdir(exist_ok=True)


# def _save_uploads(job_id: str, files: list[UploadFile]) -> list[str]:
#     saved_paths: list[str] = []
#     for f in files:
#         dest = UPLOAD_DIR / f"{job_id}_{f.filename}"
#         dest.write_bytes(f.file.read())
#         saved_paths.append(str(dest))
#     return saved_paths


# def _run_pipeline(job_id: str, file_paths: list[str], force_ai_pages: list[int] | None = None) -> None:
#     """Run OCR, parse invoices, optionally merge AI results, then write Excel."""
#     try:
#         jobs[job_id]["status"] = "running"
#         jobs[job_id]["progress"] = 5
#         jobs[job_id]["step"] = "Loading files"

#         from extractor import extract_file_content
#         from invoice_parser import parse_document, split_into_invoices
#         from excel_writer import write_invoices_to_excel
#         from signature_extractor import extract_signature_from_page

#         try:
#             from ai_extractor import (
#                 extract_with_ai,
#                 merge_ai_into_regex,
#                 needs_ai_header_fill,
#                 quality_gate,
#             )
#             ai_available = True
#         except Exception:
#             ai_available = False

#         jobs[job_id]["progress"] = 15
#         jobs[job_id]["step"] = "Running OCR"
#         all_pages = []
#         for fp in file_paths:
#             pages = extract_file_content(fp)
#             for p in pages:
#                 p["source_pdf"] = Path(fp).name
#             all_pages.extend(pages)

#         jobs[job_id]["progress"] = 35
#         jobs[job_id]["step"] = "Grouping invoices"
#         groups = split_into_invoices(all_pages)

#         force_ai_pages = set(force_ai_pages or [])
#         invoices = []

#         for grp in groups:
#             parsed = parse_document(grp["page_texts"], grp["all_lines"])
#             parsed["pages"] = grp["pages"]

#             if ai_available:
#                 for page_img in grp["page_images"]:
#                     page_obj = next((p for p in all_pages if p["image"] is page_img), None)
#                     if page_obj is None:
#                         continue

#                     page_num = page_obj["page_num"]
#                     needs_ai, _reason = quality_gate(page_obj, parsed.get("line_items") or [])
#                     if needs_ai or page_num in force_ai_pages:
#                         ai_result = extract_with_ai(page_obj)
#                         if ai_result:
#                             parsed["line_items"] = merge_ai_into_regex(
#                                 parsed.get("line_items") or [],
#                                 ai_result,
#                             )
#                             parsed = needs_ai_header_fill(parsed, ai_result)

#             for page_img in grp["page_images"]:
#                 page_obj = next((p for p in all_pages if p["image"] is page_img), None)
#                 if page_obj is None:
#                     continue
#                 sig = extract_signature_from_page(page_obj)
#                 if sig:
#                     parsed["signature_image"] = sig
#                     break

#             invoices.append(parsed)

#         jobs[job_id]["progress"] = 75
#         jobs[job_id]["step"] = "Writing Excel"

#         excel_path = OUTPUT_DIR / f"{job_id}.xlsx"
#         write_invoices_to_excel(invoices, str(excel_path))

#         result_invoices = []
#         for inv in invoices:
#             safe_inv = {k: v for k, v in inv.items() if k not in ("pages", "signature_image")}
#             safe_inv["has_signature"] = bool(inv.get("signature_image"))
#             safe_inv["page_count"] = len(inv.get("pages", []))
#             safe_inv["page_meta"] = [
#                 {
#                     "page_num": p.get("page_num"),
#                     "avg_confidence": p.get("avg_confidence", 0),
#                     "source_pdf": p.get("source_pdf", ""),
#                 }
#                 for p in inv.get("pages", [])
#             ]
#             result_invoices.append(safe_inv)

#         jobs[job_id]["status"] = "done"
#         jobs[job_id]["progress"] = 100
#         jobs[job_id]["step"] = "Complete"
#         jobs[job_id]["result"] = result_invoices
#         jobs[job_id]["excel_path"] = str(excel_path)

#     except Exception as exc:
#         import traceback

#         jobs[job_id]["status"] = "error"
#         jobs[job_id]["error"] = str(exc)
#         jobs[job_id]["traceback"] = traceback.format_exc()


# @app.get("/health")
# def health():
#     return {"status": "ok"}


# @app.post("/extract")
# async def extract(
#     background_tasks: BackgroundTasks,
#     files: list[UploadFile] = File(...),
#     force_ai_pages: str = "",
# ):
#     """Upload files and start the pipeline in the background."""
#     job_id = str(uuid.uuid4())
#     saved_paths = []

#     for f in files:
#         dest = UPLOAD_DIR / f"{job_id}_{f.filename}"
#         content = await f.read()
#         dest.write_bytes(content)
#         saved_paths.append(str(dest))

#     force_pages = []
#     if force_ai_pages.strip():
#         try:
#             force_pages = [int(x) for x in force_ai_pages.split(",") if x.strip()]
#         except ValueError:
#             force_pages = []

#     jobs[job_id] = {
#         "status": "queued",
#         "progress": 0,
#         "step": "Queued",
#         "files": [f.filename for f in files],
#         "result": None,
#         "error": None,
#         "excel_path": None,
#     }

#     t = threading.Thread(target=_run_pipeline, args=(job_id, saved_paths, force_pages), daemon=True)
#     t.start()

#     return {"job_id": job_id}


# @app.get("/status/{job_id}")
# def get_status(job_id: str):
#     if job_id not in jobs:
#         raise HTTPException(status_code=404, detail="Job not found")
#     job = jobs[job_id]
#     return {
#         "job_id": job_id,
#         "status": job["status"],
#         "progress": job["progress"],
#         "step": job["step"],
#         "error": job.get("error"),
#     }


# @app.get("/results/{job_id}")
# def get_results(job_id: str):
#     if job_id not in jobs:
#         raise HTTPException(status_code=404, detail="Job not found")
#     job = jobs[job_id]
#     if job["status"] != "done":
#         raise HTTPException(status_code=400, detail=f"Job status: {job['status']}")
#     return {"invoices": job["result"]}


# @app.get("/download/{job_id}")
# def download_excel(job_id: str):
#     if job_id not in jobs:
#         raise HTTPException(status_code=404, detail="Job not found")
#     job = jobs[job_id]
#     if job["status"] != "done" or not job["excel_path"]:
#         raise HTTPException(status_code=400, detail="Excel not ready")
#     excel_path = Path(job["excel_path"])
#     if not excel_path.exists():
#         raise HTTPException(status_code=404, detail="Excel file missing")
#     return FileResponse(
#         path=str(excel_path),
#         filename="TomatoKing_Extracted.xlsx",
#         media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
#     )


# if __name__ == "__main__":
#     uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
"""
TomatoKing Extractor — FastAPI backend (corrected).

Fixes applied vs. generated version:
  1. page_meta built from all_pages lookup (grp["pages"] is list[int], not list[dict])
  2. doc_type normalised to "TK Fresh" / "Purchase Receipt" for the frontend
  3. invoice_date aliased to "date" so the React table renders it
  4. AI + signature loops rewritten to iterate all_pages directly (no image-identity trick)
"""

from __future__ import annotations

import tempfile
import threading
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import uvicorn

# ── App setup ─────────────────────────────────────────────────────────────────
app = FastAPI(title="TomatoKing Extractor API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

jobs: dict[str, dict] = {}

UPLOAD_DIR = Path(tempfile.gettempdir()) / "tomato_king_uploads"
OUTPUT_DIR = Path(tempfile.gettempdir()) / "tomato_king_outputs"
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

# ── doc_type normaliser ───────────────────────────────────────────────────────
_DOC_TYPE_LABELS = {
    "tk_fresh_invoice": "TK Fresh",
    "purchase_receipt":  "Purchase Receipt",
    "generic":           "Generic",
}


def _normalise_doc_type(raw: str) -> str:
    return _DOC_TYPE_LABELS.get(str(raw).lower().replace(" ", "_"), raw)


def _original_upload_name(saved_path: str) -> str:
    """
    Recover the browser-uploaded filename from the temp file name.

    Uploads are stored as `{job_id}_{original_name}`, so splitting once
    restores the original name even when the filename itself contains
    underscores.
    """
    name = Path(saved_path).name
    return name.split("_", 1)[1] if "_" in name else name


def _quality_label(avg_confidence: float) -> str:
    if avg_confidence >= 80:
        return "Clear"
    if avg_confidence >= 55:
        return "Moderate"
    return "Low"


def _load_pages(file_paths: list[str]) -> list[dict]:
    """OCR all uploads and assign a stable session page number across files."""
    from extractor import extract_file_content

    all_pages: list[dict] = []
    session_page = 0
    for fp in file_paths:
        pages = extract_file_content(fp)
        original_name = _original_upload_name(fp)
        for page in pages:
            session_page += 1
            page["source_pdf"] = original_name
            page["source_page_num"] = page.get("page_num", session_page)
            page["session_page_num"] = session_page
            page["page_num"] = session_page
            page["quality_label"] = _quality_label(float(page.get("avg_confidence", 100) or 100))
            all_pages.append(page)
    return all_pages


def _estimate_structure_confidence(parsed: dict, page_confidences: list[float]) -> float:
    header_keys = [
        "invoice_number", "invoice_date", "salesman", "customer_id",
        "total_due", "subtotal", "receipt_number", "receipt_date",
        "vendor", "po_number",
    ]
    header_hits = sum(1 for key in header_keys if parsed.get(key))
    header_score = header_hits / max(len(header_keys), 1)
    page_score = (sum(page_confidences) / len(page_confidences)) / 100 if page_confidences else 0.0
    return round((header_score * 0.55) + (page_score * 0.45), 2)


def _build_field_meta(parsed: dict, ocr_snapshot: dict, ai_pages: list[int]) -> dict:
    field_keys = [
        "invoice_number", "invoice_date", "date", "salesman", "customer_id",
        "territory", "delivery_slip", "po_number", "terms", "subtotal",
        "total_due", "hst_gst_number", "receipt_number", "receipt_date",
        "po_date", "vendor_id", "vendor", "bill_to", "ship_to",
    ]
    meta: dict = {}
    ai_routed = bool(ai_pages)
    for key in field_keys:
        value = parsed.get(key)
        if value in (None, ""):
            continue
        source = "ocr"
        if ai_routed and str(ocr_snapshot.get(key, "")).strip() != str(value).strip():
            source = "ai"
        meta[key] = {
            "value": value,
            "source": source,
            "confidence": 0.91 if source == "ai" else 0.99,
        }
    return meta


def _run_pipeline2(
    job_id: str,
    file_paths: list[str],
    force_ai_pages: list[int] | None = None,
) -> None:
    """Clean pipeline used by the React frontend."""
    try:
        jobs[job_id].update(status="running", progress=5, step="Loading files")

        from invoice_parser import parse_document, split_into_invoices
        from excel_writer import write_invoices_to_excel
        from signature_extractor import extract_signature_from_page
        from matcher import attach_ai_receipt_matches
        from invoice_parser import validate_totals

        ai_available = False
        quality_gate = merge_ai_into_regex = extract_with_ai = needs_ai_header_fill = None
        try:
            from ai_extractor import (
                quality_gate,
                extract_with_ai,
                merge_ai_into_regex,
                needs_ai_header_fill,
            )
            ai_available = True
        except Exception:
            pass

        jobs[job_id].update(progress=15, step="Running OCR")
        all_pages = _load_pages(file_paths)
        page_index: dict[int, dict] = {p["page_num"]: p for p in all_pages}

        jobs[job_id].update(progress=30, step="Grouping invoices")
        groups = split_into_invoices(all_pages)
        force_set = set(force_ai_pages or [])
        invoices: list[dict] = []

        jobs[job_id].update(progress=40, step="Parsing invoices")
        for grp in groups:
            parsed = parse_document(grp["page_texts"], grp["all_lines"])
            parsed["pages"] = grp["pages"]

            page_confidences = [
                float(page_index[pn].get("avg_confidence", 100))
                for pn in grp["pages"]
                if pn in page_index
            ]
            parsed["structure_confidence"] = _estimate_structure_confidence(parsed, page_confidences)
            parsed["unknown_structure"] = parsed["structure_confidence"] < 0.70
            ocr_snapshot = {
                key: parsed.get(key)
                for key in [
                    "invoice_number", "invoice_date", "salesman", "customer_id",
                    "total_due", "subtotal", "receipt_number", "receipt_date",
                    "vendor", "po_number",
                ]
            }

            ai_pages_for_invoice: list[int] = []
            if ai_available:
                for page_num in grp["pages"]:
                    page_obj = page_index.get(page_num)
                    if page_obj is None:
                        continue
                    needs_ai, _reason = quality_gate(page_obj, parsed.get("line_items") or [])
                    if needs_ai or page_num in force_set or parsed["unknown_structure"]:
                        ai_result = extract_with_ai(page_obj)
                        if ai_result:
                            parsed["line_items"] = merge_ai_into_regex(
                                parsed.get("line_items") or [],
                                ai_result,
                            )
                            parsed = needs_ai_header_fill(parsed, ai_result)
                            ai_pages_for_invoice.append(page_num)
                            page_obj["ai_used"] = True

            for page_num in grp["pages"]:
                page_obj = page_index.get(page_num)
                if page_obj is None:
                    continue
                sig = extract_signature_from_page(page_obj)
                if sig:
                    parsed["signature_image"] = sig
                    break

            parsed["pages_processed_by_ai"] = ai_pages_for_invoice
            parsed["field_meta"] = _build_field_meta(parsed, ocr_snapshot, ai_pages_for_invoice)

            invoices.append(parsed)

        jobs[job_id].update(progress=60, step="Matching receipts")
        attach_ai_receipt_matches(invoices)
        jobs[job_id].update(progress=75, step="Writing Excel")
        excel_path = OUTPUT_DIR / f"{job_id}.xlsx"
        write_invoices_to_excel(invoices, str(excel_path))

        result_invoices = []
        for inv in invoices:
            safe = {
                k: v
                for k, v in inv.items()
                if k not in ("pages", "signature_image", "raw_text")
                and not hasattr(v, "save")
            }
            safe["doc_type"] = _normalise_doc_type(safe.get("doc_type", ""))
            if "invoice_date" in safe and "date" not in safe:
                safe["date"] = safe["invoice_date"]
            safe["has_signature"] = bool(inv.get("signature_image"))
            safe["page_count"] = len(inv.get("pages", []))
            safe["pages_processed_by_ai"] = inv.get("pages_processed_by_ai", [])
            safe["structure_confidence"] = inv.get("structure_confidence")
            safe["unknown_structure"] = inv.get("unknown_structure", False)
            safe["field_meta"] = inv.get("field_meta", {})
            if safe.get("doc_type") == "TK Fresh":
                totals = validate_totals(inv)
                safe["calculated_total"] = totals.get("calculated")
                safe["match"] = totals.get("match")
                safe["diff"] = totals.get("diff")
            safe["page_meta"] = [
                {
                    "page_num": page_index[pn]["page_num"],
                    "session_page_num": page_index[pn].get("session_page_num", pn),
                    "source_page_num": page_index[pn].get("source_page_num", pn),
                    "avg_confidence": round(page_index[pn].get("avg_confidence", 0), 1),
                    "ai_used": page_index[pn].get("ai_used", False),
                    "quality_label": page_index[pn].get("quality_label", _quality_label(page_index[pn].get("avg_confidence", 0))),
                    "source_pdf": page_index[pn].get("source_pdf", ""),
                }
                for pn in inv.get("pages", [])
                if pn in page_index
            ]
            result_invoices.append(safe)

        jobs[job_id].update(
            status="done",
            progress=100,
            step="Complete",
            result=result_invoices,
            excel_path=str(excel_path),
        )

    except Exception as exc:
        import traceback
        jobs[job_id].update(
            status="error",
            error=str(exc),
            traceback=traceback.format_exc(),
        )


# ── Pipeline ──────────────────────────────────────────────────────────────────

def _run_pipeline(
    job_id: str,
    file_paths: list[str],
    force_ai_pages: list[int] | None = None,
) -> None:
    """OCR → group → parse → (AI) → signature → Excel → JSON result."""
    try:
        jobs[job_id].update(status="running", progress=5, step="Loading files")

        # ── Lazy imports (keep startup fast) ──────────────────────────────
        from extractor import extract_file_content
        from invoice_parser import parse_document, split_into_invoices
        from excel_writer import write_invoices_to_excel
        from signature_extractor import extract_signature_from_page
        from matcher import attach_ai_receipt_matches

        ai_available = False
        quality_gate = merge_ai_into_regex = extract_with_ai = needs_ai_header_fill = None
        try:
            from ai_extractor import (
                quality_gate,
                extract_with_ai,
                merge_ai_into_regex,
                needs_ai_header_fill,
            )
            ai_available = True
        except Exception:
            pass

        # ── Step 1: OCR ───────────────────────────────────────────────────
        jobs[job_id].update(progress=15, step="Running OCR")
        all_pages: list[dict] = []
        for fp in file_paths:
            pages = extract_file_content(fp)
            for p in pages:
                p["source_pdf"] = Path(fp).name
            all_pages.extend(pages)

        # Build a page_num → page_dict index for O(1) lookup later
        page_index: dict[int, dict] = {p["page_num"]: p for p in all_pages}

        # ── Step 2: Group pages into logical invoices ─────────────────────
        jobs[job_id].update(progress=30, step="Grouping invoices")
        groups = split_into_invoices(all_pages)
        # grp keys: pages (list[int]), page_images (list[PIL]), page_texts (list[str]),
        #           all_lines (list[dict]), doc_type, id_hint

        force_set = set(force_ai_pages or [])
        invoices: list[dict] = []

        jobs[job_id].update(progress=40, step="Parsing invoices")

        for grp_idx, grp in enumerate(groups):
            parsed = parse_document(grp["page_texts"], grp["all_lines"])
            # grp["pages"] is a list of int page numbers
            parsed["pages"] = grp["pages"]  # keep as int list; we resolve below

            # ── Step 3: AI fallback (per page) ────────────────────────────
            if ai_available:
                for page_num in grp["pages"]:
                    page_obj = page_index.get(page_num)
                    if page_obj is None:
                        continue

                    needs_ai, _reason = quality_gate(page_obj, parsed.get("line_items") or [])
                    if needs_ai or page_num in force_set:
                        ai_result = extract_with_ai(page_obj)
                        if ai_result:
                            parsed["line_items"] = merge_ai_into_regex(
                                parsed.get("line_items") or [],
                                ai_result,
                            )
                            parsed = needs_ai_header_fill(parsed, ai_result)
                            # Tag page so the UI can show the AI badge
                            page_obj["ai_used"] = True

            # ── Step 4: Signature detection (first match wins) ────────────
            for page_num in grp["pages"]:
                page_obj = page_index.get(page_num)
                if page_obj is None:
                    continue
                sig = extract_signature_from_page(page_obj)
                if sig:
                    parsed["signature_image"] = sig
                    break

            invoices.append(parsed)

        # ── Step 5: Excel export ──────────────────────────────────────────
        jobs[job_id].update(progress=75, step="Writing Excel")
        excel_path = OUTPUT_DIR / f"{job_id}.xlsx"
        write_invoices_to_excel(invoices, str(excel_path))

        # ── Step 6: Build JSON-safe result ────────────────────────────────
        result_invoices = []
        for inv in invoices:
            # Drop non-serialisable fields (PIL images, raw bytes)
            safe = {
                k: v
                for k, v in inv.items()
                if k not in ("pages", "signature_image", "raw_text")
                and not hasattr(v, "save")  # catch any stray PIL Image
            }

            # ── Normalise doc_type for the frontend ──
            safe["doc_type"] = _normalise_doc_type(safe.get("doc_type", ""))

            # ── Alias invoice_date → date so the table renders it ─────────
            if "invoice_date" in safe and "date" not in safe:
                safe["date"] = safe["invoice_date"]

            # ── Metadata ─────────────────────────────────────────────────
            safe["has_signature"] = bool(inv.get("signature_image"))
            safe["page_count"]    = len(inv.get("pages", []))

            # page_meta: resolve int page numbers → full metadata via page_index
            safe["page_meta"] = [
                {
                    "page_num":        page_index[pn]["page_num"],
                    "avg_confidence":  round(page_index[pn].get("avg_confidence", 0), 1),
                    "ai_used":         page_index[pn].get("ai_used", False),
                    "source_pdf":      page_index[pn].get("source_pdf", ""),
                }
                for pn in inv.get("pages", [])
                if pn in page_index
            ]

            result_invoices.append(safe)

        jobs[job_id].update(
            status="done",
            progress=100,
            step="Complete",
            result=result_invoices,
            excel_path=str(excel_path),
        )

    except Exception as exc:
        import traceback
        jobs[job_id].update(
            status="error",
            error=str(exc),
            traceback=traceback.format_exc(),
        )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/extract")
async def extract(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    force_ai_pages: str = "",
):
    """Upload files and start the extraction pipeline."""
    job_id = str(uuid.uuid4())
    saved_paths: list[str] = []

    for f in files:
        dest = UPLOAD_DIR / f"{job_id}_{f.filename}"
        dest.write_bytes(await f.read())
        saved_paths.append(str(dest))

    force_pages: list[int] = []
    if force_ai_pages.strip():
        try:
            force_pages = [int(x) for x in force_ai_pages.split(",") if x.strip()]
        except ValueError:
            pass

    jobs[job_id] = {
        "status":     "queued",
        "progress":   0,
        "step":       "Queued",
        "files":      [f.filename for f in files],
        "result":     None,
        "error":      None,
        "traceback":  None,
        "excel_path": None,
    }

    t = threading.Thread(
        target=_run_pipeline2,
        args=(job_id, saved_paths, force_pages),
        daemon=True,
    )
    t.start()

    return {"job_id": job_id}


@app.get("/status/{job_id}")
def get_status(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    job = jobs[job_id]
    return {
        "job_id":   job_id,
        "status":   job["status"],
        "progress": job["progress"],
        "step":     job["step"],
        "error":    job.get("error"),
    }


@app.post("/preview-quality")
async def preview_quality(files: list[UploadFile] = File(...)):
    """Return per-page quality scores before the user confirms processing."""
    job_id = str(uuid.uuid4())
    saved_paths: list[str] = []
    for f in files:
        dest = UPLOAD_DIR / f"{job_id}_{f.filename}"
        dest.write_bytes(await f.read())
        saved_paths.append(str(dest))

    pages = _load_pages(saved_paths)
    return {
        "pages": [
            {
                "file_name": p.get("source_pdf", ""),
                "page_num": p.get("source_page_num", p.get("page_num")),
                "session_page_num": p.get("session_page_num", p.get("page_num")),
                "avg_confidence": round(float(p.get("avg_confidence", 100) or 100), 1),
                "quality_label": p.get("quality_label", _quality_label(float(p.get("avg_confidence", 100) or 100))),
                "doc_type_hint": "unknown",
            }
            for p in pages
        ],
        "page_count": len(pages),
    }


@app.get("/results/{job_id}")
def get_results(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    job = jobs[job_id]
    if job["status"] != "done":
        raise HTTPException(status_code=400, detail=f"Job status: {job['status']}")
    return {"invoices": job["result"]}


@app.get("/debug/{job_id}")
def debug_job(job_id: str):
    """Dev endpoint — shows full traceback if the job errored."""
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return jobs[job_id]


@app.get("/download/{job_id}")
def download_excel(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    job = jobs[job_id]
    if job["status"] != "done" or not job["excel_path"]:
        raise HTTPException(status_code=400, detail="Excel not ready")
    excel_path = Path(job["excel_path"])
    if not excel_path.exists():
        raise HTTPException(status_code=404, detail="Excel file missing on disk")
    return FileResponse(
        path=str(excel_path),
        filename="TomatoKing_Extracted.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
