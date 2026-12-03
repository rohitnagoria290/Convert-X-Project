import { extensionOf } from "./format";
import type { Category, ToolSpec } from "./types";

export interface CategoryMeta {
  id: Category;
  slug: string;
  navLabel: string;
  title: string;
  blurb: string;
}

export const CATEGORIES: CategoryMeta[] = [
  { id: "image", slug: "images", navLabel: "Image Tools", title: "Images", blurb: "Convert between PNG, JPG, WebP and BMP, resize, compress, or turn pictures into a PDF." },
  { id: "pdf", slug: "pdf", navLabel: "PDF Tools", title: "PDFs", blurb: "Merge, split, extract pages, compress, inspect, or turn pages into images." },
  { id: "document", slug: "documents", navLabel: "Document Tools", title: "Documents", blurb: "Word to PDF, text to PDF, and pull text out of PDFs." },
  { id: "data", slug: "data", navLabel: "Data Tools", title: "Data", blurb: "CSV, Excel and JSON conversions that keep your values and column names intact." },
];

export const categoryBySlug = (slug: string | undefined) => CATEGORIES.find((c) => c.slug === slug);
export const categoryById = (id: Category) => CATEGORIES.find((c) => c.id === id) as CategoryMeta;

export const toolsInCategory = (tools: ToolSpec[], id: Category) => tools.filter((tool) => tool.categories.includes(id));
export const primaryCategory = (tool: ToolSpec) => categoryById(tool.categories[0] as Category);

/** Case-insensitive match against name, description, formats and keywords. Every word must match. */
export function searchTools(tools: ToolSpec[], query: string): ToolSpec[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return tools;
  return tools.filter((tool) => {
    const haystack = [tool.name, tool.description, tool.from_format, tool.to_format, ...tool.keywords, ...tool.accept]
      .join(" ")
      .toLowerCase();
    return words.every((word) => haystack.includes(word.replace(/^\./, "")));
  });
}

/** Tools that can take all of these files at once. */
export function toolsForFiles(tools: ToolSpec[], files: File[]): ToolSpec[] {
  if (files.length === 0) return [];
  return tools.filter(
    (tool) =>
      (tool.multiple || files.length === 1) &&
      files.length <= tool.max_files &&
      files.every((file) => tool.accept.includes(extensionOf(file.name))),
  );
}

export const allAcceptedExtensions = (tools: ToolSpec[]): string[] =>
  [...new Set(tools.flatMap((tool) => tool.accept))].sort();
