import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { FilePick, OpStatus, PageTitle, useOperation } from "../../components/ai/shared";
import { post, type Check } from "../../lib/aiApi";
import { DOC_EXTS } from "./exts";

interface Quality { score: number | null; score_basis: string; checks: Check[]; issues: { issue: string; severity: string; detail: string }[]; ai_estimates: unknown; suggestions: string[] }

export function AiQuality() {
  const [a, setA] = useState<File | null>(null);
  const [b, setB] = useState<File | null>(null);
  const op = useOperation<Quality>();
  const go = () => { if (!a || !b) return; const f = new FormData(); f.append("original", a, a.name); f.append("converted", b, b.name); return op.run("Comparing…", () => post<Quality>("/api/ai/quality", f, { timeoutMs: 180_000 })); };
  const q = op.state.kind === "done" ? op.state.value : null;
  return (
    <div className="space-y-6">
      <PageTitle title="Quality Report">Compare an original file with its converted version. Every check below is computed from the two files (words, order, numbers, structure). Nothing is a guess and there is no "accuracy percentage".</PageTitle>
      <div className="grid gap-4 md:grid-cols-2"><div><h2 className="mb-2 font-bold">Original</h2><FilePick accept={DOC_EXTS} file={a} onFile={setA} /></div><div><h2 className="mb-2 font-bold">Converted version</h2><FilePick accept={DOC_EXTS} file={b} onFile={setB} /></div></div>
      <Button onClick={go} disabled={!a || !b} loading={op.state.kind === "running"}>Compare</Button>
      <OpStatus state={op.state} />
      {q && <section className="space-y-3 rounded-(--radius-panel) border border-line p-5" aria-label="Quality results">
        {q.score != null && <p className="text-3xl font-extrabold">{q.score}<span className="text-lg font-semibold text-ink-soft"> / 100 checklist score</span></p>}
        <p className="text-sm text-ink-soft">{q.score_basis}</p>
        <ul className="space-y-1.5">{q.checks.map((c) => <li key={c.name}><strong className={c.status === "pass" ? "text-ok" : c.status === "fail" ? "text-danger" : "text-warn"}>{c.status.toUpperCase()}</strong> · <strong>{c.name}</strong> <span className="text-ink-soft">{c.detail}</span></li>)}</ul>
        {q.suggestions.map((s) => <Notice key={s} kind="info">{s}</Notice>)}
      </section>}
    </div>
  );
}
