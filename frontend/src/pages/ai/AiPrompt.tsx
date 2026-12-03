import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { ConsentPanel, FileOutCard, FilePick, OpStatus, PageTitle, useAi, useOperation, useWorkflow, WorkflowProgress, type FileOut } from "../../components/ai/shared";
import { formWith, post, type Plan, type WorkflowHandle } from "../../lib/aiApi";
import { ALL_EXTS } from "./exts";

interface PlanOut { plan: Plan; file: { pages: number | null }; examples: string[] }

export function AiPrompt() {
  const { options } = useAi();
  const [file, setFile] = useState<File | null>(null);
  const [prompt, setPrompt] = useState("");
  const [useAiPlan, setUseAiPlan] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const planOp = useOperation<PlanOut>();
  const wf = useWorkflow();
  const [startError, setStartError] = useState("");
  const out = planOp.state.kind === "done" ? planOp.state.value : null;

  const makePlan = () => file && (setConfirmed(false), wf.reset(), planOp.run("Planning…", () => post<PlanOut>("/api/ai/commands/plan", formWith(file, { prompt, use_ai: useAiPlan }, options), { timeoutMs: 120_000 })));
  const start = async () => {
    if (!file || !out) return;
    setStartError("");
    try {
      const steps = JSON.stringify(out.plan.steps.map((s) => ({ action: s.action, params: s.params })));
      const h = await post<WorkflowHandle>("/api/ai/workflows", formWith(file, { steps }, options));
      await wf.follow(h);
    } catch (e) { setStartError(e instanceof Error ? e.message : "Could not start."); }
  };
  const running = wf.view?.status === "running" || wf.view?.status === "queued";
  const result = wf.view?.status === "done" && wf.view.result ? ({ ...wf.view.result, stats: {} } as FileOut) : null;

  return (
    <div className="space-y-6">
      <PageTitle title="Prompt Conversion">Describe what you want. ConvertX turns it into a short plan made only of approved operations, shows it to you, and runs it after you confirm. It never runs commands or code from a prompt.</PageTitle>
      <FilePick accept={ALL_EXTS} file={file} onFile={(f) => { setFile(f); planOp.reset(); wf.reset(); }} disabled={running} />
      <label className="block"><span className="font-semibold">What should happen?</span>
        <textarea className="mt-1 block min-h-24 w-full rounded-(--radius-field) border border-line-strong p-3" maxLength={600} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="e.g. Compress this PDF to about 500 KB, or: Convert to Word and translate to Hindi" />
      </label>
      {out?.examples && !prompt && <ul className="flex flex-wrap gap-2">{out.examples.map((x) => <li key={x}><button className="rounded-full border border-line px-3 py-1 text-sm hover:border-accent-500" onClick={() => setPrompt(x)}>{x}</button></li>)}</ul>}
      <label className="flex items-center gap-2 text-[0.9375rem]"><input type="checkbox" className="size-4" checked={useAiPlan} onChange={(e) => setUseAiPlan(e.target.checked)} /> Let an AI model help understand unusual wording (the file's content is never sent, only its name and type)</label>
      {useAiPlan && <ConsentPanel />}
      <Button onClick={makePlan} disabled={!file || !prompt.trim()} loading={planOp.state.kind === "running"}>Make a plan</Button>
      <OpStatus state={planOp.state} />
      {out && (
        <section aria-label="Plan" className="space-y-3 rounded-(--radius-panel) border border-line bg-paper p-5">
          <h2 className="text-xl font-bold">Plan {out.plan.source === "ai" && <span className="ml-2 rounded-full bg-accent-50 px-2 py-0.5 text-xs text-accent-700">suggested by AI, validated</span>}</h2>
          {out.plan.steps.length === 0 ? <Notice kind="warn" title="I couldn't make a plan">{out.plan.issues.join(" ")}{out.plan.alternatives.length > 0 && ` Try: ${out.plan.alternatives.join("; ")}`}</Notice> : (
            <ol className="space-y-2">{out.plan.steps.map((s, i) => (
              <li key={i} className="rounded-(--radius-field) border border-line px-3 py-2"><strong>{i + 1}. {s.label}</strong>{s.auto_added && <span className="ml-2 text-xs font-semibold text-accent-700">added automatically</span>}{!s.available && <span className="ml-2 text-xs font-semibold text-danger">unavailable</span>}
                <p className="text-sm text-ink-soft">{s.why || s.description}</p>{Object.keys(s.params).length > 0 && <p className="font-mono text-xs text-ink-soft">{JSON.stringify(s.params)}</p>}</li>))}</ol>)}
          {out.plan.issues.length > 0 && out.plan.steps.length > 0 && <Notice kind="error" title="Can't run this plan yet"><ul className="list-disc pl-5">{out.plan.issues.map((x) => <li key={x}>{x}</li>)}</ul></Notice>}
          {out.plan.warnings.map((w) => <Notice key={w} kind="warn">{w}</Notice>)}
          {out.plan.estimate && <p className="text-sm text-ink-soft">{out.plan.estimate}</p>}
          {out.plan.valid && (<>
            <label className="flex items-start gap-2"><input type="checkbox" className="mt-1 size-4" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} /> I reviewed this plan and want to run it on my file{out.plan.requires_ai ? " (it uses an AI model)" : ""}.</label>
            <Button onClick={start} disabled={!confirmed || running}>Run plan</Button>
          </>)}
        </section>
      )}
      {startError && <Notice kind="error">{startError}</Notice>}
      {wf.error && <Notice kind="error">{wf.error}</Notice>}
      {wf.view && <WorkflowProgress view={wf.view} onCancel={wf.cancel} />}
      {result && <FileOutCard out={result} tool="Prompt conversion" onReset={() => { wf.reset(); setConfirmed(false); }} />}
    </div>
  );
}
