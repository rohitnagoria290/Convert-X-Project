# ConvertX

A self-hostable file converter: images, PDFs, documents and data files. React + TypeScript + Vite + Tailwind frontend, FastAPI backend. Every conversion is real; nothing is simulated.

```
convertx/
├── backend/    FastAPI app (app/), pytest suite (tests/), requirements*.txt, .env.example
└── frontend/   React app (src/), Vitest tests, .env.example
```

## Tools (19)

| Area | Tools |
|---|---|
| Images | Convert (PNG/JPG/WebP/BMP, optional resize/quality), resize, compress (lossy), images → PDF |
| PDF | Merge, split, extract pages, info, PDF → images, compress (lossy), PDF → text, PDF → Word (best effort, text only) |
| Documents | Text → PDF, Word (.docx) → PDF (needs LibreOffice) |
| Data | CSV ↔ Excel, JSON ↔ CSV, JSON formatter/validator |

## Setup

Requirements: Python 3.11 or 3.12, Node 20+, and optionally LibreOffice (only for Word → PDF; that tool is shown as unavailable without it).

### macOS
```bash
brew install python@3.12 node
brew install --cask libreoffice          # optional
cd backend && python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```
In a second terminal:
```bash
cd frontend && npm install && npm run dev      # http://localhost:5173
```

### Windows (PowerShell)
```powershell
winget install Python.Python.3.12 OpenJS.NodeJS LibreOffice.LibreOffice   # LibreOffice optional
cd backend; py -3.12 -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```
Second terminal: `cd frontend; npm install; npm run dev`.
If LibreOffice isn't on PATH, set `CONVERTX_LIBREOFFICE_PATH` in `backend/.env` (e.g. `C:\Program Files\LibreOffice\program\soffice.exe`).

### Troubleshooting
- **"ConvertX can't reach its server"**: start the backend, and make sure the frontend's address is in `CONVERTX_ALLOWED_ORIGINS`.
- **Word → PDF unavailable**: install LibreOffice or set `CONVERTX_LIBREOFFICE_PATH`.
- **PowerShell blocks activation**: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Tests
```bash
cd backend && pytest                    # 226 tests
cd frontend && npm test && npm run build   # 29 tests, typecheck, production build
```
One harmless `httpx` TestClient deprecation warning appears in the backend run.

## Limits and honest caveats
- 50 MB per file (`CONVERTX_MAX_UPLOAD_MB`), 300 PDF pages, 50 MP images, 60 s per conversion, 30 requests/min per client.
- PDF → Word keeps text only (no layout, tables, images). PDF → text cannot read scanned pages (no OCR).
- Password-protected PDF/Office files are rejected. Animated images use the first frame. Camera metadata (EXIF) is stripped.
- CSV values stay text unless number detection is on; formulas are never created or evaluated.
- Rate limiting and download state are in memory, so run **one** server process (or add sticky sessions plus a shared store before scaling out).

## Privacy summary
No accounts, analytics, cookies or third-party requests (fonts are self-hosted; the browser test saw only localhost traffic). Uploads are deleted when conversion ends; results are deleted after first download or after 15 minutes. File names and contents are not logged. Download links are 256-bit random tokens. Whoever hosts the server can technically see files in transit, so self-host for sensitive material.

## Licensing note
The backend uses **PyMuPDF, which is AGPL-3.0**. Running ConvertX as a public network service means you must offer your users the corresponding source, or buy a commercial PyMuPDF licence. Review this before deploying.

## Deployment
1. **Backend**: `pip install -r requirements.txt`; run `uvicorn app.main:app --host 0.0.0.0 --port 8000` (one worker) behind HTTPS. Set `CONVERTX_ALLOWED_ORIGINS` to your site's origin. Install LibreOffice on the host if you want Word → PDF.
2. **Frontend**: `cd frontend && VITE_API_BASE_URL=https://api.example.com npm run build`, then serve `dist/` from any static host. Leave `VITE_API_BASE_URL` empty if a reverse proxy serves the API at `/api` on the same origin.
3. **Reverse proxy** (nginx/Caddy): terminate TLS, set `client_max_body_size 100m`, forward `X-Forwarded-For`, and use a long read timeout (≥ 90 s).
4. No secrets are needed anywhere; never put any in `VITE_*` variables, which are public.

## ConvertX AI (optional)
An AI Workspace at `/ai`: chat with files, analysis, prompt-based conversion, OCR, translation, privacy redaction,
file health/repair, PDF target-size optimizer, accessibility checks, audio, workflows and QR sharing. It is local-first,
works without any model for the deterministic features, and never sends document content to a cloud model without
per-request consent. See `docs/AI_SETUP.md`, `docs/AI_FEATURES.md` (what really works), `docs/AI_SECURITY.md`.
