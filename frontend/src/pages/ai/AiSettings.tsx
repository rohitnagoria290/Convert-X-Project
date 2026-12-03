import { Button, Notice, Spinner } from "../../components/ui";
import { PageTitle, useAi } from "../../components/ai/shared";

export function AiSettings() {
  const { status, error, reload } = useAi();
  if (error) return <Notice kind="error" title="Can't load AI status">{error}</Notice>;
  if (!status) return <Spinner label="Checking providers…" />;
  return (
    <div className="space-y-6">
      <PageTitle title="Provider Settings">Providers are configured by whoever runs this server, using environment variables. API keys never reach the browser, so they can't be entered or shown here. This page shows what is actually reachable right now.</PageTitle>
      <Button variant="secondary" size="sm" onClick={reload}>Re-check</Button>
      {!status.enabled && <Notice kind="warn">AI features are disabled (CONVERTX_AI_ENABLED=false).</Notice>}
      {status.providers.map((p) => (
        <section key={p.name} className="space-y-1 rounded-(--radius-panel) border border-line p-4" aria-label={`${p.name} status`}>
          <h2 className="text-lg font-bold capitalize">{p.name} <span className="text-sm font-normal text-ink-soft">({p.kind === "local" ? "runs on this machine" : "sends text to a third party, only with your consent"})</span></h2>
          <p><strong className={p.reachable ? "text-ok" : "text-danger"}>{p.reachable ? "Reachable" : "Not reachable"}</strong> · chat model <code>{p.chat_model || "none"}</code> {p.chat_model_available ? "✓" : "✗"} · embeddings <code>{p.embed_model || "none"}</code> {p.embed_model_available ? "✓" : "✗"}</p>
          <p className="text-sm text-ink-soft">{p.detail}</p>
        </section>
      ))}
      {status.providers.length === 0 && <Notice kind="info">No provider configured.</Notice>}
      <section className="space-y-2 rounded-(--radius-panel) border border-line p-4" aria-label="Setup help">
        <h2 className="text-lg font-bold">Set up a local model (recommended)</h2>
        <pre className="overflow-auto rounded bg-wash p-3 text-sm">{`ollama pull llama3.2:3b\nollama pull nomic-embed-text\nollama serve`}</pre>
        <h2 className="pt-2 text-lg font-bold">Or a cloud provider (optional)</h2>
        <pre className="overflow-auto rounded bg-wash p-3 text-sm">{`CONVERTX_AI_CLOUD_PROVIDER=groq   # or openai / custom\nCONVERTX_AI_CLOUD_API_KEY=...\nCONVERTX_AI_CLOUD_CHAT_MODEL=...`}</pre>
        <p className="text-sm text-ink-soft">Details are in docs/AI_SETUP.md. Cloud AI is never used unless you tick the consent box for a request.</p>
      </section>
    </div>
  );
}
