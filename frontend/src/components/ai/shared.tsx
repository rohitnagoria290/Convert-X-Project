import { CheckCircle2, Download, QrCode, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { DropZone } from "../DropZone";
import { Button, Notice, Spinner } from "../ui";
import { ApiError } from "../../lib/api";
import {
  DEFAULT_AI_OPTIONS, fetchAiStatus, postJson, saveResult, pollWorkflow, cancelWorkflow,
  type AiOptions, type AiStatus, type WorkflowHandle, type WorkflowView,
} from "../../lib/aiApi";
import { addHistory } from "../../lib/aiHistory";
import { formatBytes } from "../../lib/format";

/* ---------- AI status + per-request options (consent is never remembered) ---------- */

interface Ctx { status: AiStatus | null; error: string; reload: () => void; options: AiOptions; setOptions: (o: AiOptions) => void; maxBytes: number }
const AiContext = createContext<Ctx | null>(null);

export function AiProvider({ children, maxBytes }: { children: ReactNode; maxBytes: number }) {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [error, setError] = useState("");
  const [options, setOptions] = useState<AiOptions>(DEFAULT_AI_OPTIONS);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    setError("");
    fetchAiStatus(c.signal).then(setStatus).catch((e: unknown) => { if (!c.signal.aborted) setError(e instanceof Error ? e.message : "Could not load AI status."); });
    return () => c.abort();
  }, [attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  const value = useMemo(() => ({ status, error, reload, options, setOptions, maxBytes }), [status, error, reload, options, maxBytes]);
  return <AiContext.Provider value={value}>{children}</AiContext.Provider>;
}

export function useAi(): Ctx {
  const ctx = useContext(AiContext);
  if (!ctx) throw new Error("useAi must be used inside AiProvider");
  return ctx;
}

/** Whether any language model is ready right now (needed by chat answers, planning with AI, translation). */
export function modelReady(status: AiStatus | null): boolean {
  return !!status?.enabled && status.providers.some((p) => p.reachable && p.chat_model_available);
}

export function ConsentPanel({ sensitiveHint = false }: { sensitiveHint?: boolean }) {
  const { status, options, setOptions } = useAi();
  const cloud = !!status?.cloud_configured;
  const set = (patch: Partial<AiOptions>) => setOptions({ ...options, ...patch });
  return (
    <fieldset className="rounded-(--radius-field) border border-line bg-wash p-4 text-[0.9375rem]">
      <legend className="px-1 font-semibold">Where may AI run?</legend>
      <label className="flex flex-wrap items-center gap-2">
        <span>Provider</span>
        <select
          className="h-10 rounded-(--radius-field) border border-line-strong bg-paper px-2"
          value={options.provider}
          onChange={(e) => set({ provider: e.target.value as AiOptions["provider"], cloud_consent: e.target.value === "local" ? false : options.cloud_consent })}
        >
          <option value="auto">Automatic (local first)</option>
          <option value="local">Local only (stays on this machine)</option>
          <option value="cloud" disabled={!cloud}>Cloud{cloud ? "" : " (not configured)"}</option>
        </select>
      </label>
      <label className={`mt-3 flex items-start gap-2 ${!cloud || options.provider === "local" ? "opacity-50" : ""}`}>
        <input type="checkbox" className="mt-1 size-4" disabled={!cloud || options.provider === "local"} checked={options.cloud_consent} onChange={(e) => set({ cloud_consent: e.target.checked, sensitive_cloud_consent: e.target.checked ? options.sensitive_cloud_consent : false })} />
        <span>I allow <strong>this request</strong> to send document text to the cloud AI provider. {cloud ? "Otherwise nothing leaves this server." : "No cloud provider is configured on this server."}</span>
      </label>
      {options.cloud_consent && (
        <label className="mt-2 flex items-start gap-2">
          <input type="checkbox" className="mt-1 size-4" checked={options.sensitive_cloud_consent} onChange={(e) => set({ sensitive_cloud_consent: e.target.checked })} />
          <span>If the document contains personal data (emails, phone numbers, ID numbers), I <strong>separately</strong> confirm sending it.{sensitiveHint ? " Consider redacting it first in the Privacy Shield." : ""}</span>
        </label>
      )}
      <p className="mt-3 text-sm text-ink-soft">Consent applies to the next request only and resets when you leave this page.</p>
    </fieldset>
  );
}

/* ---------- Simple file picker ---------- */

export function FilePick({ accept, file, onFile, disabled, title }: { accept: string[]; file: File | null; onFile: (f: File | null) => void; disabled?: boolean; title?: string }) {
  const { maxBytes } = useAi();
  const [problem, setProblem] = useState("");
  const pick = (files: File[]) => {
    const f = files[0];
    const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
    if (!accept.includes(ext)) return setProblem(`${f.name}: this feature accepts ${accept.join(", ")}.`);
    if (f.size > maxBytes) return setProblem(`${f.name} is larger than the ${formatBytes(maxBytes)} limit.`);
    if (f.size === 0) return setProblem(`${f.name} is empty.`);
    setProblem("");
    onFile(f);
  };
  return (
    <div className="space-y-3">
      {file ? (
        <div className="flex items-center justify-between gap-3 rounded-(--radius-field) border border-line bg-paper px-4 py-3">
          <span className="min-w-0"><span className="block truncate font-semibold" title={file.name}>{file.name}</span><span className="text-sm text-ink-soft">{formatBytes(file.size)}</span></span>
          <Button variant="ghost" size="sm" onClick={() => onFile(null)} disabled={disabled} aria-label={`Remove ${file.name}`}><X className="size-4" aria-hidden /> Remove</Button>
        </div>
      ) : (
        <DropZone accept={accept} compact maxBytes={maxBytes} disabled={disabled} title={title} onFiles={pick} />
      )}
      {problem && <Notice kind="error">{problem}</Notice>}
    </div>
  );
}

/* ---------- Running an operation ---------- */

export type OpState<T> = { kind: "idle" } | { kind: "running"; label: string } | { kind: "done"; value: T } | { kind: "error"; message: string; code?: string };

export function useOperation<T>() {
  const [state, setState] = useState<OpState<T>>({ kind: "idle" });
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);
  const run = useCallback(async (label: string, fn: (signal: AbortSignal) => Promise<T>) => {
    abort.current?.abort();
    const c = new AbortController();
    abort.current = c;
    setState({ kind: "running", label });
    try {
      const value = await fn(c.signal);
      if (!c.signal.aborted) setState({ kind: "done", value });
    } catch (e) {
      if (c.signal.aborted) return;
      setState({ kind: "error", message: e instanceof Error ? e.message : "Something went wrong.", code: e instanceof ApiError ? e.code : undefined });
    }
  }, []);
  const reset = useCallback(() => { abort.current?.abort(); setState({ kind: "idle" }); }, []);
  return { state, run, reset, setState };
}

