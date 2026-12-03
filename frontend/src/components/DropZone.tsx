import { UploadCloud } from "lucide-react";
import { useId, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { formatBytes } from "../lib/format";
import { Ext } from "./ui";

interface DropZoneProps {
  accept: string[];
  multiple?: boolean;
  maxBytes: number;
  disabled?: boolean;
  compact?: boolean;
  title?: string;
  onFiles: (files: File[]) => void;
}

export function DropZone({ accept, multiple = false, maxBytes, disabled = false, compact = false, title, onFiles }: DropZoneProps) {
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const depth = useRef(0);
  const [dragging, setDragging] = useState(false);

  const deliver = (list: FileList | null) => {
    const files = list ? Array.from(list) : [];
    if (files.length > 0) onFiles(multiple ? files : files.slice(0, 1));
  };

  const onChange = (event: ChangeEvent<HTMLInputElement>) => {
    deliver(event.target.files);
    event.target.value = ""; // choosing the same file again must still fire a change
  };
  const onDragEnter = (event: DragEvent) => {
    event.preventDefault();
    if (disabled) return;
    depth.current += 1;
    setDragging(true);
  };
  const onDragLeave = (event: DragEvent) => {
    event.preventDefault();
    depth.current = Math.max(0, depth.current - 1);
    if (depth.current === 0) setDragging(false);
  };
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    depth.current = 0;
    setDragging(false);
    if (!disabled) deliver(event.dataTransfer.files);
  };

  const heading = title ?? (multiple ? "Drop files here" : "Drop a file here");
  return (
    <label
      htmlFor={inputId}
      onDragEnter={onDragEnter}
      onDragOver={(event) => event.preventDefault()}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      className={[
        "group relative flex cursor-pointer flex-col items-center justify-center rounded-(--radius-panel) border-2 border-dashed text-center transition-all",
        "focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-accent-500",
        compact ? "gap-2 px-5 py-7" : "min-h-72 gap-3 px-6 py-10",
        dragging
          ? "scale-[1.01] border-accent-600 bg-accent-50 shadow-(--shadow-lift)"
          : "border-line-strong bg-wash hover:border-accent-500 hover:bg-accent-50/60",
        disabled ? "pointer-events-none opacity-60" : "",
      ].join(" ")}
    >
      <input
        ref={input}
        id={inputId}
        type="file"
        className="sr-only"
        multiple={multiple}
        accept={accept.join(",")}
        disabled={disabled}
        onChange={onChange}
      />
      <span className={`grid place-items-center rounded-full bg-paper text-accent-600 shadow-sm ring-1 ring-line ${compact ? "size-11" : "size-14"}`}>
        <UploadCloud className={compact ? "size-5" : "size-7"} aria-hidden />
      </span>
      <span className="font-display text-xl font-bold">{dragging ? "Release to add" : heading}</span>
      <span className="text-[0.9375rem] text-ink-soft">
        or <span className="font-semibold text-accent-700 underline decoration-accent-200 underline-offset-4 group-hover:decoration-accent-600">choose {multiple ? "files" : "a file"}</span> from your device
      </span>
      <span className="mt-1 flex max-w-md flex-wrap items-center justify-center gap-1.5" aria-label="Accepted file types">
        {accept.slice(0, compact ? 8 : 12).map((ext) => (
          <Ext key={ext} muted>{ext.slice(1).toUpperCase()}</Ext>
        ))}
        {accept.length > (compact ? 8 : 12) && <span className="text-sm text-ink-soft">and more</span>}
      </span>
      <span className="text-sm text-ink-soft">Up to {formatBytes(maxBytes)} per file</span>
    </label>
  );
}
