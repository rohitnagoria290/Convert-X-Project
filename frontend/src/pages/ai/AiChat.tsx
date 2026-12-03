import { Send, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button, Notice } from "../../components/ui";
import { ConsentPanel, FilePick, modelReady, PageTitle, useAi } from "../../components/ai/shared";
import { authed, formWith, post, postJson } from "../../lib/aiApi";
import { getJson } from "../../lib/api";

interface Source { label: string; snippet: string }
interface Turn { role: "user" | "assistant"; content: string; sources?: Source[]; mode?: string; route?: { kind: string; model: string; reasons: string[] } | null }
interface Doc { name: string; pages: number | null; chunks: number; sensitive: boolean; warnings: string[]; retrieval: string }
const ACCEPT = [".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".json"];

export function AiChat() {
  const { status, options } = useAi();
  const [session, setSession] = useState<{ id: string; token: string } | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [turns]);

  const ensure = async () => {
    if (session) return session;
    const r = await postJson<{ session_id: string; token: string }>("/api/ai/chat/sessions", {});
    const s = { id: r.session_id, token: r.token };
    setSession(s);
    return s;
  };

  const addFile = async () => {
    if (!file) return;
    setBusy("Reading and indexing the document…"); setError("");
    try {
      const s = await ensure();
      const doc = await post<Doc>(`/api/ai/chat/${s.id}/files`, formWith(file, {}, options), { headers: authed(s.token), timeoutMs: 120_000 });
      setDocs((d) => [...d, doc]); setFile(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not add the file."); } finally { setBusy(""); }
  };

  const ask = async () => {
    const q = question.trim();
    if (!q || !session) return;
    setTurns((t) => [...t, { role: "user", content: q }]); setQuestion(""); setBusy("Searching the document…"); setError("");
    try {
      const a = await postJson<Turn>(`/api/ai/chat/${session.id}/ask`, { question: q, ...options }, authed(session.token));
      setTurns((t) => [...t, a]);
    } catch (e) { setError(e instanceof Error ? e.message : "Could not get an answer."); } finally { setBusy(""); }
  };

  const end_ = async () => {
    if (session) { try { await getJson(`/api/ai/chat/${session.id}`, undefined, { method: "DELETE", headers: authed(session.token) }); } catch { /* it expires anyway */ } }
    setSession(null); setDocs([]); setTurns([]);
  };

  return (
    <div className="space-y-6">
      <PageTitle title="Chat with Files">Ask questions about up to a few documents. Answers are built only from passages found in your files, with page references. If the answer isn't there, it says so.</PageTitle>
      {!modelReady(status) && <Notice kind="warn" title="No AI model is ready">You can still add files and search them: you'll see the most relevant passages instead of a written answer. Start Ollama or configure a cloud provider for full answers (see Provider Settings).</Notice>}
      <ConsentPanel sensitiveHint />
      <FilePick accept={ACCEPT} file={file} onFile={setFile} disabled={!!busy} title="Add a document to this chat" />
      {file && <Button onClick={addFile} loading={!!busy && !turns.length}>Add to chat</Button>}
      {docs.length > 0 && (
        <ul className="space-y-1 text-[0.9375rem]">{docs.map((d) => (<li key={d.name} className="rounded-(--radius-field) bg-wash px-3 py-2"><strong>{d.name}</strong> · {d.pages ?? "?"} pages · {d.chunks} passages{d.sensitive && <span className="ml-2 rounded-full bg-warn-bg px-2 py-0.5 text-xs font-semibold text-warn">contains personal data</span>}<br /><span className="text-ink-soft">{d.retrieval}</span>{d.warnings.map((w) => <span key={w} className="block text-warn">{w}</span>)}</li>))}</ul>
      )}
      {error && <Notice kind="error">{error}</Notice>}
      <div className="space-y-3" aria-live="polite">
        {turns.map((t, i) => (
          <div key={i} className={`rounded-(--radius-panel) p-4 ${t.role === "user" ? "ml-8 bg-accent-50" : "mr-8 border border-line bg-paper"}`}>
            <p className="whitespace-pre-wrap">{t.content}</p>
            {t.role === "assistant" && t.mode && <p className="mt-2 text-xs text-ink-soft">{t.mode === "ai" ? `Answered by ${t.route?.model} (${t.route?.kind})` : t.mode === "extractive" ? "No model: showing matching passages" : "No match in your documents"}</p>}
            {t.sources && t.sources.length > 0 && (<details className="mt-2 text-sm"><summary className="cursor-pointer font-semibold">Sources ({t.sources.length})</summary><ul className="mt-1 space-y-1">{t.sources.map((s, j) => <li key={j}><strong>{s.label}</strong>: <span className="text-ink-soft">{s.snippet}</span></li>)}</ul></details>)}
          </div>
        ))}
        <div ref={end} />
      </div>
      {busy && turns.length > 0 && <p role="status" className="text-ink-soft">{busy}</p>}
      <form onSubmit={(e) => { e.preventDefault(); void ask(); }} className="flex gap-2">
        <label className="sr-only" htmlFor="q">Your question</label>
        <input id="q" className="h-11 min-w-0 flex-1 rounded-(--radius-field) border border-line-strong px-3" placeholder={docs.length ? "Ask about your documents…" : "Add a document first"} value={question} disabled={!docs.length || !!busy} maxLength={2000} onChange={(e) => setQuestion(e.target.value)} />
        <Button type="submit" disabled={!docs.length || !question.trim() || !!busy}><Send className="size-4" aria-hidden /> Ask</Button>
      </form>
      {session && <Button variant="ghost" size="sm" onClick={end_}><Trash2 className="size-4" aria-hidden /> End chat and delete it from the server</Button>}
    </div>
  );
}
