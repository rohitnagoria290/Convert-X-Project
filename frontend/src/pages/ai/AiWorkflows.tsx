import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, Notice } from "../../components/ui";
import { ConsentPanel, FileOutCard, FilePick, PageTitle, useAi, useWorkflow, WorkflowProgress, type FileOut } from "../../components/ai/shared";
import { fetchActions, formWith, post, type ActionInfo, type WorkflowHandle } from "../../lib/aiApi";
import { ALL_EXTS } from "./exts";

interface Step { action: string; params: Record<string, unknown> }
type Prop = ActionInfo["params"][string] & { items?: { enum?: string[] }; anyOf?: { type?: string }[]; maximum?: number; minimum?: number };

function Param({ name, prop, value, onChange }: { name: string; prop: Prop; value: unknown; onChange: (v: unknown) => void }) {
  const label = name.replace(/_/g, " ");
  if (prop.items?.enum) {
    const cur = new Set((value as string[] | undefined) ?? []);
    return <fieldset className="text-sm"><legend className="font-semibold capitalize">{label}</legend>{prop.items.enum.map((o) => <label key={o} className="mr-3 inline-flex items-center gap-1"><input type="checkbox" checked={cur.has(o)} onChange={() => { const n = new Set(cur); n.has(o) ? n.delete(o) : n.add(o); onChange([...n]); }} />{o}</label>)}</fieldset>;
  }
  if (prop.enum) return <label className="text-sm">{label} <select className="ml-1 h-9 rounded border border-line-strong px-1" value={String(value ?? prop.default ?? prop.enum[0])} onChange={(e) => onChange(e.target.value)}>{prop.enum.map((o) => <option key={o}>{o}</option>)}</select></label>;
  if (prop.type === "boolean") return <label className="text-sm"><input type="checkbox" className="mr-1" checked={Boolean(value ?? prop.default)} onChange={(e) => onChange(e.target.checked)} />{label}</label>;
  if (prop.type === "integer" || prop.type === "number" || prop.anyOf?.some((a) => a.type === "integer")) return <label className="text-sm capitalize">{label} <input type="number" className="ml-1 h-9 w-24 rounded border border-line-strong px-1" value={(value as number | undefined) ?? ""} onChange={(e) => onChange(e.target.value === "" ? undefined : Number(e.target.value))} /></label>;
  return <label className="text-sm capitalize">{label} <input className="ml-1 h-9 rounded border border-line-strong px-1" value={String(value ?? prop.default ?? "")} maxLength={200} onChange={(e) => onChange(e.target.value)} /></label>;
}

export function AiWorkflows() {
  const { options } = useAi();
  const [actions, setActions] = useState<ActionInfo[]>([]);
  const [loadErr, setLoadErr] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [pick, setPick] = useState("");
  const [err, setErr] = useState("");
  const wf = useWorkflow();
  useEffect(() => { const c = new AbortController(); fetchActions(c.signal).then(setActions).catch((e: unknown) => setLoadErr(e instanceof Error ? e.message : "Could not load operations.")); return () => c.abort(); }, []);
  const byName = Object.fromEntries(actions.map((a) => [a.name, a]));
  const usesAi = steps.some((s) => byName[s.action]?.needs_ai);
  const running = wf.view?.status === "running" || wf.view?.status === "queued";
  const ext = file ? "." + (file.name.split(".").pop() ?? "").toLowerCase() : "";
  const choices = actions.filter((a) => a.available && (!file || a.inputs.includes(ext) || steps.length > 0));
  const result = wf.view?.status === "done" && wf.view.result ? ({ ...wf.view.result, stats: {} } as FileOut) : null;

  const run = async () => {
    if (!file) return;
    setErr("");
    try { const h = await post<WorkflowHandle>("/api/ai/workflows", formWith(file, { steps: JSON.stringify(steps) }, options)); await wf.follow(h); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not start the workflow."); }
  };
  return (
    <div className="space-y-6">
      <PageTitle title="Workflows">Chain approved operations. Each step's output feeds the next, the original is never changed, and the server checks every step is allowed before starting. Progress below is reported by the server.</PageTitle>
      {loadErr && <Notice kind="error">{loadErr}</Notice>}
      <FilePick accept={ALL_EXTS} file={file} onFile={(f) => { setFile(f); wf.reset(); }} disabled={running} />
      <ol className="space-y-3">
        {steps.map((s, i) => { const a = byName[s.action]; return (
          <li key={i} className="space-y-2 rounded-(--radius-field) border border-line p-3">
            <div className="flex items-center justify-between"><strong>{i + 1}. {a?.label ?? s.action}</strong><Button variant="ghost" size="sm" onClick={() => setSteps(steps.filter((_, j) => j !== i))} aria-label={`Remove step ${i + 1}`}><Trash2 className="size-4" aria-hidden /></Button></div>
            <p className="text-sm text-ink-soft">{a?.description}</p>
            <div className="flex flex-wrap gap-3">{a && Object.entries(a.params).map(([k, p]) => <Param key={k} name={k} prop={p as Prop} value={s.params[k]} onChange={(v) => setSteps(steps.map((x, j) => j === i ? { ...x, params: { ...x.params, [k]: v } } : x))} />)}</div>
          </li>); })}
      </ol>
      {steps.length < 8 && (<div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="add-step">Add a step</label>
        <select id="add-step" className="h-11 rounded-(--radius-field) border border-line-strong px-2" value={pick} onChange={(e) => setPick(e.target.value)}><option value="">Add a step…</option>{choices.map((a) => <option key={a.name} value={a.name}>{a.label}</option>)}</select>
        <Button variant="secondary" disabled={!pick} onClick={() => { setSteps([...steps, { action: pick, params: {} }]); setPick(""); }}><Plus className="size-4" aria-hidden /> Add</Button>
      </div>)}
      {actions.filter((a) => !a.available).length > 0 && <p className="text-sm text-ink-soft">Unavailable here: {actions.filter((a) => !a.available).map((a) => `${a.label} (${a.reason})`).join("; ")}</p>}
      {usesAi && <ConsentPanel sensitiveHint />}
      {err && <Notice kind="error">{err}</Notice>}
      <Button onClick={run} disabled={!file || !steps.length} loading={running}>Run workflow</Button>
      {wf.error && <Notice kind="error">{wf.error}</Notice>}
      {wf.view && <WorkflowProgress view={wf.view} onCancel={wf.cancel} />}
      {result && <FileOutCard out={result} tool="Workflow" onReset={() => wf.reset()} />}
    </div>
  );
}
