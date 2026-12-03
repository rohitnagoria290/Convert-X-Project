import type { ConversionResult, OptionValues, ToolSpec, ToolsResponse } from "./types";
import { isOptionVisible } from "./options";

const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
/** Base URL of the API. Unset in a production build means "same origin". */
export const API_BASE = (configured ?? (import.meta.env.DEV ? "http://localhost:8000" : "")).replace(/\/+$/, "");

export type ApiErrorKind = "network" | "timeout" | "aborted" | "server";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number;
  readonly code: string;

  constructor(kind: ApiErrorKind, message: string, status = 0, code: string = kind) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.code = code;
  }
}

const UNREACHABLE =
  `Can't reach the ConvertX server${API_BASE ? ` at ${API_BASE}` : ""}. ` +
  "Check that the backend is running and that this site's address is listed in its allowed origins.";

/** Turn an HTTP error response into an ApiError, using the backend's error envelope when present. */
export function errorFromResponse(status: number, bodyText: string): ApiError {
  try {
    const parsed = JSON.parse(bodyText) as { error?: { code?: string; message?: string } };
    if (parsed.error?.message) {
      return new ApiError("server", parsed.error.message, status, parsed.error.code ?? "error");
    }
  } catch {
    /* not JSON: fall through to a generic message */
  }
  if (status === 413) {
    return new ApiError("server", "The file is too large for the server to accept.", status, "file_too_large");
  }
  if (status === 502 || status === 503 || status === 504) {
    return new ApiError("server", "The server is temporarily unavailable. Please try again in a moment.", status);
  }
  return new ApiError("server", `The server returned an unexpected response (status ${status}).`, status);
}

export interface RequestOptions {
  signal?: AbortSignal;
  /** Real bytes sent so far. */
  onUploadProgress?: (loaded: number, total: number) => void;
  /** Fired once the whole request body has been sent and the server starts working. */
  onUploadComplete?: () => void;
  timeoutMs?: number;
  /** Extra request headers (e.g. the secret chat or workflow token). */
  headers?: Record<string, string>;
}

/** POST multipart form data with real upload progress (fetch cannot report it). */
export function postForm<T>(path: string, form: FormData, options: RequestOptions = {}): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}${path}`);
    xhr.timeout = options.timeoutMs ?? 5 * 60_000;
    xhr.responseType = "text";
    for (const [k, v] of Object.entries(options.headers ?? {})) xhr.setRequestHeader(k, v);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) options.onUploadProgress?.(event.loaded, event.total);
    };
    xhr.upload.onload = () => options.onUploadComplete?.();
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as T);
        } catch {
          reject(new ApiError("server", "The server sent a response ConvertX could not read.", xhr.status));
        }
      } else {
        reject(errorFromResponse(xhr.status, xhr.responseText));
      }
    };
    xhr.onerror = () => reject(new ApiError("network", UNREACHABLE));
    xhr.ontimeout = () => reject(new ApiError("timeout", "The request took too long and was stopped. Try a smaller file."));
    xhr.onabort = () => reject(new ApiError("aborted", "Cancelled."));

    if (options.signal) {
      if (options.signal.aborted) {
        reject(new ApiError("aborted", "Cancelled."));
        return;
      }
      options.signal.addEventListener("abort", () => xhr.abort(), { once: true });
    }
    xhr.send(form);
  });
}

export async function getJson<T>(path: string, signal?: AbortSignal, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw new ApiError("aborted", "Cancelled.");
    throw new ApiError("network", UNREACHABLE);
  }
  const text = await response.text();
  if (!response.ok) throw errorFromResponse(response.status, text);
  if (response.status === 204 || text === "") return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError("server", "The server sent a response ConvertX could not read.", response.status);
  }
}

export const fetchTools = (signal?: AbortSignal) => getJson<ToolsResponse>("/api/tools", signal);

/** Fetch the finished file as a Blob. Only called after the server has confirmed the conversion. */
export async function fetchResultFile(downloadUrl: string, signal?: AbortSignal): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${downloadUrl}`, { signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw new ApiError("aborted", "Cancelled.");
    throw new ApiError("network", UNREACHABLE);
  }
  if (!response.ok) throw errorFromResponse(response.status, await response.text());
  return response.blob();
}

/** Build the multipart body for a tool: files, fixed values, then every visible option that has a value. */
export function buildFormData(tool: ToolSpec, files: File[], values: OptionValues): FormData {
  const form = new FormData();
  const field = tool.multiple ? "files" : "file";
  for (const file of files) form.append(field, file, file.name);

  for (const [name, value] of Object.entries(tool.fixed_values)) form.append(name, String(value));
  for (const option of tool.options) {
    if (!isOptionVisible(option, values)) continue;
    const value = values[option.name];
    if (option.type === "checkbox") {
      form.append(option.name, value ? "true" : "false");
    } else if (typeof value === "string" && value.trim() !== "") {
      form.append(option.name, value.trim());
    }
  }
  return form;
}

export function convert(tool: ToolSpec, files: File[], values: OptionValues, options: RequestOptions) {
  return postForm<ConversionResult>(tool.endpoint, buildFormData(tool, files, values), options);
}

export function inspect<T>(endpoint: string, file: File, signal?: AbortSignal) {
  const form = new FormData();
  form.append("file", file, file.name);
  return postForm<T>(endpoint, form, { signal, timeoutMs: 60_000 });
}
