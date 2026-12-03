import type { ToolSpec } from "./types";

export interface PopularConversion {
  from: string;
  to: string;
  toolId: string;
  /** Option values to preselect on the tool page, e.g. { target_format: "jpg" }. */
  preset?: Record<string, string>;
}

const CANDIDATES: PopularConversion[] = [
  { from: "PNG", to: "JPG", toolId: "image-convert", preset: { target_format: "jpg" } },
  { from: "JPG", to: "PNG", toolId: "image-convert", preset: { target_format: "png" } },
  { from: "PNG", to: "WEBP", toolId: "image-convert", preset: { target_format: "webp" } },
  { from: "Images", to: "PDF", toolId: "image-to-pdf" },
  { from: "PDF", to: "Images", toolId: "pdf-to-images" },
  { from: "PDF", to: "Text", toolId: "pdf-to-text" },
  { from: "Word", to: "PDF", toolId: "docx-to-pdf" },
  { from: "CSV", to: "Excel", toolId: "csv-to-xlsx" },
  { from: "Excel", to: "CSV", toolId: "xlsx-to-csv" },
  { from: "JSON", to: "CSV", toolId: "json-to-csv" },
];

/** Only conversions whose tool really exists and can run on this server are shown. */
export function availablePopular(tools: ToolSpec[]): PopularConversion[] {
  return CANDIDATES.filter((entry) => {
    const tool = tools.find((t) => t.id === entry.toolId);
    if (!tool || !tool.available) return false;
    return Object.entries(entry.preset ?? {}).every(([name, value]) =>
      tool.options.some((o) => o.name === name && o.choices?.some((c) => c.value === value)),
    );
  });
}

export function toolHref(toolId: string, preset?: Record<string, string>): string {
  const query = preset ? `?${new URLSearchParams(preset).toString()}` : "";
  return `/tool/${toolId}${query}`;
}
