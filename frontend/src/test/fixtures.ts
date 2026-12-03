import type { ToolSpec, ToolsResponse } from "../lib/types";

export const jsonTool: ToolSpec = {
  id: "json-format",
  name: "JSON Formatter",
  description: "Pretty-print or minify JSON.",
  categories: ["data"],
  from_format: "JSON",
  to_format: "JSON",
  endpoint: "/api/convert/json-format",
  inspect_endpoint: null,
  accept: [".json"],
  multiple: false,
  min_files: 1,
  max_files: 1,
  options: [],
  fixed_values: {},
  require_one_of: [],
  output: "file",
  badge: null,
  caution: null,
  keywords: ["format", "validate"],
  popular: false,
  available: true,
  unavailable_reason: null,
};

export const mergeTool: ToolSpec = {
  ...jsonTool,
  id: "pdf-merge",
  name: "Merge PDFs",
  description: "Combine several PDFs into one.",
  categories: ["pdf"],
  from_format: "PDF",
  to_format: "PDF",
  endpoint: "/api/convert/pdf-merge",
  accept: [".pdf"],
  multiple: true,
  min_files: 2,
  max_files: 20,
  keywords: ["combine"],
};

export const catalogue: ToolsResponse = {
  tools: [jsonTool, mergeTool],
  max_upload_bytes: 1024 * 1024,
  result_ttl_minutes: 15,
  delete_after_download: true,
};

export const conversionResult = {
  conversion_id: "abc",
  download_url: "/api/download/abc",
  filename: "data-formatted.json",
  media_type: "application/json",
  size_bytes: 18,
  expires_at: "2030-01-01T00:00:00Z",
  notes: [],
  stats: {},
};
