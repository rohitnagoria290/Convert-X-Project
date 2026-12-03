# ConvertX AI: Setup

AI is optional. With nothing installed, every deterministic feature (analysis, privacy, redaction, health, repair,
optimizer, quality, planner, workflows, QR sharing) works.

## 1. Backend
```bash
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt      # adds httpx and segno
cp .env.example .env
uvicorn app.main:app --port 8000
```

## 2. Local language model (recommended)
```bash
ollama pull llama3.2:3b
ollama pull nomic-embed-text
ollama serve
```
Open **AI Workspace → Provider Settings**: it should show Ollama *Reachable* with both models ✓. Change models with
`CONVERTX_AI_OLLAMA_CHAT_MODEL` / `..._EMBED_MODEL`. Small models are weaker, especially for non-English text.

## 3. OCR
Install Tesseract plus languages (`apt install tesseract-ocr tesseract-ocr-hin`, or `brew install tesseract tesseract-lang`).
The OCR page lists the languages actually installed.

## 4. Optional: cloud provider
```
CONVERTX_AI_CLOUD_PROVIDER=groq        # or openai, or custom + CONVERTX_AI_CLOUD_BASE_URL
CONVERTX_AI_CLOUD_API_KEY=...
CONVERTX_AI_CLOUD_CHAT_MODEL=...
```
Keys live only in server environment variables. They are not returned by any endpoint. Cloud is still used **only** when
the user ticks consent on a request.

## 5. Optional: text to speech
Install Piper, download a voice `.onnx`, set `CONVERTX_PIPER_VOICE=/path/voice.onnx`. Or set `CONVERTX_AI_CLOUD_TTS_MODEL`.

## 6. Sharing from a phone
Set `CONVERTX_AI_PUBLIC_BASE_URL` to an address the phone can reach (LAN IP or domain). The UI warns if the link points to localhost.

## 7. Frontend
```bash
cd frontend && npm install && npm run dev      # http://localhost:5173/ai
```
