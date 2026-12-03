import { Menu, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { useApp, useCatalogue } from "../lib/app-context";
import { CATEGORIES } from "../lib/tools";
import { Button, Notice } from "./ui";

export function Logo({ className = "" }: { className?: string }) {
  return (
    <Link to="/" className={`inline-flex items-center gap-2.5 rounded-md ${className}`} aria-label="ConvertX home">
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
        <path d="M6 3h14l6 6v20H6z" fill="var(--color-accent-600)" />
        <path d="M20 3l6 6h-6z" fill="var(--color-accent-200)" />
        <path d="M11 14l10 10M21 14L11 24" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
      </svg>
      <span className="font-display text-xl font-extrabold tracking-tight">ConvertX</span>
    </Link>
  );
}

const NAV = [
  { to: "/", label: "Home", end: true },
  { to: "/ai", label: "AI Workspace", end: false },
  { to: "/tools", label: "All Tools", end: false },
  ...CATEGORIES.map((c) => ({ to: `/category/${c.slug}`, label: c.navLabel, end: false })),
  { to: "/privacy", label: "Privacy & About", end: false },
];

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-2.5 py-2 text-[0.9375rem] font-medium transition-colors ${
    isActive ? "text-accent-700 underline decoration-2 underline-offset-8" : "text-ink-soft hover:text-ink"
  }`;

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-paper/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <Logo />
        <nav aria-label="Main" className="hidden items-center gap-0.5 lg:flex">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} className={navClass}>{item.label}</NavLink>
          ))}
        </nav>
        <button
          type="button"
          className="grid size-11 place-items-center rounded-md text-ink hover:bg-wash lg:hidden"
          aria-expanded={open}
          aria-controls="mobile-nav"
          aria-label={open ? "Close menu" : "Open menu"}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? <X className="size-6" aria-hidden /> : <Menu className="size-6" aria-hidden />}
        </button>
      </div>
      {open && (
        <nav id="mobile-nav" aria-label="Main" className="border-t border-line bg-paper px-4 py-2 lg:hidden">
          <ul className="flex flex-col">
            {NAV.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} end={item.end} className={({ isActive }) => `${navClass({ isActive })} block py-3`}>{item.label}</NavLink>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </header>
  );
}

const SUPPORTED_LIMITS = [
  "Scanned PDFs need OCR: use the AI Workspace if Tesseract is installed on the server.",
  "PDF to Word copies text only. Layout, tables and images are not kept.",
  "Password-protected PDFs and Office files aren't supported.",
  "Text, CSV and JSON files must be UTF-8.",
  "Word to PDF needs LibreOffice installed on the server.",
];

export function SiteFooter() {
  const catalogue = useCatalogue();
  const formats = (id: string) =>
    [...new Set((catalogue?.tools ?? []).filter((t) => t.categories[0] === id).flatMap((t) => t.accept))]
      .sort()
      .map((ext) => ext.slice(1).toUpperCase())
      .join(", ");

  return (
    <footer className="mt-24 border-t border-line bg-wash">
      <div className="mx-auto grid max-w-6xl gap-10 px-4 py-12 sm:px-6 md:grid-cols-[1.2fr_1fr_1fr] lg:px-8">
        <div className="space-y-3">
          <Logo />
          <p className="max-w-xs text-sm text-ink-soft">
            Convert images, PDFs, documents and data without an account. Files are deleted after you download them.
          </p>
        </div>
        <div>
          <h2 className="font-display text-base font-bold">Supported formats</h2>
          <dl className="mt-3 space-y-2 text-sm">
            {CATEGORIES.map((category) => (
              <div key={category.id}>
                <dt className="inline font-semibold">{category.title}: </dt>
                <dd className="inline text-ink-soft">{formats(category.id) || "…"}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div>
          <h2 className="font-display text-base font-bold">Good to know</h2>
          <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-ink-soft">
            {SUPPORTED_LIMITS.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
      </div>
    </footer>
  );
}

/** Wraps pages that need the tool catalogue and shows loading and "server unreachable" states for them. */
export function CatalogueGate({ children }: { children: (tools: NonNullable<ReturnType<typeof useCatalogue>>) => ReactNode }) {
  const { catalogue, reload } = useApp();
  if (catalogue.status === "ready") return <>{children(catalogue.data)}</>;

  if (catalogue.status === "loading") {
    return (
      <div className="mx-auto max-w-6xl px-4 py-24 text-center text-ink-soft sm:px-6 lg:px-8" role="status">
        Connecting to the ConvertX server…
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-2xl px-4 py-20 sm:px-6">
      <Notice kind="error" title="ConvertX can't reach its server">
        <p>{catalogue.message}</p>
        <p className="mt-2">If you're running it locally, start the backend with <code className="rounded bg-paper px-1.5 py-0.5 text-sm">uvicorn app.main:app</code> from the <code className="rounded bg-paper px-1.5 py-0.5 text-sm">backend</code> folder.</p>
      </Notice>
      <Button className="mt-5" onClick={reload}>Try again</Button>
    </div>
  );
}

export function PageShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-accent-600 focus:px-4 focus:py-2 focus:text-white">
        Skip to content
      </a>
      <SiteHeader />
      <main id="main" className="flex-1">{children}</main>
      <SiteFooter />
    </div>
  );
}