export function OpStatus<T>({ state }: { state: OpState<T> }) {
  if (state.kind === "running") return <div role="status" aria-live="polite"><Spinner label={state.label} /></div>;
  if (state.kind === "error") return <Notice kind="error" title="That didn't work">{state.message}</Notice>;
  return null;
}

/* ---------- Result of a file-producing operation ---------- */

export interface FileOut { download_url: string; filename: string; size_bytes: number; notes: string[]; stats?: Record<string, unknown>; conversion_id?: string }

export function recordHistory(tool: string, out: FileOut) { addHistory({ tool, filename: out.filename }); }

export function FileOutCard({ out, tool, onReset, canShare = true }: { out: FileOut; tool: string; onReset?: () => void; canShare?: boolean }) {
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [share, setShare] = useState<null | { qr: string; url: string; warnings: string[]; password_protected: boolean }>(null);
  const [pw, setPw] = useState("");
  const [minutes, setMinutes] = useState(15);
  const recorded = useRef(false);
  useEffect(() => { if (!recorded.current) { recorded.current = true; recordHistory(tool, out); } }, [out, tool]);

  const download = async () => {
    setSaving(true); setErr("");
    try { await saveResult(out.download_url, out.filename); } catch (e) { setErr(e instanceof Error ? e.message : "Download failed."); } finally { setSaving(false); }
  };
  const makeShare = async () => {
    setErr("");
    try { setShare(await postJson("/api/ai/share", { conversion_id: out.conversion_id ?? out.download_url.split("/").pop(), minutes, password: pw || null })); }
    catch (e) { setErr(e instanceof Error ? e.message : "Could not create the link."); }
  };
  return (
    <section aria-label="Result" className="space-y-4 rounded-(--radius-panel) border border-line bg-paper p-5 shadow-(--shadow-lift) sm:p-6">
      <div className="flex items-start gap-3"><CheckCircle2 className="mt-1 size-6 shrink-0 text-ok" aria-hidden />
        <div className="min-w-0"><h2 className="text-2xl font-bold">Done</h2><p className="truncate text-ink-soft" title={out.filename}>{out.filename} · {formatBytes(out.size_bytes)}</p></div></div>
      {out.stats && Object.keys(out.stats).length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-[0.9375rem]">
          {Object.entries(out.stats).map(([k, v]) => (<div key={k} className="contents"><dt className="text-ink-soft">{k.replace(/_/g, " ")}</dt><dd className="min-w-0 break-words font-medium">{typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)}</dd></div>))}
        </dl>
      )}
      {out.notes.length > 0 && <Notice kind="info" title="Things to know"><ul className="list-disc space-y-1 pl-5">{out.notes.map((n) => <li key={n}>{n}</li>)}</ul></Notice>}
      {err && <Notice kind="error">{err}</Notice>}
      <div className="flex flex-wrap gap-3">
        <Button onClick={download} loading={saving}><Download className="size-5" aria-hidden /> Download</Button>
        {onReset && <Button variant="secondary" onClick={onReset}>Start over</Button>}
      </div>
      {canShare && (
        <details className="rounded-(--radius-field) border border-line p-3">
          <summary className="cursor-pointer font-semibold"><QrCode className="mr-1 inline size-4" aria-hidden /> Share with a QR code (temporary link)</summary>
          <div className="mt-3 space-y-3 text-[0.9375rem]">
            <p className="text-ink-soft">Anyone who has the link can download this file until it expires. The link is private to this server.</p>
            <div className="flex flex-wrap items-end gap-3">
              <label className="block">Expires in<select className="mt-1 block h-10 rounded-(--radius-field) border border-line-strong px-2" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>{[5, 15, 30, 60].map((m) => <option key={m} value={m}>{m} minutes</option>)}</select></label>
              <label className="block">Password (optional)<input type="password" autoComplete="off" className="mt-1 block h-10 rounded-(--radius-field) border border-line-strong px-2" value={pw} onChange={(e) => setPw(e.target.value)} minLength={4} /></label>
              <Button variant="secondary" onClick={makeShare}>Create link</Button>
            </div>
            {share && (<div className="flex flex-wrap items-start gap-4"><img src={share.qr} alt="QR code for the share link" className="size-40 rounded border border-line" /><div className="min-w-0 space-y-2"><p className="break-all font-mono text-sm">{share.url}</p>{share.warnings.map((w) => <Notice key={w} kind="warn">{w}</Notice>)}</div></div>)}
          </div>
        </details>
      )}
    </section>
  );
}

