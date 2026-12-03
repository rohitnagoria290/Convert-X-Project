import { Link } from "react-router-dom";
import { buttonClasses } from "../components/ui";

export function NotFound({ what = "page" }: { what?: "page" | "tool" | "category" }) {
  return (
    <div className="mx-auto max-w-2xl px-4 py-24 text-center sm:px-6">
      <p className="font-display text-sm font-bold text-accent-700">404</p>
      <h1 className="mt-2 text-4xl font-extrabold">That {what} doesn't exist</h1>
      <p className="mt-3 text-ink-soft">The address may be mistyped, or the tool may have been renamed.</p>
      <div className="mt-8 flex justify-center gap-3">
        <Link to="/tools" className={buttonClasses("primary")}>Browse all tools</Link>
        <Link to="/" className={buttonClasses("secondary")}>Home</Link>
      </div>
    </div>
  );
}
