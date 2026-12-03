import { Search } from "lucide-react";
import { useId, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CATEGORIES, searchTools, toolsInCategory } from "../lib/tools";
import type { Category, ToolSpec } from "../lib/types";
import { Badge, Button, FormatFlow } from "./ui";

export function ToolRow({ tool }: { tool: ToolSpec }) {
  return (
    <li>
      <Link
        to={`/tool/${tool.id}`}
        className="group grid gap-x-8 gap-y-2 px-1 py-4 transition-colors hover:bg-accent-50/70 sm:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] sm:px-4 sm:py-5"
      >
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-display text-lg font-bold group-hover:text-accent-700">{tool.name}</span>
            {tool.badge === "lossy" && <Badge kind="lossy">Lossy</Badge>}
            {tool.badge === "best-effort" && <Badge kind="best-effort">Best effort</Badge>}
            {!tool.available && <Badge kind="unavailable">Not available on this server</Badge>}
          </span>
          <span className="mt-0.5 block text-[0.9375rem] text-ink-soft">{tool.description}</span>
        </span>
        <span className="sm:self-center sm:justify-self-end">
          <FormatFlow from={tool.from_format} to={tool.to_format} />
        </span>
      </Link>
    </li>
  );
}

interface ToolDirectoryProps {
  tools: ToolSpec[];
  /** Show the category filter. Off on category pages, which are already filtered. */
  filterable?: boolean;
}

export function ToolDirectory({ tools, filterable = true }: ToolDirectoryProps) {
  const searchId = useId();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<Category | "all">("all");

  const visible = useMemo(() => {
    const inCategory = category === "all" ? tools : toolsInCategory(tools, category);
    return searchTools(inCategory, query);
  }, [tools, query, category]);

  const clear = () => {
    setQuery("");
    setCategory("all");
  };

  return (
    <div>
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="relative w-full lg:max-w-md">
          <label htmlFor={searchId} className="mb-1.5 block text-sm font-semibold">Search tools</label>
          <Search className="pointer-events-none absolute bottom-3 left-3 size-5 text-ink-soft" aria-hidden />
          <input
            id={searchId}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Try pdf, csv, jpg, merge…"
            autoComplete="off"
            className="h-11 w-full rounded-(--radius-field) border border-line-strong bg-paper pr-3 pl-10 text-[0.9375rem] hover:border-accent-500"
          />
        </div>
        {filterable && (
          <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by category">
            {[{ id: "all" as const, title: "All" }, ...CATEGORIES].map((entry) => (
              <button
                key={entry.id}
                type="button"
                aria-pressed={category === entry.id}
                onClick={() => setCategory(entry.id)}
                className={`h-9 rounded-full border px-4 text-sm font-semibold transition-colors ${
                  category === entry.id
                    ? "border-accent-600 bg-accent-600 text-white"
                    : "border-line-strong bg-paper text-ink-soft hover:border-accent-500 hover:text-accent-700"
                }`}
              >
                {entry.title}
              </button>
            ))}
          </div>
        )}
      </div>

      <p className="mt-4 text-sm text-ink-soft" role="status" aria-live="polite">
        {visible.length === tools.length ? `${tools.length} tools` : `${visible.length} of ${tools.length} tools`}
      </p>

      {visible.length > 0 ? (
        <ul className="mt-2 divide-y divide-line border-y border-line">
          {visible.map((tool) => <ToolRow key={tool.id} tool={tool} />)}
        </ul>
      ) : (
        <div className="mt-2 rounded-(--radius-panel) border border-dashed border-line-strong bg-wash px-6 py-10 text-center">
          <p className="font-display text-xl font-bold">No tool matches “{query}”</p>
          <p className="mt-1 text-ink-soft">Search by a file type such as pdf or csv, or by what you want to do, such as merge or compress.</p>
          <Button variant="secondary" size="sm" className="mt-4" onClick={clear}>Show all tools</Button>
        </div>
      )}
    </div>
  );
}
