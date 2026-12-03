# ConvertX AI: Testing

External services are never called: Ollama and cloud providers are `httpx.MockTransport` fakes (`tests/ai_helpers.py`)
that record every call, so tests can assert that the cloud was *not* contacted.

```bash
cd backend && .venv/bin/python -m pytest -q          # 286 backend tests (226 original + 60 AI)
cd frontend && npm test && npm run build              # Vitest + tsc + vite build
```
Backend AI tests: `tests/test_ai_core.py` (providers, consent, status, analysis, privacy, health, accessibility) and
`tests/test_ai_features.py` (chat/RAG, planner, workflows, translation, OCR, optimizer, quality, share, audio, security).
Frontend: `src/pages/ai/Ai.test.tsx`. End-to-end: a Playwright script drove the real servers (see the final report for
the checks and results). Not covered by automated tests: real Ollama/cloud output quality, Piper, Web Speech.
