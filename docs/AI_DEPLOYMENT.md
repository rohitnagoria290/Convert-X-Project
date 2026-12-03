# ConvertX AI: Deployment

> The container snippets below were **not built or run** in the environment where this was developed. Treat them as a
> starting point and test them.

## Local (one machine)
Backend + frontend + Ollama on the same computer. Nothing leaves the machine. See AI_SETUP.md.

## Single server
- Run the backend with **one worker**: chat sessions, workflow jobs and share links are in process memory.
- Put it behind HTTPS (Caddy / nginx). Set `CONVERTX_CORS_ORIGINS` to your site and `CONVERTX_AI_PUBLIC_BASE_URL` to its URL.
- Run Ollama on the same host (bind to 127.0.0.1) or on a GPU box reachable only from the backend.
- Install `tesseract-ocr` (+ languages), `libreoffice`, and optionally `piper`.
- Raise `CONVERTX_CONVERSION_TIMEOUT_SECONDS` if you OCR long documents; workflow steps use a larger (4×) async limit for translation.

## Docker Compose sketch (untested)
```yaml
services:
  ollama: { image: ollama/ollama, volumes: ["ollama:/root/.ollama"] }
  api:
    build: ./backend
    environment:
      CONVERTX_AI_OLLAMA_URL: http://ollama:11434
      CONVERTX_AI_PUBLIC_BASE_URL: https://convertx.example.com
    depends_on: [ollama]
volumes: { ollama: {} }
```
The backend image needs tesseract, libreoffice and the Python requirements.

## Capacity notes
Local LLM inference is CPU/GPU bound and slow on small servers; the heavy-work semaphore protects the classic tools but
a busy model will make chat and translation slow. Cloud providers shift that cost but require consent per request.
