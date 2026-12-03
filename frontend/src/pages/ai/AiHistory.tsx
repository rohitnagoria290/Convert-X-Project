import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { PageTitle } from "../../components/ai/shared";
import { clearHistory, readHistory } from "../../lib/aiHistory";

export function AiHistory() {
  const [items, setItems] = useState(readHistory);
  return (
    <div className="space-y-6">
      <PageTitle title="History">A list of what you did in this browser. It is stored only on this device, contains file names but no file contents, and cannot re-download anything: results are deleted from the server after you download them or after they expire.</PageTitle>
      {items.length === 0 ? <Notice kind="info">Nothing yet.</Notice> : (<>
        <ul className="divide-y divide-line rounded-(--radius-panel) border border-line">{items.map((i) => <li key={i.id} className="flex items-center justify-between gap-3 px-4 py-3"><span className="min-w-0 truncate" title={i.filename}><strong>{i.tool}</strong> · {i.filename}</span><time className="shrink-0 text-sm text-ink-soft" dateTime={new Date(i.at).toISOString()}>{new Date(i.at).toLocaleString()}</time></li>)}</ul>
        <Button variant="secondary" onClick={() => { clearHistory(); setItems([]); }}>Clear history</Button>
      </>)}
    </div>
  );
}
