/** A small local-only history. It never leaves this browser and holds file names, not file contents. */
export interface HistoryItem { id: string; at: number; tool: string; filename: string; note?: string }
const KEY = "convertx-ai-history";
const MAX = 40;

export function readHistory(): HistoryItem[] {
  try {
    const raw = localStorage.getItem(KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(parsed) ? (parsed as HistoryItem[]).filter((i) => i && typeof i.filename === "string") : [];
  } catch {
    return [];
  }
}

export function addHistory(item: Omit<HistoryItem, "id" | "at">): void {
  try {
    const next = [{ ...item, id: crypto.randomUUID?.() ?? String(Date.now()), at: Date.now() }, ...readHistory()].slice(0, MAX);
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* storage can be unavailable (private mode); history is a convenience only */
  }
}

export function clearHistory(): void {
  try { localStorage.removeItem(KEY); } catch { /* ignore */ }
}
