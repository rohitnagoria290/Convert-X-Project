import { API_BASE, ApiError, fetchResultFile, getJson, postForm, type RequestOptions } from "./api";
import type { ConversionResult } from "./types";

/* ---------- Types mirroring backend/app/api/routes/ai.py ---------- */

export interface ProviderStatus {
  name: string;
  kind: "local" | "cloud";
  configured: boolean;
  reachable: boolean;
  chat_model: string;
  chat_model_available: boolean;
  embed_model: string;
  embed_model_available: boolean;
  detail: string;
}

export interface AiActionStatus { label: string; needs_ai: boolean; available: boolean; reason: string }

export interface AiStatus {
  enabled: boolean;
  message?: string;
  providers: ProviderStatus[];
  cloud_configured?: boolean;
  capabilities: { ocr?: { available: boolean; languages: string[] }; libreoffice?: boolean; ffmpeg?: boolean; [k: string]: unknown };
  audio?: { local_piper: boolean; cloud: boolean; available: boolean; reason: string };
  recommendation: { recommended: "local" | "cloud" | "none"; reason: string; notes: string[] } | null;
  actions?: Record<string, AiActionStatus>;
  privacy?: string;
}

export interface AiOptions {
  provider: "auto" | "local" | "cloud";
  cloud_consent: boolean;
  sensitive_cloud_consent: boolean;
}
export const DEFAULT_AI_OPTIONS: AiOptions = { provider: "auto", cloud_consent: false, sensitive_cloud_consent: false };

export interface WorkflowStep {
  action: string; label: string; params: Record<string, unknown>;
  status: "pending" | "running" | "done" | "failed" | "cancelled" | "skipped";
  message: string; notes: string[]; stats: Record<string, unknown>; seconds: number | null;
}
export interface WorkflowView {
  id: string; status: "queued" | "running" | "done" | "failed" | "cancelled"; error: string;
  result: (Omit<ConversionResult, "expires_at" | "stats"> & { notes: string[] }) | null;
  steps: WorkflowStep[]; completed: number; total: number;
}
export interface WorkflowHandle { workflow_id: string; token: string; poll_url: string }

export interface PlanStep {
  action: string; label: string; params: Record<string, unknown>; description: string; heavy: boolean;
  needs_ai: boolean; lossy: boolean; output_ext: string; available: boolean; unavailable_reason: string;
  auto_added: boolean; why: string;
}
export interface Plan {
  steps: PlanStep[]; explanation: string; issues: string[]; warnings: string[]; alternatives: string[];
  source: "rules" | "ai"; valid: boolean; requires_ai: boolean; needs_confirmation: boolean; estimate: string; final_ext: string;
}
export interface ActionInfo {
  name: string; label: string; description: string; inputs: string[]; needs_ai: boolean; heavy: boolean;
  available: boolean; reason: string; params: Record<string, { type?: string; enum?: string[]; default?: unknown; description?: string }>;
}

export interface Check { name: string; status: string; detail: string; verified?: boolean; weight?: number }

/* ---------- Requests ---------- */

export function optionFields(form: FormData, options: AiOptions): FormData {
  form.append("provider", options.provider);
  form.append("cloud_consent", String(options.cloud_consent));
  form.append("sensitive_cloud_consent", String(options.sensitive_cloud_consent));
  return form;
}

export const fetchAiStatus = (signal?: AbortSignal) => getJson<AiStatus>("/api/ai/status", signal);
export const fetchActions = (signal?: AbortSignal) => getJson<ActionInfo[]>("/api/ai/actions", signal);

export function formWith(file: File | null, fields: Record<string, string | boolean | number | undefined> = {}, options?: AiOptions, fileField = "file"): FormData {
  const form = new FormData();
  if (file) form.append(fileField, file, file.name);
  for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== "") form.append(k, String(v));
  if (options) optionFields(form, options);
  return form;
}

export const post = <T,>(path: string, form: FormData, options: RequestOptions = {}) => postForm<T>(path, form, options);

export function postJson<T>(path: string, body: unknown, headers: Record<string, string> = {}, signal?: AbortSignal): Promise<T> {
  return getJson<T>(path, signal, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body) });
}
export const authed = (token: string) => ({ "X-Session-Token": token });

/** Poll a workflow until it ends. Progress comes from the server; nothing here is simulated. */
export async function pollWorkflow(handle: WorkflowHandle, onUpdate: (v: WorkflowView) => void, signal: AbortSignal, intervalMs = 700): Promise<WorkflowView> {
  for (;;) {
    if (signal.aborted) throw new ApiError("aborted", "Cancelled.");
    const view = await getJson<WorkflowView>(handle.poll_url, signal, { headers: authed(handle.token) });
    onUpdate(view);
    if (["done", "failed", "cancelled"].includes(view.status)) return view;
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}
export const cancelWorkflow = (h: WorkflowHandle) =>
  getJson<WorkflowView>(`${h.poll_url}/cancel`, undefined, { method: "POST", headers: authed(h.token) });

/** Fetch a finished file and hand it to the browser as a download. */
export async function saveResult(downloadUrl: string, filename: string): Promise<void> {
  const blob = await fetchResultFile(downloadUrl);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export const absoluteUrl = (path: string) => `${API_BASE}${path}`;
