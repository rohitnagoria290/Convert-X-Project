export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
}

export function extensionOf(filename: string): string {
  const name = filename.replace(/\\/g, "/").split("/").pop() ?? "";
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
}

export function formatLabel(ext: string): string {
  return ext.replace(/^\./, "").toUpperCase();
}

/** Split strings like "PNG · JPG · WEBP" into individual format names. */
export function splitFormats(value: string): string[] {
  return value.split("·").map((part) => part.trim()).filter(Boolean);
}
