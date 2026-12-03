import { FileText, Files, Image as ImageIcon, ShieldCheck, Table2, UserRoundX, Trash2, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { DropZone } from "../components/DropZone";
import { FileList } from "../components/FileList";
import { CatalogueGate } from "../components/Layout";
import { ToolDirectory } from "../components/ToolDirectory";
import { Badge, Button, FormatFlow, Notice, SectionHeading } from "../components/ui";
import { useApp } from "../lib/app-context";
import { availablePopular, toolHref } from "../lib/popular";
import { allAcceptedExtensions, CATEGORIES, toolsForFiles, toolsInCategory } from "../lib/tools";
import type { Category, ToolsResponse } from "../lib/types";
import { checkFiles, type FileProblem } from "../lib/validation";

const CATEGORY_ICON: Record<Category, LucideIcon> = { image: ImageIcon, pdf: Files, document: FileText, data: Table2 };

export function HomePage() {
  return <CatalogueGate>{(catalogue) => <Home catalogue={catalogue} />}</CatalogueGate>;
}

function Home({ catalogue }: { catalogue: ToolsResponse }) {
  const popular = availablePopular(catalogue.tools);
  const ttl = catalogue.result_ttl_minutes;

  return (
    <>
      <section className="mx-auto max-w-6xl px-4 pt-12 pb-20 sm:px-6 lg:px-8 lg:pt-20">
        <div className="grid items-center gap-12 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
          <div className="hero-in">
            <h1 className="text-[clamp(2.75rem,6.5vw,4.9rem)] leading-[0.96] font-extrabold tracking-[-0.035em]">
              Every file. The right format.
            </h1>
            <p className="mt-6 max-w-xl text-lg text-ink-soft">
              Pick a tool, drop in your file, choose what you want out, and download the result. There's no account to
              create and no watermark added.
            </p>
            <ul className="mt-8 space-y-3 text-[0.9375rem]">
              <Fact icon={Trash2}>Files are deleted after you download them, or after {ttl} minutes.</Fact>
              <Fact icon={UserRoundX}>No sign-up, no analytics, nothing sent to other services.</Fact>
              <Fact icon={ShieldCheck}>Every file is checked for type, size and content before it's processed.</Fact>
            </ul>
          </div>
          <div className="hero-in [animation-delay:120ms]">
            <HomeDropzone catalogue={catalogue} />
          </div>
        </div>
      </section>

      <section aria-label="ConvertX AI" className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <Link to="/ai" className="block rounded-(--radius-panel) border border-accent-200 bg-accent-50 p-5 transition hover:shadow-(--shadow-lift)">
          <p className="font-display text-xl font-bold">New: ConvertX AI Workspace</p>
          <p className="mt-1 text-ink-soft">Chat with your files, OCR, translate, redact personal data, shrink PDFs to a target size, and run multi-step workflows. Local-first: cloud AI only with your consent.</p>
        </Link>
      </section>

      {popular.length > 0 && (
        <section aria-labelledby="popular-heading" className="mx-auto max-w-6xl px-4 pb-20 sm:px-6 lg:px-8">
          <SectionHeading id="popular-heading" title="Popular conversions" />
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {popular.map((entry) => (
              <li key={`${entry.toolId}-${entry.from}-${entry.to}`}>
                <Link
                  to={toolHref(entry.toolId, entry.preset)}
                  className="flex h-full items-center rounded-(--radius-field) border border-line px-4 py-4 transition-colors hover:border-accent-500 hover:bg-accent-50/60"
                >
                  <FormatFlow from={entry.from} to={entry.to} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section id="tools" aria-labelledby="tools-heading" className="mx-auto max-w-6xl scroll-mt-24 px-4 pb-20 sm:px-6 lg:px-8">
        <SectionHeading id="tools-heading" title="All tools">Search by file type or by what you want to do.</SectionHeading>
        <ToolDirectory tools={catalogue.tools} />
      </section>

      <section aria-labelledby="categories-heading" className="mx-auto max-w-6xl px-4 pb-20 sm:px-6 lg:px-8">
        <SectionHeading id="categories-heading" title="Browse by kind of file" />
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {CATEGORIES.map((category) => {
            const Icon = CATEGORY_ICON[category.id];
            const inCategory = toolsInCategory(catalogue.tools, category.id);
            return (
              <li key={category.id}>
                <Link
                  to={`/category/${category.slug}`}
                  className="group flex h-full flex-col rounded-(--radius-panel) border border-line p-5 transition-colors hover:border-accent-500 hover:bg-accent-50/50"
                >
                  <span className="grid size-11 place-items-center rounded-xl bg-accent-100 text-accent-700">
                    <Icon className="size-6" aria-hidden />
                  </span>
                  <span className="mt-4 font-display text-xl font-bold group-hover:text-accent-700">{category.title}</span>
                  <span className="mt-1 text-[0.9375rem] text-ink-soft">{category.blurb}</span>
                  <span className="mt-auto pt-4 text-sm font-semibold text-accent-700">
                    {inCategory.length} {inCategory.length === 1 ? "tool" : "tools"}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby="how-heading" className="mx-auto max-w-6xl px-4 pb-20 sm:px-6 lg:px-8">
        <SectionHeading id="how-heading" title="How it works" />
        <ol className="grid gap-8 md:grid-cols-3">
          {[
            ["Pick a tool", "Search the list, or drop a file on this page and ConvertX shows the tools that accept it."],
            ["Add your file and choose the output", "Set the format and options. The file's type and size are checked in your browser before anything is uploaded."],
            ["Download the result", `You see a preview when one makes sense. The server's copy is deleted once you've downloaded it.`],
          ].map(([title, text], index) => (
            <li key={title} className="relative border-t-2 border-accent-600 pt-5">
              <span className="font-display text-sm font-bold text-accent-700">Step {index + 1}</span>
              <h3 className="mt-1 text-xl font-bold">{title}</h3>
              <p className="mt-2 text-ink-soft">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="privacy-heading" className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="grid gap-10 rounded-(--radius-panel) bg-wash p-6 sm:p-10 lg:grid-cols-[1fr_1.2fr]">
          <div>
            <h2 id="privacy-heading" className="text-3xl font-bold sm:text-4xl">What happens to your files</h2>
            <p className="mt-3 text-ink-soft">
              Conversions run on the ConvertX server you're connected to. Nothing is kept longer than it needs to be,
              and nothing is passed to anyone else.
            </p>
            <Link to="/privacy" className="mt-5 inline-block font-semibold text-accent-700 underline decoration-accent-200 underline-offset-4 hover:decoration-accent-600">
              Read the full privacy notes
            </Link>
          </div>
          <ul className="space-y-3 text-[0.9375rem]">
            {[
              "The file you upload is deleted the moment its conversion ends.",
              `The result is deleted after you download it, or after ${ttl} minutes if you don't.`,
              "File names and contents are never logged, and nothing is sent to outside services.",
              "Photos lose their camera metadata (EXIF, including location) when converted.",
              "There is no account, so there is no history of what you converted.",
            ].map((text) => (
              <li key={text} className="flex gap-3">
                <ShieldCheck className="mt-0.5 size-5 shrink-0 text-accent-600" aria-hidden />
                <span>{text}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </>
  );
}

function Fact({ icon: Icon, children }: { icon: LucideIcon; children: React.ReactNode }) {
  return (
    <li className="flex items-start gap-3">
      <Icon className="mt-0.5 size-5 shrink-0 text-accent-600" aria-hidden />
      <span>{children}</span>
    </li>
  );
}

/** The home page drop zone does real work: it lists the tools that accept what you dropped. */
function HomeDropzone({ catalogue }: { catalogue: ToolsResponse }) {
  const { stashFiles } = useApp();
  const [files, setFiles] = useState<File[]>([]);
  const [problems, setProblems] = useState<FileProblem[]>([]);
  const accept = allAcceptedExtensions(catalogue.tools);

  const onFiles = (incoming: File[]) => {
    const { valid, problems: found } = checkFiles(incoming, accept, catalogue.max_upload_bytes);
    setProblems(found);
    if (valid.length > 0) setFiles(valid);
  };

  if (files.length === 0) {
    return (
      <div>
        <DropZone accept={accept} multiple maxBytes={catalogue.max_upload_bytes} onFiles={onFiles} />
        {problems.length > 0 && <Problems problems={problems} />}
      </div>
    );
  }

  const matches = toolsForFiles(catalogue.tools, files);
  return (
    <div className="rounded-(--radius-panel) border border-line bg-paper p-5 shadow-(--shadow-lift) sm:p-6">
      <h2 className="text-2xl font-bold">
        {files.length === 1 ? "What do you want to do with this file?" : `What do you want to do with these ${files.length} files?`}
      </h2>
      <div className="mt-4">
        <FileList files={files} onRemove={(index) => setFiles((current) => current.filter((_, i) => i !== index))} />
      </div>
      {problems.length > 0 && <div className="mt-3"><Problems problems={problems} /></div>}

      {matches.length > 0 ? (
        <ul className="mt-4 divide-y divide-line border-y border-line" aria-label="Tools that accept your files">
          {matches.map((tool) => (
            <li key={tool.id}>
              <Link
                to={`/tool/${tool.id}`}
                onClick={() => stashFiles(files)}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-1 py-3 hover:bg-accent-50/70 sm:px-3"
              >
                <span className="min-w-0">
                  <span className="font-semibold">{tool.name}</span>
                  {tool.badge && <span className="ml-2 align-middle"><Badge kind={tool.badge}>{tool.badge === "lossy" ? "Lossy" : "Best effort"}</Badge></span>}
                  <span className="block text-sm text-ink-soft">{tool.description}</span>
                </span>
                <FormatFlow from={tool.from_format} to={tool.to_format} />
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="mt-4">
          <Notice kind="warn" title="No tool takes these files together">
            Try one file type at a time, or use the tool list below to see what each tool accepts.
          </Notice>
        </div>
      )}
      <div className="mt-4">
        <Button variant="ghost" size="sm" onClick={() => { setFiles([]); setProblems([]); }}>Choose different files</Button>
      </div>
      {matches.length > 0 && (
        <p className="sr-only" role="status">{matches.length} tools can use your files.</p>
      )}
    </div>
  );
}

function Problems({ problems }: { problems: FileProblem[] }) {
  return (
    <div className="mt-3">
      <Notice kind="error" title={problems.length === 1 ? "That file can't be used" : "Some files can't be used"} role="alert">
        <ul className="space-y-1">
          {problems.map((problem, index) => (
            <li key={`${problem.file.name}-${index}`}><strong className="font-semibold">{problem.file.name}</strong>: {problem.message}</li>
          ))}
        </ul>
      </Notice>
    </div>
  );
}
