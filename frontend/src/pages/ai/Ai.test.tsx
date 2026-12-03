import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppProvider } from "../../lib/app-context";
import { catalogue } from "../../test/fixtures";
import { AiRoutes } from "./AiRoutes";
import { readHistory, addHistory, clearHistory } from "../../lib/aiHistory";
import { optionFields, DEFAULT_AI_OPTIONS } from "../../lib/aiApi";

const status = (over: Record<string, unknown> = {}) => ({
  enabled: true, providers: [{ name: "ollama", kind: "local", configured: true, reachable: false, chat_model: "llama3.2:3b", chat_model_available: false, embed_model: "nomic-embed-text", embed_model_available: false, detail: "Ollama is not reachable. Start it with 'ollama serve'." }],
  cloud_configured: false, capabilities: { ocr: { available: false, languages: [] }, libreoffice: false },
  audio: { local_piper: false, cloud: false, available: false, reason: "No text-to-speech engine is set up." },
  recommendation: { recommended: "none", reason: "No AI model is ready. Deterministic features still work.", notes: [] },
  privacy: "Files are processed temporarily and deleted.", ...over,
});

function mockApi(aiStatus: unknown, actions: unknown[] = []) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/tools")) return new Response(JSON.stringify(catalogue), { status: 200 });
    if (url.endsWith("/api/ai/status")) return new Response(JSON.stringify(aiStatus), { status: 200 });
    if (url.endsWith("/api/ai/actions")) return new Response(JSON.stringify(actions), { status: 200 });
    return new Response("{}", { status: 404 });
  }));
}

function renderAt(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><AppProvider><Routes><Route path="/ai/*" element={<AiRoutes />} /></Routes></AppProvider></MemoryRouter>);
}
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

describe("AI workspace", () => {
  it("shows honest unavailable states instead of fake readiness", async () => {
    mockApi(status());
    renderAt("/ai");
    expect(await screen.findByText(/Tesseract is not installed/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Needs AI model/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/No text-to-speech engine/i)).toBeInTheDocument();
  });

  it("reports when AI is disabled and points to the classic tools", async () => {
    mockApi(status({ enabled: false, message: "AI features are turned off on this server.", providers: [] }));
    renderAt("/ai");
    expect(await screen.findByText(/AI is turned off on this server/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /See all 19 tools/i })).toBeInTheDocument();
  });

  it("keeps cloud consent off by default and disables the cloud option when not configured", async () => {
    mockApi(status());
    renderAt("/ai/chat");
    const cloudCheckbox = await screen.findByRole("checkbox", { name: /allow this request to send document text to the cloud/i });
    expect(cloudCheckbox).not.toBeChecked();
    expect(cloudCheckbox).toBeDisabled();
    expect(screen.getByRole("option", { name: /Cloud \(not configured\)/i })).toBeDisabled();
  });

  it("requires the second, separate consent for personal data once cloud consent is given", async () => {
    mockApi(status({ cloud_configured: true }));
    renderAt("/ai/chat");
    const cloud = await screen.findByRole("checkbox", { name: /allow this request to send document text to the cloud/i });
    expect(screen.queryByRole("checkbox", { name: /separately confirm/i })).not.toBeInTheDocument();
    await userEvent.click(cloud);
    expect(await screen.findByRole("checkbox", { name: /separately.*confirm/i })).not.toBeChecked();
  });

  it("settings never shows or asks for an API key", async () => {
    mockApi(status());
    renderAt("/ai/settings");
    expect(await screen.findByText(/API keys never reach the browser/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/api key/i)).not.toBeInTheDocument();
  });

  it("OCR page explains when Tesseract is missing and disables the button", async () => {
    mockApi(status());
    renderAt("/ai/ocr");
    expect(await screen.findByText(/Tesseract OCR is not installed on this server/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run OCR/i })).toBeDisabled();
  });

  it("voice input always offers a typed alternative and discloses where audio goes", async () => {
    mockApi(status());
    renderAt("/ai/audio");
    expect(await screen.findByText(/Where does your voice go/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Type here/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Create audio/i })).toBeDisabled();
  });

  it("workflow builder lists only available operations and marks the rest unavailable", async () => {
    mockApi(status(), [
      { name: "compress_pdf", label: "Compress PDF", description: "d", inputs: [".pdf"], needs_ai: false, heavy: false, available: true, reason: "", params: {} },
      { name: "ocr", label: "OCR", description: "d", inputs: [".pdf"], needs_ai: false, heavy: true, available: false, reason: "Tesseract OCR is not installed on this server.", params: {} },
    ]);
    renderAt("/ai/workflows");
    expect(await screen.findByRole("option", { name: "Compress PDF" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "OCR" })).not.toBeInTheDocument();
    expect(await screen.findByText(/OCR \(Tesseract OCR is not installed/)).toBeInTheDocument();
  });
});

describe("local helpers", () => {
  it("history stores names only and can be cleared", () => {
    addHistory({ tool: "OCR", filename: "a.pdf" });
    expect(readHistory()).toHaveLength(1);
    expect(JSON.stringify(readHistory())).not.toMatch(/content|blob/);
    clearHistory();
    expect(readHistory()).toEqual([]);
  });
  it("history survives unavailable storage", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(readHistory()).toEqual([]);
  });
  it("every AI request carries explicit consent flags, defaulting to false", () => {
    const f = optionFields(new FormData(), DEFAULT_AI_OPTIONS);
    expect(f.get("cloud_consent")).toBe("false");
    expect(f.get("sensitive_cloud_consent")).toBe("false");
    expect(f.get("provider")).toBe("auto");
  });
});
