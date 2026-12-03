import { CheckCircle2, Download, RotateCcw } from "lucide-react";
import { formatBytes } from "../lib/format";
import type { Outcome } from "../lib/useConversion";
import type { PdfInfo, ToolsResponse } from "../lib/types";
import { buttonClasses, Button, Notice } from "./ui";

const prettyKey = (key: string) => key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function Facts({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-[0.9375rem]">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-ink-soft">{label}</dt>
          <dd className="min-w-0 break-words font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function FileResult({ outcome, catalogue, onReset }: {
  outcome: Extract<Outcome, { kind: "file" }>;
  catalogue: ToolsResponse;
  onReset: () => void;
}) {
  const { result, preview, url } = outcome;
  const rows: [string, string][] = [
    ["File", result.filename],
    ["Size", formatBytes(result.size_bytes)],
    ...Object.entries(result.stats).map(([key, value]): [string, string] => [
      prettyKey(key),
      typeof value === "boolean" ? (value ? "Yes" : "No") : String(value),
    ]),
  ];

  return (
    <section aria-labelledby="result-heading" className="rounded-(--radius-panel) border border-line bg-paper p-5 shadow-(--shadow-lift) sm:p-6">
      <div className="flex items-start gap-3">
        <CheckCircle2 className="mt-1 size-6 shrink-0 text-ok" aria-hidden />
        <div className="min-w-0">
          <h2 id="result-heading" className="text-2xl font-bold">Converted</h2>
          <p className="truncate text-ink-soft" title={result.filename}>{result.filename}</p>
        </div>
      </div>

      <div className="mt-5 grid gap-6 md:grid-cols-[1fr_auto] md:items-start">
        <Facts rows={rows} />
        {preview?.kind === "image" && (
          <img
            src={preview.url}
            alt="Preview of the converted image"
            className="max-h-56 max-w-full rounded-(--radius-field) border border-line bg-wash object-contain md:max-w-64"
          />
        )}
      </div>

      {preview?.kind === "text" && (
        <div className="mt-5">
          <p className="mb-1.5 text-sm font-semibold">Preview{preview.truncated ? " (first 4 KB)" : ""}</p>
          <pre className="max-h-56 overflow-auto rounded-(--radius-field) border border-line bg-wash p-3 text-sm leading-relaxed whitespace-pre-wrap break-words">{preview.text}</pre>
        </div>
      )}

      {result.notes.length > 0 && (
        <div className="mt-5">
          <Notice kind="info" title="Things to know">
            <ul className="list-disc space-y-1 pl-5">
              {result.notes.map((note) => <li key={note}>{note}</li>)}
            </ul>
          </Notice>
        </div>
      )}

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <a href={url} download={result.filename} className={buttonClasses("primary")}>
          <Download className="size-5" aria-hidden />
          Download {result.filename.split(".").pop()?.toUpperCase()}
        </a>
        <Button variant="secondary" onClick={onReset}>
          <RotateCcw className="size-4" aria-hidden />
          Convert another file
        </Button>
      </div>
      <p className="mt-4 text-sm text-ink-soft">
        {catalogue.delete_after_download
          ? "Your browser now holds this file, and the server's copy has been deleted."
          : `The server keeps this file for up to ${catalogue.result_ttl_minutes} minutes, then deletes it.`}
      </p>
    </section>
  );
}

export function InfoResult({ info, onReset }: { info: PdfInfo; onReset: () => void }) {
  const rows: [string, string][] = [
    ["File size", formatBytes(info.file_size)],
    ["Password-protected", info.encrypted ? "Yes" : "No"],
  ];
  if (info.page_count != null) rows.push(["Pages", String(info.page_count)]);
  if (info.page_size_points) {
    const [w, h] = info.page_size_points;
    rows.push(["Page size", `${info.page_size_name ? `${info.page_size_name}, ` : ""}${w} × ${h} pt`]);
  }
  if (info.pdf_version) rows.push(["PDF version", info.pdf_version]);
  if (info.has_text_layer != null) rows.push(["Selectable text", info.has_text_layer ? "Yes" : "No (looks like a scan)"]);
  const meta: [string, string | null][] = [
    ["Title", info.title], ["Author", info.author], ["Subject", info.subject], ["Created with", info.creator],
    ["Produced by", info.producer], ["Created", info.created], ["Modified", info.modified],
  ];
  for (const [label, value] of meta) if (value) rows.push([label, value]);

  return (
    <section aria-labelledby="result-heading" className="rounded-(--radius-panel) border border-line bg-paper p-5 shadow-(--shadow-lift) sm:p-6">
      <div className="flex items-start gap-3">
        <CheckCircle2 className="mt-1 size-6 shrink-0 text-ok" aria-hidden />
        <h2 id="result-heading" className="text-2xl font-bold">PDF details</h2>
      </div>
      <div className="mt-5"><Facts rows={rows} /></div>
      {info.notes.length > 0 && (
        <div className="mt-5">
          <Notice kind="info" title="Things to know">
            <ul className="list-disc space-y-1 pl-5">{info.notes.map((note) => <li key={note}>{note}</li>)}</ul>
          </Notice>
        </div>
      )}
      <div className="mt-6">
        <Button variant="secondary" onClick={onReset}>
          <RotateCcw className="size-4" aria-hidden />
          Check another file
        </Button>
      </div>
      <p className="mt-4 text-sm text-ink-soft">Nothing was kept on the server: the file was read and deleted straight away.</p>
    </section>
  );
}
