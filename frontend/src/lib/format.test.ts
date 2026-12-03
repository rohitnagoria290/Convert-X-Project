import { describe, expect, it } from "vitest";
import { extensionOf, formatBytes, formatLabel, splitFormats } from "./format";
import { searchTools, toolsForFiles } from "./tools";
import { validateOptions } from "./options";
import { catalogue, jsonTool, mergeTool } from "../test/fixtures";

describe("format helpers", () => {
  it("formats byte sizes", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(25 * 1024 * 1024)).toBe("25.0 MB");
    expect(formatBytes(-1)).toBe("");
  });

  it("extracts extensions from names and paths", () => {
    expect(extensionOf("Report.FINAL.PDF")).toBe(".pdf");
    expect(extensionOf("C:\\files\\a.png")).toBe(".png");
    expect(extensionOf(".hidden")).toBe("");
    expect(extensionOf("noext")).toBe("");
  });

  it("labels and splits formats", () => {
    expect(formatLabel(".png")).toBe("PNG");
    expect(splitFormats("PNG · JPG · WEBP")).toEqual(["PNG", "JPG", "WEBP"]);
  });
});

describe("tool search and matching", () => {
  it("matches name, formats and keywords, requiring every word", () => {
    expect(searchTools(catalogue.tools, "merge").map((t) => t.id)).toEqual(["pdf-merge"]);
    expect(searchTools(catalogue.tools, "combine pdf").map((t) => t.id)).toEqual(["pdf-merge"]);
    expect(searchTools(catalogue.tools, "combine json")).toEqual([]);
    expect(searchTools(catalogue.tools, ".json").map((t) => t.id)).toEqual(["json-format"]);
    expect(searchTools(catalogue.tools, "   ")).toHaveLength(2);
  });

  it("offers only tools that accept every dropped file", () => {
    const pdf = (n: string) => new File(["x"], n);
    expect(toolsForFiles(catalogue.tools, [pdf("a.json")]).map((t) => t.id)).toEqual(["json-format"]);
    expect(toolsForFiles(catalogue.tools, [pdf("a.pdf"), pdf("b.pdf")]).map((t) => t.id)).toEqual(["pdf-merge"]);
    expect(toolsForFiles(catalogue.tools, [pdf("a.json"), pdf("b.json")])).toEqual([]);
    expect(toolsForFiles(catalogue.tools, [])).toEqual([]);
  });
});

describe("validateOptions", () => {
  it("enforces required, integer and range rules for visible options only", () => {
    const tool = {
      ...jsonTool,
      options: [
        { name: "n", label: "Count", type: "number" as const, required: true, min: 1, max: 5 },
        { name: "x", label: "Hidden", type: "number" as const, required: true, visible_when: { mode: ["a"] } },
      ],
    };
    expect(validateOptions(tool, { n: "", mode: "b" })).toMatch(/Enter a value/);
    expect(validateOptions(tool, { n: "1.5", mode: "b" })).toMatch(/whole number/);
    expect(validateOptions(tool, { n: "0", mode: "b" })).toMatch(/at least 1/);
    expect(validateOptions(tool, { n: "9", mode: "b" })).toMatch(/at most 5/);
    expect(validateOptions(tool, { n: "3", mode: "b" })).toBeNull();
  });

  it("requires at least one of the catalogue's require_one_of fields", () => {
    const tool = {
      ...mergeTool,
      require_one_of: ["w", "h"],
      options: [
        { name: "w", label: "Width", type: "number" as const, required: false },
        { name: "h", label: "Height", type: "number" as const, required: false },
      ],
    };
    expect(validateOptions(tool, { w: "", h: "" })).toBe("Fill in at least one of: Width, Height.");
    expect(validateOptions(tool, { w: "", h: "100" })).toBeNull();
  });
});