/* ---------- Running a workflow job ---------- */

export function WorkflowProgress({ view, onCancel }: { view: WorkflowView; onCancel?: () => void }) {
  return (
    <div className="space-y-3" aria-live="polite">
      <ol className="space-y-2">
        {view.steps.map((s, i) => (
          <li key={i} className="flex items-center justify-between gap-3 rounded-(--radius-field) border border-line px-3 py-2">
            <span className="font-medium">{i + 1}. {s.label}</span>
            <span className={`text-sm font-semibold ${s.status === "done" ? "text-ok" : s.status === "failed" ? "text-danger" : "text-ink-soft"}`}>{s.status}{s.seconds != null ? ` · ${s.seconds}s` : ""}</span>
          </li>
        ))}
      </ol>
      {view.status === "running" && onCancel && <Button variant="secondary" size="sm" onClick={onCancel}>Cancel</Button>}
      {view.error && <Notice kind="error" title="A step failed">{view.error}</Notice>}
    </div>
  );
}

export function useWorkflow() {
  const [handle, setHandle] = useState<WorkflowHandle | null>(null);
  const [view, setView] = useState<WorkflowView | null>(null);
  const [error, setError] = useState("");
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);
  const follow = useCallback(async (h: WorkflowHandle) => {
    abort.current?.abort();
    const c = new AbortController(); abort.current = c;
    setHandle(h); setError(""); setView(null);
    try { await pollWorkflow(h, setView, c.signal); } catch (e) { if (!c.signal.aborted) setError(e instanceof Error ? e.message : "Lost contact with the server."); }
  }, []);
  const cancel = useCallback(async () => { if (handle) { try { setView(await cancelWorkflow(handle)); } catch { /* keep polling */ } } }, [handle]);
  const reset = useCallback(() => { abort.current?.abort(); setHandle(null); setView(null); setError(""); }, []);
  return { handle, view, error, follow, cancel, reset };
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (<header className="mb-6 max-w-2xl"><h1 className="text-3xl font-extrabold sm:text-4xl">{title}</h1>{children && <p className="mt-2 text-ink-soft">{children}</p>}</header>);
}

export function Unavailable({ reason }: { reason: string }) {
  return <Notice kind="warn" title="Not available on this server">{reason}</Notice>;
}
