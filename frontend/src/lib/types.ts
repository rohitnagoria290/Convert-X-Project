/** Mirrors the backend's response models (backend/app/schemas). */

export type Category = "image" | "pdf" | "document" | "data";
export type Scalar = string | number | boolean;

export interface Choice {
  value: string;
  label: string;
}

export interface OptionSpec {
  name: string;
  label: string;
  type: "select" | "number" | "text" | "checkbox" | "color";
  default?: Scalar | null;
  choices?: Choice[] | null;
  min?: number | null;
  max?: number | null;
  placeholder?: string | null;
  help?: string | null;
  required: boolean;
  visible_when?: Record<string, string[]> | null;
  source?: "xlsx_sheets" | null;
}

export interface ToolSpec {
  id: string;
  name: string;
  description: string;
  categories: Category[];
  from_format: string;
  to_format: string;
  endpoint: string;
  inspect_endpoint?: string | null;
  accept: string[];
  multiple: boolean;
  min_files: number;
  max_files: number;
  options: OptionSpec[];
  fixed_values: Record<string, Scalar>;
  require_one_of: string[];
  output: "file" | "info";
  badge?: "lossy" | "best-effort" | null;
  caution?: string | null;
  keywords: string[];
  popular: boolean;
  available: boolean;
  unavailable_reason?: string | null;
}

export interface ToolsResponse {
  tools: ToolSpec[];
  max_upload_bytes: number;
  result_ttl_minutes: number;
  delete_after_download: boolean;
}

export interface ConversionResult {
  conversion_id: string;
  download_url: string;
  filename: string;
  media_type: string;
  size_bytes: number;
  expires_at: string;
  notes: string[];
  stats: Record<string, string | number | boolean>;
}

export interface PdfInfo {
  file_size: number;
  encrypted: boolean;
  page_count: number | null;
  pdf_version: string | null;
  page_size_points: [number, number] | null;
  page_size_name: string | null;
  has_text_layer: boolean | null;
  title: string | null;
  author: string | null;
  subject: string | null;
  creator: string | null;
  producer: string | null;
  created: string | null;
  modified: string | null;
  notes: string[];
}

export interface WorkbookInfo {
  sheets: { name: string; rows: number | null; columns: number | null }[];
}

/** Option values as held in the form: text for inputs, boolean for checkboxes. */
export type OptionValues = Record<string, string | boolean>;
