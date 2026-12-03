import { CatalogueGate } from "../components/Layout";
import { ToolDirectory } from "../components/ToolDirectory";

export function ToolsPage() {
  return (
    <CatalogueGate>
      {(catalogue) => (
        <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
          <h1 className="text-4xl font-extrabold sm:text-5xl">All tools</h1>
          <p className="mt-3 max-w-2xl text-ink-soft">
            {catalogue.tools.length} tools across images, PDFs, documents and data. Search by name or by format.
          </p>
          <div className="mt-8">
            <ToolDirectory tools={catalogue.tools} />
          </div>
        </div>
      )}
    </CatalogueGate>
  );
}
