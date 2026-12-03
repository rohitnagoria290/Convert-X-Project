import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProvider } from "../lib/app-context";
import { catalogue, conversionResult } from "../test/fixtures";
import { ToolPage } from "./ToolPage";

type Step = (xhr: FakeXHR) => void;
let nextXhr: Step;
let sent: FormData | null = null;

class FakeXHR {
  upload: { onprogress: ((e: unknown) => void) | null; onload: (() => void) | null } = { onprogress: null, onload: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;
  status = 0;
  responseText = "";
  timeout = 0;
  responseType = "";
  open() {}
  abort() { this.onabort?.(); }
  send(body: FormData) {
    sent = body;
    queueMicrotask(() => nextXhr(this));
  }
}

const succeed: Step = (xhr) => {
  xhr.upload.onprogress?.({ lengthComputable: true, loaded: 5, total: 5 });
  xhr.upload.onload?.();
  xhr.status = 200;
  xhr.responseText = JSON.stringify(conversionResult);
  xhr.onload?.();
};

function mockFetch(download: () => Response | Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/api/tools")) return new Response(JSON.stringify(catalogue), { status: 200 });
    return download();
  }));
}

function renderTool() {
  return render(
    <MemoryRouter initialEntries={["/tool/json-format"]}>
      <AppProvider>
        <Routes>
          <Route path="/tool/:toolId" element={<ToolPage />} />
        </Routes>
      </AppProvider>
    </MemoryRouter>,
  );
}

async function addFile(name: string, content = '{"a":1}') {
  const input = (await screen.findByText(/JSON Formatter/i, { selector: "h1" }).then(() => document.querySelector('input[type="file"]'))) as HTMLInputElement;
  await userEvent.upload(input, new File([content], name, { type: "application/json" }), { applyAccept: false });
}

beforeEach(() => {
  sent = null;
  vi.stubGlobal("XMLHttpRequest", FakeXHR);
  URL.createObjectURL = vi.fn(() => "blob:fake");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

describe("tool workspace", () => {
  it("keeps Convert disabled until a file is added, and says why", async () => {
    mockFetch(() => new Response("{}"));
    renderTool();
    const button = await screen.findByRole("button", { name: "Convert" });
    expect(button).toBeDisabled();
    expect(screen.getByText(/Add a file to continue/)).toBeInTheDocument();
  });

  it("rejects a wrong file type in the browser without uploading anything", async () => {
    mockFetch(() => new Response("{}"));
    renderTool();
    await addFile("notes.exe");
    expect(await screen.findByRole("alert")).toHaveTextContent("notes.exe");
    expect(sent).toBeNull();
    expect(screen.getByRole("button", { name: "Convert" })).toBeDisabled();
  });

  it("uploads, fetches the real file, then shows the success state with a download link", async () => {
    nextXhr = succeed;
    mockFetch(() => new Response('{"a": 1}', { status: 200, headers: { "content-type": "application/json" } }));
    renderTool();
    await addFile("data.json");
    await userEvent.click(screen.getByRole("button", { name: "Convert" }));

    expect(await screen.findByRole("heading", { name: "Converted" })).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /Download JSON/ });
    expect(link).toHaveAttribute("href", "blob:fake");
    expect(link).toHaveAttribute("download", "data-formatted.json");
    expect(sent?.get("file")).toBeInstanceOf(File);
    expect(screen.getByText(/server's copy has been deleted/)).toBeInTheDocument();
    expect(screen.getByText('{"a": 1}')).toBeInTheDocument(); // real text preview
  });

  it("shows the server's own error message when the conversion is rejected", async () => {
    nextXhr = (xhr) => {
      xhr.status = 422;
      xhr.responseText = JSON.stringify({ error: { code: "invalid_json", message: "Line 1: Expecting value." } });
      xhr.onload?.();
    };
    mockFetch(() => new Response("{}"));
    renderTool();
    await addFile("bad.json", "{oops");
    await userEvent.click(screen.getByRole("button", { name: "Convert" }));
    const alert = await screen.findByText("Line 1: Expecting value.", { selector: "p, div, span" });
    expect(alert).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
    expect(screen.queryByRole("heading", { name: "Converted" })).not.toBeInTheDocument();
  });

  it("explains an unreachable backend instead of failing silently", async () => {
    nextXhr = (xhr) => xhr.onerror?.();
    mockFetch(() => new Response("{}"));
    renderTool();
    await addFile("data.json");
    await userEvent.click(screen.getByRole("button", { name: "Convert" }));
    expect(await screen.findByText("Can't reach the server")).toBeInTheDocument();
  });

  it("does not claim success when the finished file can't be downloaded", async () => {
    nextXhr = succeed;
    mockFetch(() => new Response(JSON.stringify({ error: { code: "gone", message: "This result has expired." } }), { status: 410 }));
    renderTool();
    await addFile("data.json");
    await userEvent.click(screen.getByRole("button", { name: "Convert" }));
    await waitFor(() => expect(screen.getByText(/couldn't be downloaded: This result has expired/)).toBeInTheDocument());
    expect(screen.queryByRole("heading", { name: "Converted" })).not.toBeInTheDocument();
  });
});

describe("catalogue loading", () => {
  it("shows a clear message when the server is down on first load", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    renderTool();
    expect(await screen.findByText("ConvertX can't reach its server")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
