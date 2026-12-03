import { useState } from "react";
import { Button, Notice } from "../../components/ui";
import { FileOutCard, FilePick, OpStatus, PageTitle, useOperation, type FileOut } from "../../components/ai/shared";
import { formWith, post } from "../../lib/aiApi";

interface Scan { findings: { category: string; preview: string; confidence: string; where: string; count: number }[]; counts: Record<string, number>; scanned_pages: number[]; notes: string[] }
const LABEL: Record<string, string> = { email: "Email addresses", phone: "Phone numbers", aadhaar: "Aadhaar numbers", pan: "PAN", credit_card: "Card numbers", ifsc: "IFSC codes", ssn: "SSN", ip_address: "IP addresses", date_of_birth: "Dates of birth", address: "Addresses", passport: "Passport numbers" };

export function AiPrivacy() {
  const [file, setFile] = useState<File | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [stripMeta, setStripMeta] = useState(true);
  const scan = useOperation<Scan>();
  const red = useOperation<FileOut>();
  const s = scan.state.kind === "done" ? scan.state.value : null;
  const doScan = () => file && scan.run("Scanning for personal data…", async (sig) => { const r = await post<Scan>("/api/ai/privacy/scan", formWith(file), { signal: sig }); setChosen(new Set(Object.keys(r.counts))); return r; });
  const doRedact = () => file && red.run("Removing and verifying…", () => post<FileOut>("/api/ai/privacy/redact", formWith(file, { categories: [...chosen].join(","), strip_metadata: stripMeta }), { timeoutMs: 300_000 }));
  const toggle = (c: string) => setChosen((p) => { const n = new Set(p); n.has(c) ? n.delete(c) : n.add(c); return n; });
  return (
    <div className="space-y-6">
      <PageTitle title="Privacy Shield">Find personal data, choose what to remove, and get a new file with those values permanently deleted (not just covered), verified by re-reading the result. Nothing is sent to any AI service.</PageTitle>
      <FilePick accept={[".pdf", ".docx", ".txt", ".csv"]} file={file} onFile={(f) => { setFile(f); scan.reset(); red.reset(); }} />
      <Button onClick={doScan} disabled={!file} loading={scan.state.kind === "running"}>Scan for personal data</Button>
      <OpStatus state={scan.state} />
      {s && (
        <section className="space-y-4 rounded-(--radius-panel) border border-line p-5" aria-label="Findings">
          {Object.keys(s.counts).length === 0 ? <Notice kind="success" title="Nothing found">No patterns matched. This does not prove the file has no personal data (names and free-text details are not detected).</Notice> : (
            <fieldset><legend className="font-bold">Found. Tick what to remove</legend>
              {Object.entries(s.counts).map(([c, n]) => (<label key={c} className="mt-2 flex items-start gap-2"><input type="checkbox" className="mt-1 size-4" checked={chosen.has(c)} onChange={() => toggle(c)} /><span><strong>{LABEL[c] ?? c}</strong> ({n}) <span className="text-sm text-ink-soft">e.g. {s.findings.filter((f) => f.category === c).slice(0, 3).map((f) => f.preview).join(", ")}</span></span></label>))}
            </fieldset>)}
          {s.notes.map((n) => <p key={n} className="text-sm text-ink-soft">{n}</p>)}
          {Object.keys(s.counts).length > 0 && (<>
            <label className="flex items-center gap-2"><input type="checkbox" className="size-4" checked={stripMeta} onChange={(e) => setStripMeta(e.target.checked)} /> Also remove document metadata (author, title…)</label>
            <Button onClick={doRedact} disabled={!chosen.size} loading={red.state.kind === "running"}>Remove selected data</Button>
          </>)}
        </section>
      )}
      <OpStatus state={red.state} />
      {red.state.kind === "done" && <FileOutCard out={red.state.value} tool="Privacy Shield" onReset={() => red.reset()} />}
    </div>
  );
}
