import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ApiError, convert, fetchResultFile, inspect } from "./api";
import { defaultValues, isOptionVisible, validateOptions } from "./options";
import type { Choice, ConversionResult, OptionValues, PdfInfo, ToolSpec, ToolsResponse, WorkbookInfo } from "./types";
import { checkFiles, type FileProblem } from "./validation";

export type Preview = { kind: "image"; url: string } | { kind: "text"; text: string; truncated: boolean };

export type Outcome =
  | { kind: "file"; result: ConversionResult; blob: Blob; url: string; preview: Preview | null }
  | { kind: "info"; info: PdfInfo };

/** The only way to reach "done" is for the server to confirm success and the file to have been fetched. */
export type Phase =
  | { name: "idle" }
  | { name: "uploading"; loaded: number; total: number }
  | { name: "processing" }
  | { name: "fetching" }
  | { name: "done"; outcome: Outcome }
  | { name: "error"; title: string; message: string };

export type SheetsState =
  | { state: "idle" }
  | { state: "loading" }
  | { state: "ready"; choices: Choice[] }
  | { state: "error"; message: string };

const TEXT_PREVIEW_BYTES = 4096;
export const ALL_SHEETS = "__all__";

export function applyPresets(tool: ToolSpec, values: OptionValues, presets: Record<string, string>): OptionValues {
  const next = { ...values };
  for (const [name, value] of Object.entries(presets)) {
    const option = tool.options.find((o) => o.name === name);
    if (option?.choices?.some((choice) => choice.value === value)) next[name] = value;
  }
  return next;
}

async function buildPreview(result: ConversionResult, blob: Blob, url: string): Promise<Preview | null> {
  if (result.media_type.startsWith("image/")) return { kind: "image", url };
  if (result.media_type.startsWith("text/") || result.media_type === "application/json") {
    const text = await blob.slice(0, TEXT_PREVIEW_BYTES).text();
    return { kind: "text", text, truncated: blob.size > TEXT_PREVIEW_BYTES };
  }
  return null;
}

