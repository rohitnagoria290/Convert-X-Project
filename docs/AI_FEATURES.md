# ConvertX AI: Features and their real status

Status key: **Works** = implemented and tested here with no external service. **Needs model** = works only when Ollama
or a consented cloud provider is reachable. **Needs tool** = needs an OS tool on the server.

| # | Feature | Status | Notes / limits |
|---|---|---|---|
| 0 | AI foundation, provider status, Command Center | Works | `/api/ai/status` reports what is *actually* reachable |
| 1 | File analysis (type, language, headings, dates/amounts, naming ideas) | Works | Document-kind and language are heuristics and labelled as guesses. Optional AI summary needs a model |
| 2 | Chat with Files (RAG, page citations) | Needs model for written answers | Without a model: returns matching passages (extractive). No match ⇒ "could not find", no model call |
| 3 | Prompt conversion | Works (rule parser); LLM parser needs model | English and common Hinglish phrasing. Only the 21 allowlisted actions can ever run |
| 4 | Conversion planner | Works | e.g. scanned PDF → OCR → Word is inserted automatically; incompatible chains are reported |
| 5 | OCR | Needs tool (Tesseract) | Per-page confidence; low-confidence pages flagged; handwriting is **not** reliably supported |
| 6 | Convert + Translate | Needs model | Numbers, dates, emails, URLs and acronyms are protected with placeholders and verified; unverifiable paragraphs stay in the original language and are reported |
| 7 | Format preservation / comparison | Works | Deterministic comparison of words, order, numbers, structure |
| 8 | Quality report | Works | A weighted *checklist* score, explicitly not an accuracy percentage; AI estimates are never mixed in |
| 9 | Privacy Shield | Works | Aadhaar (Verhoeff), card (Luhn), PAN, phone, email, IFSC, etc. Redaction removes the text (PDF `apply_redactions`) and re-opens the file to verify. Names and free text are not detected |
| 10 | File Health | Works | Structure/signature/readability. **Not** a malware scan |
| 11 | Repair assistant | Works (best effort) | Always writes a new file; zip salvage for DOCX/XLSX, rewrite for PDFs |
| 12 | Optimizer | Works | Quality ladder toward a target size; reports the closest result if the target can't be met |
| 13 | Accessibility report | Works | Headings, text, title, language, tagged marker. **No** PDF/UA or WCAG claim |
| 14 | File to audio | Needs tool/model | Piper (local, needs binary + voice) or cloud TTS with consent. Not installed here ⇒ reported unavailable |
| 15 | Smart naming | Works | Suggestions only; nothing is renamed |
| 16 | QR sharing | Works | Private copy, expiring token, optional PBKDF2 password, download cap, no internal paths |
| 17 | Workflows | Works | Sequential allowlisted steps, real progress, cancel between steps |
| 18 | Voice input | Browser-dependent | Web Speech API with a privacy disclosure; typed text alternative always present. Server transcription only via consented cloud |
| 19 | AI dashboard UI | Works | 14 pages, mobile layout verified at 375px |
| 20 | Deployment | Documented | See AI_DEPLOYMENT.md; container files were not built or run here |
