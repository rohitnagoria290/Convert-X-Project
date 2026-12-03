"""Smart File Optimizer: target-size PDF compression and batch image optimisation.

Every number reported comes from actually producing the candidate file, so estimates are real measurements.
"""

from __future__ import annotations

import hashlib
import shutil

from app.core.exceptions import InvalidOption
from app.services.conversion_service import ConversionContext, ConversionOutput
from app.services import pdf_service
from app.utils.file_helpers import human_size, safe_filename

# (dpi_threshold, dpi_target, jpeg_quality), from best quality to smallest. None = lossless only.
LADDER: list[tuple[str, tuple[int, int, int] | None]] = [
    ("lossless", None), ("light", (200, 170, 85)), ("balanced", (170, 150, 75)), ("medium", (150, 120, 65)),
    ("strong", (120, 96, 55)), ("very strong", (100, 80, 45)), ("maximum", (90, 72, 35)), ("extreme", (72, 60, 25)),
]


def _attempt(ctx: ConversionContext, params: tuple[int, int, int] | None, dest) -> int:
    doc = pdf_service.open_pymupdf(ctx.source.path, ctx.settings.max_pdf_pages)
    try:
        with pdf_service._damaged("This PDF could not be compressed. It may be damaged."):
            if params:
                doc.rewrite_images(dpi_threshold=params[0], dpi_target=params[1], quality=params[2])
            doc.save(dest, garbage=4, clean=True, deflate=True, deflate_images=True, deflate_fonts=True)
    finally:
        doc.close()
    return dest.stat().st_size


def duplicate_images(ctx: ConversionContext) -> int:
    doc = pdf_service.open_pymupdf(ctx.source.path, ctx.settings.max_pdf_pages)
    try:
        seen: dict[str, int] = {}
        dup = 0
        for page in doc:
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen:
                    continue
                try:
                    digest = hashlib.md5(doc.extract_image(xref)["image"]).hexdigest()
                except Exception:
                    continue
                if digest in seen.values():  # same bytes under a different object
                    dup += 1
                seen[xref] = digest  # type: ignore[assignment]
        return dup
    finally:
        doc.close()


def compress_to_target(ctx: ConversionContext, target_kb: int) -> ConversionOutput:
    if not 10 <= target_kb <= 500_000:
        raise InvalidOption("Target size must be between 10 KB and 500,000 KB.")
    target = target_kb * 1024
    source = ctx.source
    attempts: list[dict] = []
    best_path, best_size, best_name = None, None, ""
    for name, params in LADDER:
        candidate = ctx.new_output_path(".pdf")
        size = _attempt(ctx, params, candidate)
        attempts.append({"level": name, "size": human_size(size), "bytes": size})
        if best_size is None or size < best_size:
            if best_path:
                best_path.unlink(missing_ok=True)
            best_path, best_size, best_name = candidate, size, name
        else:
            candidate.unlink(missing_ok=True)
        if size <= target:  # the gentlest level that fits = best quality that meets the target
            best_path, best_size, best_name = candidate, size, name
            break
    assert best_path is not None and best_size is not None
    notes: list[str] = []
    met = best_size <= target
    if best_size >= source.size:
        shutil.copyfile(source.path, best_path)
        best_size, best_name = source.size, "unchanged"
        notes.append("This PDF is already well optimised; no smaller version could be made, so it is returned unchanged.")
        met = best_size <= target
    if not met:
        notes.append(f"The closest achievable size is {human_size(best_size)}, above your target of {human_size(target)}. "
                     "Further reduction would need text-only content or splitting the file; image quality is already at its floor.")
    elif best_name not in ("lossless", "unchanged"):
        notes.append("Images were recompressed (lossy). Text and vector graphics are unchanged.")
    dup = duplicate_images(ctx)
    return ConversionOutput(
        path=best_path, filename=safe_filename(source.original_name, ".pdf", "-optimized"), media_type="application/pdf",
        notes=notes,
        stats={"original_size": human_size(source.size), "output_size": human_size(best_size),
               "target_size": human_size(target), "target_met": met, "level_used": best_name,
               "reduction_percent": round((1 - best_size / source.size) * 100, 1),
               "duplicate_images_merged": dup, "attempts": "; ".join(f"{a['level']}: {a['size']}" for a in attempts)},
    )
