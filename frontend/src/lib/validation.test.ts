import { describe, expect, it } from "vitest";
import { checkFiles } from "./validation";

const file = (name: string, size = 10) => new File([new Uint8Array(size)], name);

describe("checkFiles", () => {
  const accept = [".pdf", ".png"];

  it("accepts allowed extensions case-insensitively", () => {
    const { valid, problems } = checkFiles([file("a.PDF"), file("b.png")], accept, 1000);
    expect(valid).toHaveLength(2);
    expect(problems).toHaveLength(0);
  });

  it("rejects unsupported types and names what is accepted", () => {
    const { valid, problems } = checkFiles([file("a.exe")], accept, 1000);
    expect(valid).toHaveLength(0);
    expect(problems[0]?.message).toContain(".exe");
    expect(problems[0]?.message).toContain(".pdf, .png");
  });

  it("rejects files with no extension", () => {
    expect(checkFiles([file("README")], accept, 1000).problems[0]?.message).toMatch(/no file extension/);
  });

  it("rejects empty files", () => {
    expect(checkFiles([file("a.pdf", 0)], accept, 1000).problems[0]?.message).toMatch(/empty/);
  });

  it("rejects files over the size limit but keeps the ones under it", () => {
    const { valid, problems } = checkFiles([file("big.pdf", 2000), file("ok.pdf", 500)], accept, 1000);
    expect(valid.map((f) => f.name)).toEqual(["ok.pdf"]);
    expect(problems[0]?.message).toMatch(/limit/);
  });

  it("does not treat a double extension as the safe one", () => {
    expect(checkFiles([file("photo.png.exe")], accept, 1000).valid).toHaveLength(0);
  });
});
