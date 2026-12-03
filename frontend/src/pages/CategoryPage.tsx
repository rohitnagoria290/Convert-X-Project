import { useParams } from "react-router-dom";
import { CatalogueGate } from "../components/Layout";
import { ToolDirectory } from "../components/ToolDirectory";
import { categoryBySlug, toolsInCategory } from "../lib/tools";
import { NotFound } from "./NotFound";

export function CategoryPage() {
  const { slug } = useParams();
  const category = categoryBySlug(slug);
  if (!category) return <NotFound what="category" />;
  return (
    <CatalogueGate>
      {(catalogue) => (
        <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:px-8">
          <h1 className="text-4xl font-extrabold sm:text-5xl">{category.navLabel}</h1>
          <p className="mt-3 max-w-2xl text-ink-soft">{category.blurb}</p>
          <div className="mt-8">
            <ToolDirectory tools={toolsInCategory(catalogue.tools, category.id)} filterable={false} />
          </div>
        </div>
      )}
    </CatalogueGate>
  );
}
