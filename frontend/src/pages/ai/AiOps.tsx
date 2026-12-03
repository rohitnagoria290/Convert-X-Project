import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { ConsentPanel, FileOutCard, FilePick, modelReady, OpStatus, PageTitle, Unavailable, useAi, useOperation, useWorkflow, WorkflowProgress, type FileOut } from "../../components/ai/shared";
import { formWith, post, type WorkflowHandle } from "../../lib/aiApi";

const LANGS = ["english", "hindi", "marathi", "bengali", "tamil", "telugu", "gujarati", "punjabi", "urdu", "spanish", "french", "german", "arabic", "japanese", "chinese"];
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

type Kind = "translate" | "ocr" | "optimize";

export function AiOps({ kind }: { kind: Kind }) {
  const { status, options } = useAi();
  const [file, setFile] = useState<File | null>(null);
  const [lang, setLang] = useState("hindi");
  const [ocrLang, setOcrLang] = useState("eng");
  const [ocrOut, setOcrOut] = useState("searchable_pdf");
  const [target, setTarget] = useState(500);
  const op = useOperation<FileOut>();
  const wf = useWorkflow();
  const busy = op.state.kind === "running" || wf.view?.status === "running" || wf.view?.status === "queued";
  const ocrCaps = status?.capabilities.ocr;
  const reset = () => { setFile(null); op.reset(); wf.reset(); };

  const run = async () => {
    if (!file) return;
    if (kind === "translate") {
      op.reset();
      try { const h = await post<WorkflowHandle>("/api/ai/translate", formWith(file, { target_language: lang }, options)); await wf.follow(h); }
      catch (e) { op.setState({ kind: "error", message: e instanceof Error ? e.message : "Could not start translation." }); }
    } else if (kind === "ocr") {
      await op.run("Running OCR (this can take a while for long scans)…", () => post<FileOut>("/api/ai/ocr", formWith(file, { language: ocrLang, output: ocrOut }), { timeoutMs: 600_000 }));
    } else {
      await op.run("Compressing and measuring…", () => post<FileOut>("/api/ai/optimize", formWith(file, { target_kb: target }), { timeoutMs: 300_000 }));
    }
  };

  const meta = {
    translate: { title: "Convert + Translate", text: "Translate a Word or text file. Numbers, dates, emails, links and codes are protected and checked afterwards; any paragraph that can't be verified stays in its original language and is reported.", accept: [".docx", ".txt", ".md"] },
    ocr: { title: "OCR", text: "Recognise text in scanned PDFs and images using Tesseract. Page-level confidence is reported. Handwriting is not reliably supported.", accept: [".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp"] },
    optimize: { title: "PDF Optimizer", text: "Try to reach a target size using the gentlest compression that fits. If the target can't be reached, you get the closest result and an explanation.", accept: [".pdf"] },
  }[kind];

  const blocked = kind === "ocr" && status && !ocrCaps?.available ? "Tesseract OCR is not installed on this server." : kind === "translate" && status && !modelReady(status) && !status.cloud_configured ? "No AI model is available. Start Ollama (see Provider Settings) or configure a cloud provider." : "";
  const result = wf.view?.status === "done" && wf.view.result ? { ...wf.view.result, stats: {} } as FileOut : op.state.kind === "done" ? op.state.value : null;

  return (
    <div className="space-y-6">
      <PageTitle title={meta.title}>{meta.text}</PageTitle>
      {blocked && <Unavailable reason={blocked} />}
      {kind === "translate" && <ConsentPanel sensitiveHint />}
      <FilePick accept={meta.accept} file={file} onFile={(f) => { setFile(f); op.reset(); wf.reset(); }} disabled={busy} />
      {kind === "translate" && (<label className="block">Translate into<select className="ml-2 h-10 rounded-(--radius-field) border border-line-strong px-2" value={lang} onChange={(e) => setLang(e.target.value)}>{LANGS.map((l) => <option key={l} value={l}>{cap(l)}</option>)}</select></label>)}
      {kind === "ocr" && (
        <div className="flex flex-wrap gap-4">
          <label>Language<select className="ml-2 h-10 rounded-(--radius-field) border border-line-strong px-2" value={ocrLang} onChange={(e) => setOcrLang(e.target.value)}>{(ocrCaps?.languages?.length ? ocrCaps.languages : ["eng"]).map((l) => <option key={l}>{l}</option>)}</select></label>
          <label>Output<select className="ml-2 h-10 rounded-(--radius-field) border border-line-strong px-2" value={ocrOut} onChange={(e) => setOcrOut(e.target.value)}><option value="searchable_pdf">Searchable PDF</option><option value="text">Plain text</option><option value="json">JSON with word positions</option></select></label>
        </div>
      )}
      {kind === "optimize" && (<label className="block">Target size (KB)<input type="number" min={10} max={500000} className="ml-2 h-10 w-32 rounded-(--radius-field) border border-line-strong px-2" value={target} onChange={(e) => setTarget(Number(e.target.value))} /></label>)}
      <Button onClick={run} disabled={!file || !!blocked} loading={busy}>{kind === "translate" ? "Translate" : kind === "ocr" ? "Run OCR" : "Optimize"}</Button>
      <OpStatus state={op.state} />
      {wf.error && <Notice kind="error">{wf.error}</Notice>}
      {wf.view && <WorkflowProgress view={wf.view} onCancel={wf.cancel} />}
      {result && <FileOutCard out={result} tool={meta.title} onReset={reset} />}
    </div>
  );
}
