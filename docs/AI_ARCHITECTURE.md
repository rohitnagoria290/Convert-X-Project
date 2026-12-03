# ConvertX AI: Architecture

## Principle
**Deterministic first, AI second.** Anything that can be computed (text extraction, page counts, PII patterns with
checksums, redaction, compression, OCR, comparison) is computed by ordinary code and can be verified. A language
model is used only where language understanding is the point (answering questions, translating, interpreting unusual
wording) and its output is always labelled and validated.

## Layout
```
backend/app/
  ai/
    config.py, errors.py, schemas.py   settings (CONVERTX_AI_*), typed errors, request/response models
    providers/                         Provider ABC, OllamaProvider (local), OpenAICompatProvider (cloud), factory
    provider_router.py                 consent-aware routing + fallback + recommendation
    runtime.py, capabilities.py        wiring; detects tesseract / libreoffice / ffmpeg / piper at startup
    extract.py                         PDF/DOCX/XLSX/CSV/TXT/MD/JSON -> text with page references
    analysis.py, naming.py             file understanding, name suggestions (suggest only)
    rag.py, chat.py                    chunking, BM25 + optional embeddings, in-memory sessions
    commands.py                        prompt -> validated plan (rules first, optional LLM, always validated)
    actions.py                         THE allowlist: 21 typed actions with pydantic params (extra="forbid")
    workflow.py                        async job manager over actions.REGISTRY, polling, cancel
    privacy.py, health.py, quality.py, optimizer.py, ocr.py, repair.py,
    translate.py, pdf_tools.py, accessibility.py, audio.py, share.py
  api/routes/ai.py                     thin HTTP layer (/api/ai/*, /api/share/*)
frontend/src/pages/ai/                 AI Workspace (14 pages) ; src/components/ai/shared.tsx ; src/lib/aiApi.ts
```

## Request flow
```
Browser ──multipart/JSON──> /api/ai/*  (size + extension + content checks, rate limit on writes)
   │                           │
   │                 ConversionService (temp workdir, executor, semaphore, timeout)  ← same engine as the 19 tools
   │                           │
   │         deterministic code ──────────────┐
   │                           │              │
   │                 ProviderRouter ──> Ollama (local)     only if a model is needed
   │                           └──────> Cloud (consent required, sensitive docs need 2nd consent)
   └── polls /api/ai/workflows/{id} with a secret token
```

## Prompt → action → result
1. `commands.parse_rules` maps words to allowlisted action names; if it can't, an LLM may *propose* JSON.
2. `commands.resolve` validates every step against `actions.REGISTRY` (unknown action ⇒ dropped and reported; params
   validated with `extra="forbid"`; input/output extension chain checked; OCR auto-inserted before text operations on
   scanned PDFs; availability checked against installed tools).
3. The UI shows the plan; the user confirms; only then `/api/ai/workflows` runs it. The server re-validates the steps.

## State
All AI state is in memory and per-process: chat sessions (TTL), workflow jobs, share links. Nothing is persisted.
Restarting the server clears them. Run a single worker (or add shared storage) if you need these to be consistent.

## Design decisions that differ from the brief (honest list)
- **No ChromaDB.** An in-memory vector store (BM25 + cosine over Ollama/cloud embeddings) avoids a heavy dependency and
  disk persistence of document content. Trade-off: no persistence, practical limit of a few documents per session.
- **PaddleOCR not added.** Tesseract (CLI, TSV confidences) only; PaddleOCR is a large dependency and was not evaluated here.
- **LangGraph not used.** The workflow engine is a small allowlisted sequential runner; there was no need for a graph library.
