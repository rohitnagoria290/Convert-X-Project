import { extensionOf, formatBytes } from "./format";

export interface FileProblem {
  file: File;
  message: string;
}

/** Check files in the browser before anything is uploaded. The server still re-validates everything. */
export function checkFiles(files: File[], accept: string[], maxBytes: number): { valid: File[]; problems: FileProblem[] } {
  const valid: File[] = [];
  const problems: FileProblem[] = [];
  for (const file of files) {
    const ext = extensionOf(file.name);
    if (!accept.includes(ext)) {
      problems.push({
        file,
        message: ext
          ? `${ext} files aren't accepted here. Accepted: ${accept.join(", ")}.`
          : `It has no file extension. Accepted: ${accept.join(", ")}.`,
      });
    } else if (file.size === 0) {
      problems.push({ file, message: "The file is empty." });
    } else if (file.size > maxBytes) {
      problems.push({ file, message: `It is ${formatBytes(file.size)}, and the limit is ${formatBytes(maxBytes)}.` });
    } else {
      valid.push(file);
    }
  }
  return { valid, problems };
}
