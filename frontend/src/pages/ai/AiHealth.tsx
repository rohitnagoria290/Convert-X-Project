import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { FileOutCard, FilePick, OpStatus, PageTitle, useOperation, type FileOut } from "../../components/ai/shared";
import { formWith, post, type Check } from "../../lib/aiApi";

interface Health { verdict?: string; checks: Check[]; facts?: Record<string, unknown>; suggestions?: string[]; notes?: string[]; limitations?: string[]; repairable?: boolean; [k: string]: unknown }
interface Access { checks: Check[]; suggestions: string[]; summary: string; disclaimer: string }
const COLOR: Record<string, string> = { ok: "text-ok", pass: "text-ok", warn: "text-warn", fail: "text-danger", info: "text-ink-soft" };

function Checks({ checks }: { checks: Check[] }) {
  return <ul className="space-y-1.5">{checks.map((c) => <li key={c.name} className="text-[0.9375rem]"><strong className={COLOR[c.status] ?? ""}>{c.status.toUpperCase()}</strong> · <strong>{c.name}</strong> <span className="text-ink-soft">{c.detail}</span></li>)}</ul>;
}

export function AiHealth() {
  const [file, setFile] = useState<File | null>(null);
  const h = useOperation<Health>();
  const r = useOperation<FileOut>();
  const a = useOperation<Access>();
  const ext = file?.name.split(".").pop()?.toLowerCase() ?? "";
  const reset = () => { h.reset(); r.reset(); a.reset(); };
  return (
    <div className="space-y-6">
      <PageTitle title="File Health">Checks the file's real content type, structure and readability with the same parsers the converters use. This is not a virus scan, and a clean result is not a safety guarantee.</PageTitle>
      <FilePick accept={[".pdf", ".docx", ".xlsx", ".csv", ".txt", ".json", ".md", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"]} file={file} onFile={(f) => { setFile(f); reset(); }} />
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => file && h.run("Checking…", () => post<Health>("/api/ai/health", formWith(file)))} disabled={!file} loading={h.state.kind === "running"}>Check health</Button>
        {["pdf", "docx"].includes(ext) && <Button variant="secondary" onClick={() => file && a.run("Checking accessibility…", () => post<Access>("/api/ai/accessibility", formWith(file)))} loading={a.state.kind === "running"}>Accessibility report</Button>}
        {["pdf", "docx", "xlsx"].includes(ext) && <Button variant="secondary" onClick={() => file && r.run("Trying to repair into a new file…", () => post<FileOut>("/api/ai/repair", formWith(file), { timeoutMs: 300_000 }))} loading={r.state.kind === "running"}>Repair into a new copy</Button>}
      </div>
      <OpStatus state={h.state} /><OpStatus state={a.state} /><OpStatus state={r.state} />
      {h.state.kind === "done" && <section className="space-y-3 rounded-(--radius-panel) border border-line p-5" aria-label="Health report"><h2 className="text-xl font-bold">Health report</h2>{h.state.value.verdict && <p className="font-semibold">{h.state.value.verdict}</p>}<Checks checks={h.state.value.checks} />{(h.state.value.suggestions ?? []).map((s) => <p key={s} className="text-sm text-ink-soft">→ {s}</p>)}{(h.state.value.limitations ?? h.state.value.notes ?? []).map((s) => <p key={s} className="text-sm text-ink-soft">{s}</p>)}</section>}
      {a.state.kind === "done" && <section className="space-y-3 rounded-(--radius-panel) border border-line p-5" aria-label="Accessibility report"><h2 className="text-xl font-bold">Accessibility</h2><p>{a.state.value.summary}</p><Checks checks={a.state.value.checks} />{a.state.value.suggestions.map((s) => <p key={s} className="text-sm">→ {s}</p>)}<Notice kind="info">{a.state.value.disclaimer}</Notice></section>}
      {r.state.kind === "done" && <FileOutCard out={r.state.value} tool="Repair" onReset={() => r.reset()} />}
    </div>
  );
}
