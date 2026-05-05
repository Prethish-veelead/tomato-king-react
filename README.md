# TomatoKing Extractor — React + FastAPI

A modern React/Vite frontend paired with a FastAPI backend that wraps your
existing Python OCR pipeline (Tesseract, PyMuPDF, OpenCV, OpenAI).

```
frontend/   ← React + Vite + Tailwind (runs on :5173)
backend/    ← FastAPI server  (runs on :8000)
react/      ← Your original Streamlit code (kept as-is)
```

---

## Quick Start

### 1. Backend

```powershell
# From the project root — use your existing venv
cd backend

# Copy your existing Python modules into backend/
copy ..\react\extractor.py          .
copy ..\react\invoice_parser.py     .
copy ..\react\signature_extractor.py .
copy ..\react\excel_writer.py       .
copy ..\react\ai_extractor.py       .

# Install FastAPI additions (everything else is already in your venv)
pip install fastapi uvicorn[standard] python-multipart

# Start the server
uvicorn main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`.  
Swagger docs: `http://localhost:8000/docs`

---

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## API Endpoints

| Method | Path                | Description                                  |
|--------|---------------------|----------------------------------------------|
| POST   | /preview-quality    | OCR pages and return per-page quality scores  |
| GET    | /health             | Health check                                 |
| POST   | /extract            | Upload files, start pipeline, returns job_id |
| GET    | /status/{job_id}    | Poll extraction progress (0-100)             |
| GET    | /results/{job_id}   | Get JSON invoices once done                  |
| GET    | /download/{job_id}  | Stream Excel file                            |

### POST /extract

Form data:
- `files` — one or more PDF/image files
- `force_ai_pages` *(optional)* — comma-separated session page numbers to force AI

---

## Architecture

```
Browser (React)
    │  POST /api/extract  (multipart)
    │  GET  /api/status/{id}  (polling every 1.2s)
    │  GET  /api/results/{id}
    │  GET  /api/download/{id}
    ▼
FastAPI  (main.py)
    ├── extractor.py          ← PyMuPDF + Tesseract OCR
    ├── invoice_parser.py     ← Rules engine (TK Fresh / PR / generic)
    ├── signature_extractor.py← TSV anchor + OpenCV fallback
    ├── ai_extractor.py       ← Azure OpenAI fallback
    └── excel_writer.py       ← openpyxl workbook
```

---

## Environment Variables (AI fallback)

Create `backend/.env`:

```
AZURE_OPENAI_KEY=your_key
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
```

Without these, AI fallback is silently disabled.

---

## Feature Parity with Streamlit

| Streamlit Feature              | React equivalent                              |
|-------------------------------|-----------------------------------------------|
| File upload + multi-file      | DropZone (drag & drop, multi-select)          |
| Page preview + manual AI/OCR  | Preview gallery with per-page OCR / AI toggle |
| Pipeline step progress bar    | ProgressPanel (step-by-step with % polling)   |
| Invoice summary table         | InvoiceSummaryTable (sortable, clickable rows)|
| Per-invoice drill-down        | InvoiceDetail panel (TK Fresh + PR layouts)   |
| Excel download button         | DownloadBar → direct /download/{id} link      |
| Comparison mode               | CompareView (split panel, invoice picker)     |
| Confidence badges             | Color-coded % tags (green/amber/red)          |
| Voided rows                   | Strikethrough red rows in line-item table     |
| AI-filled fields              | Blue `AI` badges via `field_meta`             |
| AI-filled rows                | Amber highlight rows                          |
| Signature detection flag      | PenLine icon in summary + field in detail     |
