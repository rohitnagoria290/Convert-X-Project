import { ChevronRight, Wand2, X } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { DropZone } from "../components/DropZone";
import { FileList } from "../components/FileList";
import { CatalogueGate } from "../components/Layout";
import { OptionField } from "../components/OptionField";
import { FileResult, InfoResult } from "../components/ResultPanel";
import { Badge, Button, FormatFlow, Notice } from "../components/ui";
import { useApp } from "../lib/app-context";
import { formatBytes } from "../lib/format";
import { primaryCategory } from "../lib/tools";
import type { ToolSpec, ToolsResponse } from "../lib/types";
import { useConversion } from "../lib/useConversion";
import { NotFound } from "./NotFound";

export function ToolPage() {
  const { toolId } = useParams();
  return (
    <CatalogueGate>
      {(catalogue) => {
        const tool = catalogue.tools.find((t) => t.id === toolId);
        // Keyed so moving between tools always starts from a clean workspace.
        return tool ? <Workspace key={tool.id} tool={tool} catalogue={catalogue} /> : <NotFound what="tool" />;
      }}
    </CatalogueGate>
  );
}

function Workspace({ tool, catalogue }: { tool: ToolSpec; catalogue: ToolsResponse }) {
  const { takeStashedFiles } = useApp();
  const [search] = useSearchParams();
  const presets = Object.fromEntries(search.entries());
  const state = useConversion(tool, catalogue, presets, takeStashedFiles);
  const { files, problems, values, sheets, phase, busy, blockReason, visibleOptions } = state;
  const category = primaryCategory(tool);
  const uploading = phase.name === "uploading" ? phase : null;
  const percent = uploading && uploading.total > 0 ? Math.min(100, Math.round((uploading.loaded / uploading.total) * 100)) : 0;
  const verb = tool.output === "info" ? "Get details" : "Convert";

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 sm:py-14">
      <nav aria-label="Breadcrumb" className="mb-5 flex items-center gap-1 text-sm text-ink-soft">
        <Link to="/tools" className="rounded hover:text-accent-700 hover:underline">All tools</Link>
        <ChevronRight className="size-4" aria-hidden />
        <Link to={`/category/${category.slug}`} className="rounded hover:text-accent-700 hover:underline">{category.title}</Link>
      </nav>

      <header>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <h1 className="text-4xl font-extrabold leading-tight sm:text-5xl">{tool.name}</h1>
          {tool.badge === "lossy" && <Badge kind="lossy">Lossy</Badge>}
          {tool.badge === "best-effort" && <Badge kind="best-effort">Best effort</Badge>}
        </div>
        <p className="mt-3 text-lg text-ink-soft">{tool.description}</p>
        <div className="mt-4"><FormatFlow from={tool.from_format} to={tool.to_format} /></div>
      </header>

      <div className="mt-6 space-y-3">
        {!tool.available && (
          <Notice kind="error" title="This tool isn't available on this server">
            {tool.unavailable_reason}
          </Notice>
        )}
        {tool.caution && <Notice kind={tool.badge ? "warn" : "info"}>{tool.caution}</Notice>}
      </div>

      <section aria-labelledby="file-heading" className="mt-8">
        <h2 id="file-heading" className="mb-3 text-xl font-bold">{tool.multiple ? "Your files" : "Your file"}</h2>

        {files.length === 0 ? (
          <DropZone
            accept={tool.accept}
            multiple={tool.multiple}
            maxBytes={catalogue.max_upload_bytes}
            disabled={!tool.available || busy}
            compact
            onFiles={state.addFiles}
          />
        ) : (
          <div className="space-y-3">
            <FileList files={files} reorderable={tool.multiple} disabled={busy} onRemove={state.removeFile} onMove={state.moveFile} />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-ink-soft">
                {files.length} {files.length === 1 ? "file" : "files"}, {formatBytes(files.reduce((sum, f) => sum + f.size, 0))} in total
                {tool.multiple && files.length > 1 ? ". Files are used in this order." : ""}
              </p>
              <div className="flex gap-2">
                {tool.multiple && files.length < tool.max_files && (
                  <label className="inline-flex h-9 cursor-pointer items-center rounded-(--radius-field) border border-line-strong px-3.5 text-sm font-semibold text-ink hover:border-accent-500 hover:text-accent-700 focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-accent-500">
                    Add more
                    <input
                      type="file"
                      multiple
                      className="sr-only"
                      accept={tool.accept.join(",")}
                      disabled={busy}
                      onChange={(event) => {
                        state.addFiles(Array.from(event.target.files ?? []));
                        event.target.value = "";
                      }}
                    />
                  </label>
                )}
                <Button variant="ghost" size="sm" disabled={busy} onClick={state.reset}>
                  <X className="size-4" aria-hidden />
                  {tool.multiple ? "Remove all" : "Remove file"}
                </Button>
              </div>
            </div>
          </div>
        )}

        {problems.length > 0 && (
          <div className="mt-3">
            <Notice kind="error" title={problems.length === 1 ? "That file can't be used" : "Some files can't be used"} role="alert">
              <ul className="space-y-1">
                {problems.map((problem, index) => (
                  <li key={`${problem.file.name}-${index}`}><strong className="font-semibold">{problem.file.name}</strong>: {problem.message}</li>
                ))}
              </ul>
            </Notice>
          </div>
        )}
      </section>

      {visibleOptions.length > 0 && (
        <section aria-labelledby="settings-heading" className="mt-8">
          <h2 id="settings-heading" className="mb-3 text-xl font-bold">Settings</h2>
          <div className="grid gap-x-5 gap-y-4 sm:grid-cols-2">
            {visibleOptions.map((option) => (
              <OptionField
                key={option.name}
                option={option}
                value={values[option.name] ?? ""}
                onChange={(value) => state.setValue(option.name, value)}
                dynamicChoices={sheets.state === "ready" ? sheets.choices : null}
                disabled={busy || !tool.available}
              />
            ))}
          </div>
        </section>
      )}

      <section className="mt-8" aria-label="Convert">
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={state.run} loading={busy} disabled={Boolean(blockReason) || busy} aria-describedby={blockReason ? "block-reason" : undefined}>
            {!busy && <Wand2 className="size-5" aria-hidden />}
            {busy ? (phase.name === "uploading" ? "Uploading…" : phase.name === "fetching" ? "Finishing…" : "Converting…") : verb}
          </Button>
          {(phase.name === "uploading" || phase.name === "processing") && (
            <Button variant="ghost" onClick={state.cancel}>Cancel</Button>
          )}
          {blockReason && !busy && <p id="block-reason" className="text-sm text-ink-soft">{blockReason}</p>}
        </div>

        <div className="mt-5" aria-live="polite">
          {phase.name === "uploading" && (
            <div>
              <div className="mb-1.5 flex justify-between text-sm">
                <span className="font-medium">Uploading your {files.length === 1 ? "file" : "files"}</span>
                <span className="tabular-nums text-ink-soft">{percent}%</span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-accent-100" role="progressbar" aria-label="Upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
                <div className="h-full rounded-full bg-accent-600 transition-[width] duration-150" style={{ width: `${percent}%` }} />
              </div>
            </div>
          )}
          {(phase.name === "processing" || phase.name === "fetching") && (
            <div>
              <p className="mb-1.5 text-sm font-medium">{phase.name === "processing" ? (tool.output === "info" ? "Reading your PDF…" : "Converting on the server…") : "Preparing your download…"}</p>
              <div className="h-2 overflow-hidden rounded-full bg-accent-100" role="progressbar" aria-label="Working" aria-busy="true">
                <div className="sweep h-full w-full" />
              </div>
            </div>
          )}
          {phase.name === "error" && (
            <Notice kind="error" title={phase.title} role="alert">
              <p>{phase.message}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" onClick={state.run} disabled={Boolean(blockReason)}>Try again</Button>
                <Button size="sm" variant="secondary" onClick={state.reset}>Choose another file</Button>
              </div>
            </Notice>
          )}
        </div>

        {phase.name === "done" && (
          <div className="mt-5">
            {phase.outcome.kind === "file"
              ? <FileResult outcome={phase.outcome} catalogue={catalogue} onReset={state.reset} />
              : <InfoResult info={phase.outcome.info} onReset={state.reset} />}
          </div>
        )}
      </section>
    </div>
  );
}
