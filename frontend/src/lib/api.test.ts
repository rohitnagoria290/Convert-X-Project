import { describe, expect, it } from "vitest";
import { buildFormData, errorFromResponse } from "./api";
import { catalogue, jsonTool, mergeTool } from "../test/fixtures";

describe("errorFromResponse", () => {
  it("uses the backend error envelope message and code", () => {
    const error = errorFromResponse(422, JSON.stringify({ error: { code: "invalid_file", message: "This PDF is password protected." } }));
    expect(error.message).toBe("This PDF is password protected.");
    expect(error.code).toBe("invalid_file");
    expect(error.status).toBe(422);
    expect(error.kind).toBe("server");
  });

  it("explains 413 even when the body is not JSON", () => {
    expect(errorFromResponse(413, "<html>Request Entity Too Large</html>").message).toMatch(/too large/i);
  });

  it.each([502, 503, 504])("treats %i as the server being temporarily unavailable", (status) => {
    expect(errorFromResponse(status, "").message).toMatch(/temporarily unavailable/i);
  });

  it("never shows raw HTML or a stack trace for unknown failures", () => {
    const message = errorFromResponse(500, "<pre>Traceback (most recent call last)</pre>").message;
    expect(message).toMatch(/status 500/);
    expect(message).not.toMatch(/Traceback/);
  });

  it("ignores an envelope with no message", () => {
    expect(errorFromResponse(400, JSON.stringify({ error: {} })).message).toMatch(/status 400/);
  });
});

describe("buildFormData", () => {
  it("uses 'file' for single-file tools and 'files' for multi-file tools", () => {
    const a = new File(["x"], "a.json");
    expect([...buildFormData(jsonTool, [a], {}).keys()]).toEqual(["file"]);
    const pdfs = [new File(["x"], "a.pdf"), new File(["y"], "b.pdf")];
    expect([...buildFormData(mergeTool, pdfs, {}).keys()]).toEqual(["files", "files"]);
  });

  it("sends fixed values and only visible, non-empty options", () => {
    const tool = {
      ...catalogue.tools[0]!,
      fixed_values: { target_format: "png" },
      options: [
        { name: "quality", label: "Quality", type: "number" as const, required: false },
        { name: "width", label: "Width", type: "number" as const, required: false },
        { name: "flag", label: "Flag", type: "checkbox" as const, required: false },
        { name: "hidden", label: "Hidden", type: "text" as const, required: false, visible_when: { target_format: ["jpg"] } },
      ],
    };
    const form = buildFormData(tool, [new File(["x"], "a.json")], { quality: " 80 ", width: "", flag: false, hidden: "secret", target_format: "png" });
    expect(form.get("target_format")).toBe("png");
    expect(form.get("quality")).toBe("80");
    expect(form.has("width")).toBe(false);
    expect(form.get("flag")).toBe("false");
    expect(form.has("hidden")).toBe(false);
  });
});
