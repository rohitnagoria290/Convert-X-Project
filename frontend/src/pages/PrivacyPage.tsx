import { CatalogueGate } from "../components/Layout";
import { Badge, Notice } from "../components/ui";
import { formatBytes } from "../lib/format";
import type { ToolsResponse } from "../lib/types";

const LIMITATIONS = [
  "PDF to Word is best effort. It rebuilds paragraphs from extracted text, so layout, tables, images and scanned pages are not preserved.",
  "PDF to text only reads text that is already in the PDF. Scanned pages need OCR, which ConvertX does not do.",
  "Password-protected PDFs and Word files are rejected rather than guessed at.",
  "Word to PDF needs LibreOffice installed on the server. Where it isn't, the tool says so and stays disabled.",
  "Compressing images and PDFs is lossy. The tool is labelled and the result shows how much size changed.",
  "Animated GIF/WebP files are converted using their first frame only. Image conversion strips camera metadata.",
  "CSV values stay as text unless you opt in to number detection, so IDs with leading zeros are not altered. Spreadsheet formulas are never evaluated or created.",
  "Excel files with formulas that were never calculated in Excel have no stored results; those cells are exported as the formula text and the result tells you.",
];

function Privacy({ catalogue }: { catalogue: ToolsResponse }) {
  const ttl = catalogue.result_ttl_minutes;
  return (
    <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6 lg:px-8">
      <h1 className="text-4xl font-extrabold sm:text-5xl">Privacy &amp; About</h1>
      <p className="mt-3 text-lg text-ink-soft">
        ConvertX is a file converter that does its work on a server you connect to. This page says exactly what that server does with your files.
      </p>

      <h2 className="mt-12 text-2xl font-bold">What happens to a file</h2>
      <ol className="mt-4 list-decimal space-y-2 pl-5 text-ink-soft marker:font-semibold marker:text-accent-700">
        <li>Your browser checks the file's type and size ({formatBytes(catalogue.max_upload_bytes)} per file at most), then uploads it over the connection you used to open this page.</li>
        <li>The server checks that the contents really are the format the file name claims, converts it in a private temporary folder with a random name, and deletes the upload as soon as the conversion ends.</li>
        <li>
          The result is held only so you can download it.{" "}
          {catalogue.delete_after_download ? `It is deleted right after the first download, or after ${ttl} minutes if you never download it.` : `It is deleted after ${ttl} minutes.`}
        </li>
        <li>Download links use a long random token. Anyone holding the link can download until it expires, so don't share it.</li>
      </ol>

      <h2 className="mt-12 text-2xl font-bold">What ConvertX does not do</h2>
      <ul className="mt-4 list-disc space-y-2 pl-5 text-ink-soft marker:text-accent-600">
        <li>No accounts, no conversion history, no analytics, no advertising and no tracking cookies.</li>
        <li>No requests to third-party services. Fonts are served from this site, not from a font CDN.</li>
        <li>File names and file contents are not written to the logs.</li>
      </ul>

      <Notice kind="info" title="Who runs the server matters">
        <p>
          ConvertX can't see who operates the server you are connected to. If you run it yourself, your files never leave your machine or network.
          If someone else hosts it, they control the machine your files pass through, so judge that host the way you would any website you upload files to.
        </p>
      </Notice>

      <h2 className="mt-12 text-2xl font-bold">Limits and honest caveats</h2>
      <ul className="mt-4 list-disc space-y-2 pl-5 text-ink-soft marker:text-accent-600">
        {LIMITATIONS.map((line) => <li key={line}>{line}</li>)}
      </ul>

      <h2 className="mt-12 text-2xl font-bold">Supported conversions</h2>
      <div className="mt-4 overflow-x-auto rounded-(--radius-field) border border-line">
        <table className="w-full min-w-[34rem] text-left text-[0.9375rem]">
          <caption className="sr-only">Every tool on this server, its input and output formats, and its status</caption>
          <thead className="bg-wash text-sm">
            <tr>
              <th scope="col" className="px-4 py-3 font-semibold">Tool</th>
              <th scope="col" className="px-4 py-3 font-semibold">From</th>
              <th scope="col" className="px-4 py-3 font-semibold">To</th>
              <th scope="col" className="px-4 py-3 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {catalogue.tools.map((tool) => (
              <tr key={tool.id}>
                <th scope="row" className="px-4 py-3 font-medium">{tool.name}</th>
                <td className="px-4 py-3 text-ink-soft">{tool.from_format}</td>
                <td className="px-4 py-3 text-ink-soft">{tool.to_format}</td>
                <td className="px-4 py-3">
                  {!tool.available ? <Badge kind="unavailable">Unavailable here</Badge>
                    : tool.badge === "lossy" ? <Badge kind="lossy">Lossy</Badge>
                    : tool.badge === "best-effort" ? <Badge kind="best-effort">Best effort</Badge>
                    : <span className="text-ink-soft">Standard</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function PrivacyPage() {
  return <CatalogueGate>{(catalogue) => <Privacy catalogue={catalogue} />}</CatalogueGate>;
}
