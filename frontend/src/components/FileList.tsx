import { ChevronDown, ChevronUp, X } from "lucide-react";
import { extensionOf, formatBytes, formatLabel } from "../lib/format";
import { Ext } from "./ui";

interface FileListProps {
  files: File[];
  reorderable?: boolean;
  disabled?: boolean;
  onRemove: (index: number) => void;
  onMove?: (index: number, direction: -1 | 1) => void;
}

export function FileList({ files, reorderable = false, disabled = false, onRemove, onMove }: FileListProps) {
  return (
    <ul className="divide-y divide-line overflow-hidden rounded-(--radius-field) border border-line bg-paper" aria-label="Selected files">
      {files.map((file, index) => (
        <li key={`${file.name}-${file.size}-${file.lastModified}-${index}`} className="flex items-center gap-3 px-3 py-2.5 sm:px-4">
          {reorderable && <span className="w-5 text-sm tabular-nums text-ink-soft" aria-hidden>{index + 1}</span>}
          <Ext>{formatLabel(extensionOf(file.name)) || "FILE"}</Ext>
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium" title={file.name}>{file.name}</span>
            <span className="block text-sm text-ink-soft">{formatBytes(file.size)}</span>
          </span>
          {reorderable && files.length > 1 && (
            <span className="flex">
              <IconButton label={`Move ${file.name} up`} disabled={disabled || index === 0} onClick={() => onMove?.(index, -1)}>
                <ChevronUp className="size-4" aria-hidden />
              </IconButton>
              <IconButton label={`Move ${file.name} down`} disabled={disabled || index === files.length - 1} onClick={() => onMove?.(index, 1)}>
                <ChevronDown className="size-4" aria-hidden />
              </IconButton>
            </span>
          )}
          <IconButton label={`Remove ${file.name}`} disabled={disabled} onClick={() => onRemove(index)}>
            <X className="size-4" aria-hidden />
          </IconButton>
        </li>
      ))}
    </ul>
  );
}

function IconButton({ label, children, disabled, onClick }: { label: string; children: React.ReactNode; disabled?: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="grid size-9 place-items-center rounded-md text-ink-soft transition-colors hover:bg-wash hover:text-ink disabled:cursor-not-allowed disabled:opacity-35 disabled:hover:bg-transparent"
    >
      {children}
    </button>
  );
}
