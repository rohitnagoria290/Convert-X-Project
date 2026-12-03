import { Link } from "react-router-dom";
import { Badge, Notice, Spinner } from "../../components/ui";
import { modelReady, PageTitle, useAi } from "../../components/ai/shared";
import { AI_NAV } from "./AiRoutes";

const BLURB: Record<string, string> = {
  "/ai/chat": "Ask questions about your documents. Answers cite the pages they came from.",
  "/ai/analyze": "Document type, language, headings, key dates and amounts, and a privacy summary.",
  "/ai/prompt": "Describe what you want in plain words. You review and confirm the plan before anything runs.",
  "/ai/translate": "Translate Word or text files while protecting numbers, dates, emails and links.",
  "/ai/ocr": "Make scans searchable or extract text. Reports confidence per page.",
  "/ai/privacy": "Find personal data and permanently remove it, then verify it is gone.",
  "/ai/health": "Checks structure, signature and readability. Repair damaged files into a new copy.",
  "/ai/quality": "Compare an original and its conversion with checks you can verify.",
  "/ai/optimize": "Shrink a PDF toward a target size and see the closest result.",
  "/ai/audio": "Listen to a document, or dictate a request. Speech needs a local or consented cloud engine.",
  "/ai/workflows": "Chain approved steps (OCR, compress, redact...) and watch real progress.",
};
const NEEDS_MODEL = new Set(["/ai/chat", "/ai/translate"]);

export function AiHome() {
  const { status, error, reload } = useAi();
  if (error) return <Notice kind="error" title="Can't load AI status">{error} <button className="font-semibold underline" onClick={reload}>Try again</button></Notice>;
  if (!status) return <Spinner label="Checking AI infrastructure…" />;
  const ready = modelReady(status);
  const ocr = status.capabilities.ocr?.available;
  return (
    <div className="space-y-8">
      <PageTitle title="ConvertX AI">Convert anything. Understand everything. Automate anything. Everything here either works on this server or tells you plainly why it can't.</PageTitle>
      {!status.enabled && <Notice kind="warn" title="AI is turned off on this server">{status.message} The classic converters still work.</Notice>}
      {status.enabled && (
        <section aria-label="AI status" className="grid gap-3 sm:grid-cols-3">
          <StatusTile ok={ready} title="Language model" text={ready ? status.recommendation?.reason ?? "Ready" : status.recommendation?.reason ?? "No model is ready. Chat answers and translation are unavailable; everything else works."} />
          <StatusTile ok={!!ocr} title="OCR (Tesseract)" text={ocr ? `Ready · ${status.capabilities.ocr?.languages.length} languages` : "Tesseract is not installed on this server."} />
          <StatusTile ok={!!status.audio?.available} title="Text to speech" text={status.audio?.available ? "Ready" : status.audio?.reason ?? "Not set up."} />
        </section>
      )}
      <Notice kind="info" title="Your files stay private">{status.privacy ?? "Files are processed temporarily and deleted. Cloud AI is only used when you tick the consent box for a request."}</Notice>
      <section aria-label="Features" className="grid gap-4 sm:grid-cols-2">
        {AI_NAV.filter((n) => BLURB[n.to]).map(({ to, label, icon: Icon }) => (
          <Link key={to} to={to} className="group rounded-(--radius-panel) border border-line bg-paper p-5 transition hover:border-accent-500 hover:shadow-(--shadow-lift)">
            <div className="flex items-center justify-between gap-2"><span className="flex items-center gap-2 font-display text-lg font-bold"><Icon className="size-5 text-accent-600" aria-hidden />{label}</span>
              {NEEDS_MODEL.has(to) && !ready && <Badge kind="unavailable">Needs AI model</Badge>}
              {to === "/ai/ocr" && !ocr && <Badge kind="unavailable">Needs Tesseract</Badge>}</div>
            <p className="mt-2 text-[0.9375rem] text-ink-soft">{BLURB[to]}</p>
          </Link>
        ))}
      </section>
      <p className="text-sm text-ink-soft">Looking for the classic converters? <Link to="/tools" className="font-semibold text-accent-700 underline">See all 19 tools</Link>.</p>
    </div>
  );
}

function StatusTile({ ok, title, text }: { ok: boolean; title: string; text: string }) {
  return (<div className={`rounded-(--radius-field) border p-4 ${ok ? "border-[#bfe3cf] bg-ok-bg" : "border-line bg-wash"}`}><p className="font-semibold">{ok ? "● " : "○ "}{title}</p><p className="mt-1 text-sm text-ink-soft">{text}</p></div>);
}