export function useConversion(tool: ToolSpec, catalogue: ToolsResponse, presets: Record<string, string>, takeStashed: () => File[]) {
  const [files, setFiles] = useState<File[]>([]);
  const [problems, setProblems] = useState<FileProblem[]>([]);
  const [values, setValues] = useState<OptionValues>(() => applyPresets(tool, defaultValues(tool), presets));
  const [sheets, setSheets] = useState<SheetsState>({ state: "idle" });
  const [phase, setPhase] = useState<Phase>({ name: "idle" });

  const controller = useRef<AbortController | null>(null);
  const objectUrl = useRef<string | null>(null);
  const running = useRef(false); // blocks double submission even before React re-renders
  const stashChecked = useRef(false);

  const busy = phase.name === "uploading" || phase.name === "processing" || phase.name === "fetching";

  const releaseResult = useCallback(() => {
    if (objectUrl.current) {
      URL.revokeObjectURL(objectUrl.current);
      objectUrl.current = null;
    }
  }, []);

  useEffect(() => () => {
    controller.current?.abort();
    releaseResult();
  }, [releaseResult]);

  const clearResult = useCallback(() => {
    releaseResult();
    setPhase({ name: "idle" });
  }, [releaseResult]);

  const addFiles = useCallback((incoming: File[]) => {
    if (running.current) return;
    const { valid, problems: found } = checkFiles(incoming, tool.accept, catalogue.max_upload_bytes);
    const problemList = [...found];
    let next = valid;
    if (tool.multiple) {
      next = [...files, ...valid];
      if (next.length > tool.max_files) {
        for (const extra of next.slice(tool.max_files)) {
          problemList.push({ file: extra, message: `This tool takes at most ${tool.max_files} files at once.` });
        }
        next = next.slice(0, tool.max_files);
      }
    }
    setProblems(problemList);
    if (valid.length > 0) {
      setFiles(next);
      clearResult();
    }
  }, [tool, catalogue.max_upload_bytes, files, clearResult]);

  // Files dropped on the home page arrive here once.
  useEffect(() => {
    if (stashChecked.current) return;
    stashChecked.current = true;
    const stashed = takeStashed();
    if (stashed.length > 0) addFiles(stashed);
  }, [takeStashed, addFiles]);

  const removeFile = (index: number) => {
    if (running.current) return;
    setFiles((current) => current.filter((_, i) => i !== index));
    setProblems([]);
    clearResult();
  };
  const moveFile = (index: number, direction: -1 | 1) => {
    if (running.current) return;
    setFiles((current) => {
      const target = index + direction;
      if (target < 0 || target >= current.length) return current;
      const copy = [...current];
      [copy[index], copy[target]] = [copy[target] as File, copy[index] as File];
      return copy;
    });
    clearResult();
  };
  const setValue = (name: string, value: string | boolean) => {
    setValues((current) => ({ ...current, [name]: value }));
    if (phase.name === "done" || phase.name === "error") clearResult();
  };

  // Options whose choices come from the file itself (the sheets of a workbook).
  const sheetOption = tool.options.find((option) => option.source === "xlsx_sheets");
  const firstFile = files[0];
  useEffect(() => {
    if (!sheetOption || !tool.inspect_endpoint || !firstFile) {
      setSheets({ state: "idle" });
      return;
    }
    const abort = new AbortController();
    setSheets({ state: "loading" });
    inspect<WorkbookInfo>(tool.inspect_endpoint, firstFile, abort.signal)
      .then((info) => {
        const names = info.sheets.map((sheet) => sheet.name);
        const choices: Choice[] = [
          { value: "", label: `First sheet (${names[0]})` },
          ...names.map((name) => ({ value: name, label: name })),
          ...(names.length > 1 ? [{ value: ALL_SHEETS, label: "All sheets (ZIP of CSV files)" }] : []),
        ];
        setValues((current) => ({ ...current, [sheetOption.name]: "" }));
        setSheets({ state: "ready", choices });
      })
      .catch((error: unknown) => {
        if (abort.signal.aborted) return;
        setSheets({ state: "error", message: error instanceof Error ? error.message : "This workbook could not be read." });
      });
    return () => abort.abort();
  }, [firstFile, sheetOption, tool.inspect_endpoint]);

  const blockReason: string | null = (() => {
    if (!tool.available) return tool.unavailable_reason ?? "This tool isn't available on this server.";
    if (files.length === 0) return tool.multiple ? "Add your files to continue." : "Add a file to continue.";
    if (files.length < tool.min_files) return `Add at least ${tool.min_files} files to continue.`;
    if (sheets.state === "loading") return "Reading the workbook…";
    if (sheets.state === "error") return sheets.message;
    return validateOptions(tool, values);
  })();

  const cancel = () => controller.current?.abort();

  const run = async () => {
    if (running.current || blockReason) return;
    running.current = true;
    const abort = new AbortController();
    controller.current = abort;
    clearResult();
    setProblems([]);
    const total = files.reduce((sum, file) => sum + file.size, 0);
    setPhase(tool.output === "info" ? { name: "processing" } : { name: "uploading", loaded: 0, total });

    try {
      if (tool.output === "info") {
        const info = await inspect<PdfInfo>(tool.endpoint, files[0] as File, abort.signal);
        setPhase({ name: "done", outcome: { kind: "info", info } });
        toast.success("Details ready");
        return;
      }

      const result = await convert(tool, files, values, {
        signal: abort.signal,
        onUploadProgress: (loaded, size) => setPhase({ name: "uploading", loaded, total: size }),
        onUploadComplete: () => setPhase({ name: "processing" }),
      });

      setPhase({ name: "fetching" });
      let blob: Blob;
      try {
        blob = await fetchResultFile(result.download_url, abort.signal);
      } catch (error) {
        if (error instanceof ApiError && error.kind === "aborted") throw error;
        throw new ApiError("server", `The conversion finished, but the file couldn't be downloaded: ${error instanceof Error ? error.message : "unknown error"}`);
      }
      const url = URL.createObjectURL(blob);
      objectUrl.current = url;
      const preview = await buildPreview(result, blob, url);
      setPhase({ name: "done", outcome: { kind: "file", result, blob, url, preview } });
      toast.success(`Converted: ${result.filename}`);
    } catch (error) {
      if (error instanceof ApiError && error.kind === "aborted") {
        setPhase({ name: "idle" });
        toast.message("Cancelled");
        return;
      }
      const message = error instanceof Error ? error.message : "Something went wrong.";
      const network = error instanceof ApiError && error.kind === "network";
      setPhase({ name: "error", title: network ? "Can't reach the server" : "Couldn't convert this file", message });
      toast.error(message);
    } finally {
      running.current = false;
      controller.current = null;
    }
  };

  const reset = () => {
    if (running.current) return;
    setFiles([]);
    setProblems([]);
    clearResult();
  };

  const visibleOptions = tool.options.filter((option) => isOptionVisible(option, values));

  return {
    files, problems, values, sheets, phase, busy, blockReason, visibleOptions,
    addFiles, removeFile, moveFile, setValue, run, cancel, reset,
  };
}
