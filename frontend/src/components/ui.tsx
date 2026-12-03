import { AlertTriangle, CheckCircle2, Info, Loader2, XCircle } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { splitFormats } from "../lib/format";

/* ---------- Buttons ---------- */

type Variant = "primary" | "secondary" | "ghost";
type Size = "md" | "sm";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent-600 text-white hover:bg-accent-700 active:bg-accent-800",
  secondary: "bg-paper text-ink border border-line-strong hover:border-accent-500 hover:text-accent-700",
  ghost: "text-ink-soft hover:bg-wash hover:text-ink",
};
const SIZES: Record<Size, string> = {
  md: "h-11 px-5 text-[0.9375rem]",
  sm: "h-9 px-3.5 text-sm",
};

/** Class string so links can look like buttons without nesting interactive elements. */
export const buttonClasses = (variant: Variant = "primary", size: Size = "md") =>
  `inline-flex items-center justify-center gap-2 rounded-(--radius-field) font-semibold whitespace-nowrap transition-colors ` +
  `disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 ${VARIANTS[variant]} ${SIZES[size]}`;

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
}

export function Button({ variant = "primary", size = "md", loading = false, children, disabled, className = "", ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`${buttonClasses(variant, size)} ${className}`}
    >
      {loading && <Loader2 className="spin size-4" aria-hidden />}
      {children}
    </button>
  );
}

/* ---------- Format tokens: every format name is drawn as a small file with a folded corner ---------- */

export function Ext({ children, large = false, muted = false }: { children: ReactNode; large?: boolean; muted?: boolean }) {
  return <span className={`ext${large ? " ext-lg" : ""}${muted ? " ext-muted" : ""}`}>{children}</span>;
}

export function Arrow({ className = "" }: { className?: string }) {
  return (
    <svg className={`h-2.5 w-7 shrink-0 text-accent-500 ${className}`} viewBox="0 0 28 10" fill="none" aria-hidden>
      <path d="M1 5h24M21 1l4 4-4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** "PNG · JPG" → "PDF" drawn as tokens joined by an arrow. */
export function FormatFlow({ from, to, large = false }: { from: string; to: string; large?: boolean }) {
  const sources = splitFormats(from);
  const targets = splitFormats(to);
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
      <span className="inline-flex flex-wrap items-center gap-1.5">
        {sources.map((format) => (
          <Ext key={format} muted large={large}>{format}</Ext>
        ))}
      </span>
      <Arrow className={large ? "w-10" : ""} />
      <span className="sr-only">to</span>
      <span className="inline-flex flex-wrap items-center gap-1.5">
        {targets.map((format) => (
          <Ext key={format} large={large}>{format}</Ext>
        ))}
      </span>
    </span>
  );
}

/* ---------- Badges & notices ---------- */

export function Badge({ kind, children }: { kind: "lossy" | "best-effort" | "unavailable"; children: ReactNode }) {
  const style =
    kind === "unavailable" ? "bg-danger-bg text-danger" : "bg-warn-bg text-warn";
  return <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${style}`}>{children}</span>;
}

type NoticeKind = "info" | "warn" | "error" | "success";
const NOTICE_STYLE: Record<NoticeKind, { box: string; icon: ReactNode }> = {
  info: { box: "bg-accent-50 text-ink border-accent-100", icon: <Info className="size-5 text-accent-700" aria-hidden /> },
  warn: { box: "bg-warn-bg text-ink border-[#f1d9a8]", icon: <AlertTriangle className="size-5 text-warn" aria-hidden /> },
  error: { box: "bg-danger-bg text-ink border-[#f3c3bf]", icon: <XCircle className="size-5 text-danger" aria-hidden /> },
  success: { box: "bg-ok-bg text-ink border-[#bfe3cf]", icon: <CheckCircle2 className="size-5 text-ok" aria-hidden /> },
};

export function Notice({ kind = "info", title, children, role }: { kind?: NoticeKind; title?: string; children?: ReactNode; role?: "alert" | "status" }) {
  const style = NOTICE_STYLE[kind];
  return (
    <div role={role ?? (kind === "error" ? "alert" : undefined)} className={`flex gap-3 rounded-(--radius-field) border px-4 py-3 text-[0.9375rem] ${style.box}`}>
      <span className="mt-0.5 shrink-0">{style.icon}</span>
      <div className="min-w-0 space-y-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="text-ink-soft [&_strong]:text-ink">{children}</div>}
      </div>
    </div>
  );
}

export function Spinner({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-ink-soft">
      <Loader2 className="spin size-5 text-accent-600" aria-hidden />
      <span>{label}</span>
    </span>
  );
}

/** Small structural heading used above sections inside a page. */
export function SectionHeading({ id, title, children }: { id?: string; title: string; children?: ReactNode }) {
  return (
    <div className="mb-6 max-w-2xl">
      <h2 id={id} className="text-3xl font-bold leading-tight sm:text-4xl">{title}</h2>
      {children && <p className="mt-2 text-ink-soft">{children}</p>}
    </div>
  );
}
