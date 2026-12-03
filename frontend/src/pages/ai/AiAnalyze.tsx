import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { ConsentPanel, FilePick, OpStatus, PageTitle, useAi, useOperation } from "../../components/ai/shared";
import { formWith, post } from "../../lib/aiApi";

interface Analysis {
  file_name: string; file_type: string; document_kind: string; document_kind_basis: string; language: string; pages: number | null; words: number;
  reading_minutes: number; headings: { level: number; text: string }[]; tables: number; images: number; scanned_pages: number[]; top_terms: string[];
  entities: Record<string, string[]>; sensitive_findings: Record<string, number>; insights: string[]; warnings: string[]; ai_summary: string | null; notes: string;
}
interface Out { analysis: Analysis; naming: { names: string[]; tags: string[]; note?: string }; sensitive: boolean }

export function AiAnalyze() {
  const { options } = useAi();
  const [file, setFile] = useState<File | null>(null);
  const [summarize, setSummarize] = useState(false);
  const op = useOperation<Out>();
  const go = () => file && op.run("Analysing…", () => post<Out>("/api/ai/analyze", formWith(file, { summarize }, options), { timeoutMs: 180_000 }));
  const a = op.state.kind === "done" ? op.state.value.analysis : null;
  return (
    <div className="space-y-6">
      <PageTitle title="File Analyzer">Facts are computed by rules and can be verified in the file. Document type and names are heuristics. An AI summary is optional and labelled.</PageTitle>
      <FilePick accept={[".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".json"]} file={file} onFile={(f) => { setFile(f); op.reset(); }} disabled={op.state.kind === "running"} />
      <label className="flex items-center gap-2"><input type="checkbox" className="size-4" checked={summarize} onChange={(e) => setSummarize(e.target.checked)} /> Also write an AI summary (uses a language model)</label>
      {summarize && <ConsentPanel sensitiveHint />}
      <Button onClick={go} disabled={!file} loading={op.state.kind === "running"}>Analyse</Button>
      <OpStatus state={op.state} />
      {a && op.state.kind === "done" && (
        <section aria-label="Analysis" className="space-y-4 rounded-(--radius-panel) border border-line bg-paper p-5">
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1">
            {([["Type", `${a.document_kind} (guess: ${a.document_kind_basis})`], ["Language", a.language], ["Pages", a.pages ?? "n/a"], ["Words", a.words], ["Reading time", `${a.reading_minutes} min`], ["Tables / images", `${a.tables} / ${a.images}`], ["Scanned pages", a.scanned_pages.length || "none"]] as [string, string | number][]).map(([k, v]) => (<div key={k} className="contents"><dt className="text-ink-soft">{k}</dt><dd className="font-medium">{v}</dd></div>))}
          </dl>
          {a.ai_summary && <Notice kind="info" title="AI summary (check against the file)"><span className="whitespace-pre-wrap">{a.ai_summary}</span></Notice>}
          {a.insights.length > 0 && <ul className="list-disc space-y-1 pl-5">{a.insights.map((i) => <li key={i}>{i}</li>)}</ul>}
          {Object.entries(a.entities).filter(([, v]) => v.length).map(([k, v]) => <p key={k}><strong className="capitalize">{k.replace(/_/g, " ")}:</strong> {v.slice(0, 8).join(", ")}</p>)}
          {Object.keys(a.sensitive_findings).length > 0 && <Notice kind="warn" title="Possible personal data">{Object.entries(a.sensitive_findings).map(([k, v]) => `${v} ${k}`).join(", ")}. Use the Privacy Shield before sharing.</Notice>}
          {a.warnings.map((w) => <Notice key={w} kind="warn">{w}</Notice>)}
          <div><h3 className="font-bold">Suggested file names</h3><p className="text-sm text-ink-soft">Suggestions only: nothing has been renamed.</p><ul className="mt-1 list-disc pl-5">{op.state.value.naming.names.map((n) => <li key={n} className="font-mono text-sm">{n}</li>)}</ul></div>
          <p className="text-sm text-ink-soft">{a.notes}</p>
        </section>
      )}
    </div>
  );
}
