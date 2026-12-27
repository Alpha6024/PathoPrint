"""Core PDF analysis, asset extraction, and branding engine.

Strictly preserves medical report content:
- Zero OCR or text regeneration
- Zero modification of values, ranges, barcodes, QR codes, graphs, or signatures
- Exact original page count and ordering
- True PDF layering (watermark behind report content, crisp vector header on top)
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Optional

from PIL import Image, ImageChops
import pymupdf

import config

logger = logging.getLogger("vision_branding")


# ---------------------------------------------------------------------------
# Custom exceptions for clear, per-file error reporting
# ---------------------------------------------------------------------------
class BrandingError(Exception):
    """Base error for PDF branding failures."""


class TemplateError(BrandingError):
    """Raised when the Vision template PDF is missing or invalid."""


class EncryptedPDFError(BrandingError):
    """Raised when an input PDF is password-protected."""


class CorruptedPDFError(BrandingError):
    """Raised when an input PDF cannot be opened or has no valid pages."""


class UnsupportedPageSizeError(BrandingError):
    """Raised when a page has invalid or unsupported dimensions."""


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TemplateAssets:
    """Prepared branding assets and geometry extracted from lab_template.pdf."""

    template_path: Path
    template_size: tuple[float, float]
    header_clip: pymupdf.Rect
    watermark_rect: pymupdf.Rect
    header_pdf: Path
    watermark_png: Path
    footer_clip: Optional[pymupdf.Rect]
    footer_pdf: Optional[Path]
    watermark_png_bytes: bytes  # Opacity-adjusted PNG bytes cached in memory


@dataclass
class ProcessResult:
    """Summary of processing a single report PDF."""

    input_path: Path
    output_path: Optional[Path] = None
    pages: int = 0
    shifted_pages: int = 0
    multiply_pages: int = 0
    status: str = "pending"  # "ok" | "failed"
    error: Optional[str] = None
    elapsed_sec: float = 0.0


# ---------------------------------------------------------------------------
# Directory & metadata helpers
# ---------------------------------------------------------------------------
def ensure_directories() -> None:
    """Create required project directories if they do not exist."""
    for folder in (
        config.INPUT_DIR,
        config.OUTPUT_DIR,
        config.TEMPLATE_DIR,
        config.ASSETS_DIR,
        config.LOGS_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def _template_fingerprint(template_path: Path) -> dict:
    stat = template_path.stat()
    return {
        "name": template_path.name,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "dpi": config.ASSET_RENDER_DPI,
        "white_threshold": config.WATERMARK_WHITE_THRESHOLD,
        "feather_range": config.WATERMARK_FEATHER_RANGE,
        "header_scan_max": config.HEADER_REGION_MAX_SCAN_PT,
        "watermark_start": config.WATERMARK_REGION_START_PT,
        "footer_start": config.FOOTER_REGION_START_PT,
    }


def _non_white_bbox_px(
    rgb_img: Image.Image,
    threshold: int = config.WATERMARK_WHITE_THRESHOLD,
) -> Optional[tuple[int, int, int, int]]:
    """Return tight (left, top, right, bottom) box of pixels darker than threshold."""
    r, g, b = rgb_img.split()
    min_ch = ImageChops.darker(ImageChops.darker(r, g), b)
    mask = min_ch.point(lambda p: 255 if p < threshold else 0)
    return mask.getbbox()


def _rgb_white_to_rgba(
    rgb_img: Image.Image,
    white_threshold: int = config.WATERMARK_WHITE_THRESHOLD,
    feather_range: int = config.WATERMARK_FEATHER_RANGE,
) -> Image.Image:
    """Convert near-white background pixels to smooth transparency."""
    r, g, b = rgb_img.split()
    min_ch = ImageChops.darker(ImageChops.darker(r, g), b)
    # dist = 255 - min_ch (0 on pure white, >0 on colored ink)
    start = max(0, 255 - white_threshold)
    span = max(1, feather_range)

    def _alpha_lut(val: int) -> int:
        dist = 255 - val
        if dist <= start:
            return 0
        if dist >= start + span:
            return 255
        return int(round(((dist - start) / span) * 255))

    alpha = min_ch.point(_alpha_lut)
    rgba = rgb_img.convert("RGBA")
    rgba.putalpha(alpha)
    return rgba


def _apply_opacity(png_path: Path, opacity: float) -> bytes:
    """Return PNG bytes of an RGBA watermark image scaled by opacity (0..1)."""
    clamped = max(0.0, min(1.0, opacity))
    if clamped >= 0.999:
        return png_path.read_bytes()

    with Image.open(png_path) as img:
        rgba = img.convert("RGBA")
        alpha = rgba.getchannel("A")
        alpha = alpha.point(lambda a: int(round(a * clamped)))
        rgba.putalpha(alpha)
        buf = BytesIO()
        rgba.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def _rect_to_list(rect: Optional[pymupdf.Rect]) -> Optional[list[float]]:
    if rect is None:
        return None
    return [float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)]


def _list_to_rect(vals: Optional[list[float]]) -> Optional[pymupdf.Rect]:
    if not vals or len(vals) != 4:
        return None
    return pymupdf.Rect(vals[0], vals[1], vals[2], vals[3])


def _pixmap_to_pil_rgb(pix: pymupdf.Pixmap) -> Image.Image:
    if pix.n != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


# ---------------------------------------------------------------------------
# Step 2: Analyze template & extract reusable assets
# ---------------------------------------------------------------------------
def _save_clipped_vector_pdf(
    src_doc: pymupdf.Document,
    clip_rect: pymupdf.Rect,
    dest_path: Path,
) -> None:
    """Save a crisp vector PDF containing only the clipped region of page 0."""
    out = pymupdf.open()
    try:
        new_page = out.new_page(width=clip_rect.width, height=clip_rect.height)
        target = pymupdf.Rect(0, 0, clip_rect.width, clip_rect.height)
        new_page.show_pdf_page(target, src_doc, 0, clip=clip_rect, overlay=True)
        out.save(
            dest_path,
            garbage=config.PDF_GARBAGE_LEVEL,
            deflate=config.PDF_DEFLATE,
        )
    finally:
        out.close()


def extract_template_assets(
    template_path: Path = config.TEMPLATE_PDF,
    force: bool = False,
) -> TemplateAssets:
    """Inspect lab_template.pdf and extract header, watermark, and optional footer.

    Caches extracted assets in assets/ and automatically refreshes if the
    template file or extraction parameters change.
    """
    ensure_directories()

    if not template_path.exists():
        raise TemplateError(
            f"Template PDF not found at: {template_path}\n"
            "Please place the Vision Pathology Lab template at template/lab_template.pdf."
        )

    fingerprint = _template_fingerprint(template_path)

    # Reuse cached assets if valid and up to date
    if (
        not force
        and config.ASSET_META_FILE.exists()
        and config.HEADER_PDF.exists()
        and config.WATERMARK_PNG.exists()
    ):
        try:
            meta = json.loads(config.ASSET_META_FILE.read_text(encoding="utf-8"))
            if meta.get("fingerprint") == fingerprint:
                footer_clip = _list_to_rect(meta.get("footer_clip"))
                footer_pdf = config.FOOTER_PDF if footer_clip and config.FOOTER_PDF.exists() else None
                return TemplateAssets(
                    template_path=template_path,
                    template_size=(meta["template_w"], meta["template_h"]),
                    header_clip=_list_to_rect(meta["header_clip"]),  # type: ignore[arg-type]
                    watermark_rect=_list_to_rect(meta["watermark_rect"]),  # type: ignore[arg-type]
                    header_pdf=config.HEADER_PDF,
                    watermark_png=config.WATERMARK_PNG,
                    footer_clip=footer_clip,
                    footer_pdf=footer_pdf,
                    watermark_png_bytes=_apply_opacity(
                        config.WATERMARK_PNG, config.WATERMARK_OPACITY
                    ),
                )
        except Exception as exc:
            logger.warning("Cached asset metadata invalid, re-extracting: %s", exc)

    logger.info("Analyzing template PDF: %s", template_path.name)
    try:
        tpl_doc = pymupdf.open(template_path)
    except Exception as exc:
        raise TemplateError(f"Failed to open template PDF '{template_path}': {exc}") from exc

    try:
        if len(tpl_doc) == 0:
            raise TemplateError(f"Template PDF '{template_path}' contains no pages.")
        if tpl_doc.needs_pass:
            raise TemplateError(f"Template PDF '{template_path}' is password-protected.")

        page = tpl_doc[0]
        tpl_rect = page.rect
        tpl_w, tpl_h = float(tpl_rect.width), float(tpl_rect.height)
        if tpl_w < config.MIN_PAGE_DIMENSION_PT or tpl_h < config.MIN_PAGE_DIMENSION_PT:
            raise TemplateError(f"Template PDF has invalid page size: {tpl_w:.1f} x {tpl_h:.1f} pt")

        # 1. Detect header bottom boundary by rendering the top band cleanly
        scan_dpi = 150
        scan_scale = 72.0 / scan_dpi
        header_scan_rect = pymupdf.Rect(
            0, 0, tpl_w, min(tpl_h, config.HEADER_REGION_MAX_SCAN_PT)
        )
        header_scan_pix = page.get_pixmap(dpi=scan_dpi, clip=header_scan_rect, alpha=False)
        header_scan_bbox = _non_white_bbox_px(_pixmap_to_pil_rgb(header_scan_pix))
        if header_scan_bbox:
            detected_bottom = header_scan_bbox[3] * scan_scale + config.HEADER_CLIP_PADDING_PT
            header_bottom_pt = min(detected_bottom, config.HEADER_REGION_MAX_SCAN_PT)
        else:
            header_bottom_pt = config.DEFAULT_HEADER_BOTTOM_PT

        header_clip = pymupdf.Rect(0, 0, tpl_w, header_bottom_pt)

        # Save lossless vector header PDF + transparent PNG preview
        _save_clipped_vector_pdf(tpl_doc, header_clip, config.HEADER_PDF)
        hdr_prev_pix = page.get_pixmap(dpi=config.ASSET_RENDER_DPI, clip=header_clip, alpha=False)
        hdr_prev_rgba = _rgb_white_to_rgba(_pixmap_to_pil_rgb(hdr_prev_pix))
        hdr_prev_rgba.save(config.HEADER_PREVIEW_PNG, format="PNG", optimize=True)

        # 2. Detect & extract optional template footer (none in current template)
        footer_clip: Optional[pymupdf.Rect] = None
        footer_pdf: Optional[Path] = None
        if tpl_h > config.FOOTER_REGION_START_PT + 10:
            footer_scan_rect = pymupdf.Rect(0, config.FOOTER_REGION_START_PT, tpl_w, tpl_h)
            footer_pix = page.get_pixmap(dpi=scan_dpi, clip=footer_scan_rect, alpha=False)
            footer_bbox = _non_white_bbox_px(_pixmap_to_pil_rgb(footer_pix))
            if footer_bbox:
                fy0 = max(
                    config.FOOTER_REGION_START_PT,
                    config.FOOTER_REGION_START_PT + footer_bbox[1] * scan_scale - 4.0,
                )
                footer_clip = pymupdf.Rect(0, fy0, tpl_w, tpl_h)
                _save_clipped_vector_pdf(tpl_doc, footer_clip, config.FOOTER_PDF)
                footer_pdf = config.FOOTER_PDF
                logger.info("Detected template footer region: y=%.1f..%.1f pt", fy0, tpl_h)
            else:
                if config.FOOTER_PDF.exists():
                    config.FOOTER_PDF.unlink(missing_ok=True)
                logger.info("No footer branding found in template; original report footers will be preserved.")

        # 3. Extract central watermark as crisp high-res transparent RGBA PNG
        wm_top_bound = max(header_bottom_pt + 10.0, config.WATERMARK_REGION_START_PT)
        wm_bottom_bound = footer_clip.y0 - 4.0 if footer_clip else tpl_h
        wm_search_rect = pymupdf.Rect(0, wm_top_bound, tpl_w, wm_bottom_bound)

        wm_pix = page.get_pixmap(
            dpi=config.ASSET_RENDER_DPI,
            clip=wm_search_rect,
            alpha=False,
        )
        wm_rgb = _pixmap_to_pil_rgb(wm_pix)
        wm_bbox = _non_white_bbox_px(wm_rgb)
        if not wm_bbox:
            raise TemplateError(
                "Could not locate central watermark inside template PDF "
                f"(searched y={wm_top_bound:.1f}..{wm_bottom_bound:.1f} pt)."
            )

        wm_scale = 72.0 / config.ASSET_RENDER_DPI
        pad_px = max(1, int(round(config.WATERMARK_CLIP_PADDING_PT / wm_scale)))
        crop_box = (
            max(0, wm_bbox[0] - pad_px),
            max(0, wm_bbox[1] - pad_px),
            min(wm_rgb.width, wm_bbox[2] + pad_px),
            min(wm_rgb.height, wm_bbox[3] + pad_px),
        )
        wm_cropped = wm_rgb.crop(crop_box)
        wm_rgba = _rgb_white_to_rgba(wm_cropped)
        wm_rgba.save(config.WATERMARK_PNG, format="PNG", optimize=True)

        watermark_rect = pymupdf.Rect(
            wm_search_rect.x0 + crop_box[0] * wm_scale,
            wm_search_rect.y0 + crop_box[1] * wm_scale,
            wm_search_rect.x0 + crop_box[2] * wm_scale,
            wm_search_rect.y0 + crop_box[3] * wm_scale,
        )

        # Save metadata cache
        meta = {
            "fingerprint": fingerprint,
            "template_w": tpl_w,
            "template_h": tpl_h,
            "header_clip": _rect_to_list(header_clip),
            "watermark_rect": _rect_to_list(watermark_rect),
            "footer_clip": _rect_to_list(footer_clip),
        }
        config.ASSET_META_FILE.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        logger.info(
            "Template assets extracted | size=%.1fx%.1f pt | header_y=0..%.1f pt | watermark=(%.1f, %.1f, %.1f, %.1f)",
            tpl_w,
            tpl_h,
            header_clip.y1,
            watermark_rect.x0,
            watermark_rect.y0,
            watermark_rect.x1,
            watermark_rect.y1,
        )

        return TemplateAssets(
            template_path=template_path,
            template_size=(tpl_w, tpl_h),
            header_clip=header_clip,
            watermark_rect=watermark_rect,
            header_pdf=config.HEADER_PDF,
            watermark_png=config.WATERMARK_PNG,
            footer_clip=footer_clip,
            footer_pdf=footer_pdf,
            watermark_png_bytes=_apply_opacity(
                config.WATERMARK_PNG, config.WATERMARK_OPACITY
            ),
        )
    finally:
        tpl_doc.close()


# ---------------------------------------------------------------------------
# Step 3: Layout analysis helpers for safe header placement & layering
# ---------------------------------------------------------------------------
def _detect_content_top_y(page: pymupdf.Page, max_y: float) -> Optional[float]:
    """Return the smallest visible content Y coordinate inside y < max_y, if any."""
    top_y: Optional[float] = None

    def _update(y: float) -> None:
        nonlocal top_y
        if y < max_y:
            y_clamped = max(0.0, y)
            if top_y is None or y_clamped < top_y:
                top_y = y_clamped

    # 1. Text blocks
    for block in page.get_text("blocks"):
        if block[6] == 0 and block[4].strip():
            if block[1] < max_y and block[3] > 0:
                _update(block[1])

    # 2. Embedded images
    page_area = page.rect.width * page.rect.height
    for img in page.get_images(full=True):
        xref = img[0]
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            continue
        for r in rects:
            # Skip full-page background scan canvas
            if r.width * r.height > page_area * 0.85:
                continue
            if r.y0 < max_y and r.y1 > 0:
                _update(r.y0)

    # 3. Meaningful non-white vector drawings (borders, logos, lines)
    for d in page.get_drawings():
        r = d.get("rect")
        if r is None or r.is_empty:
            continue
        # Ignore full-page background rectangles
        if r.width > page.rect.width * 0.85 and r.height > page.rect.height * 0.85:
            continue
        fill = d.get("fill")
        stroke = d.get("color")
        is_white_fill = fill is not None and all(c >= 0.98 for c in fill)
        if stroke is None and (fill is None or is_white_fill):
            continue
        if r.y0 < max_y and r.y1 > 0:
            _update(r.y0)

    return top_y


def _has_opaque_white_bg_over_watermark(
    page: pymupdf.Page,
    wm_rect: pymupdf.Rect,
) -> bool:
    """Detect if a report page draws an opaque white box/image covering the watermark."""
    wm_area = max(1.0, wm_rect.width * wm_rect.height)

    # Check vector drawings for large near-white filled rectangles
    for d in page.get_drawings():
        fill = d.get("fill")
        if fill is None:
            continue
        if all(c >= 0.97 for c in fill):
            inter = d["rect"] & wm_rect
            if not inter.is_empty and (inter.width * inter.height) / wm_area >= config.OPAQUE_BG_COVERAGE_THRESHOLD:
                return True

    # Check for a full-page raster image (e.g., scanned white-paper PDF)
    page_area = max(1.0, page.rect.width * page.rect.height)
    for img in page.get_images(full=True):
        xref = img[0]
        try:
            for r in page.get_image_rects(xref):
                if (r.width * r.height) / page_area >= 0.75:
                    return True
        except Exception:
            continue

    return False


def _compute_placement_rects(
    page_w: float,
    page_h: float,
    assets: TemplateAssets,
) -> tuple[pymupdf.Rect, pymupdf.Rect, Optional[pymupdf.Rect]]:
    """Compute destination rects for header, watermark, and optional footer."""
    tpl_w, tpl_h = assets.template_size

    # Scale header to match page width proportionally (exact 1.0x on A4)
    header_scale = page_w / tpl_w
    header_h = assets.header_clip.height * header_scale
    header_dst = pymupdf.Rect(0, 0, page_w, header_h)

    # Scale and position watermark proportionally (exact template match on A4)
    sx = page_w / tpl_w
    sy = page_h / tpl_h
    wm_scale = min(sx, sy)
    wm_w = assets.watermark_rect.width * wm_scale
    wm_h = assets.watermark_rect.height * wm_scale

    # Center horizontally; preserve relative vertical anchor from template
    wm_center_y = ((assets.watermark_rect.y0 + assets.watermark_rect.y1) / 2.0) * sy
    wm_x0 = (page_w - wm_w) / 2.0
    wm_y0 = wm_center_y - wm_h / 2.0
    # Keep watermark safely below header and within page bounds
    min_wm_y = header_h + 6.0
    if wm_y0 < min_wm_y:
        wm_y0 = min_wm_y
    if wm_y0 + wm_h > page_h - 6.0:
        wm_y0 = max(min_wm_y, page_h - 6.0 - wm_h)
    wm_dst = pymupdf.Rect(wm_x0, wm_y0, wm_x0 + wm_w, wm_y0 + wm_h)

    # Optional footer rect
    footer_dst: Optional[pymupdf.Rect] = None
    if assets.footer_clip is not None and assets.footer_pdf is not None:
        footer_h = assets.footer_clip.height * header_scale
        footer_dst = pymupdf.Rect(0, page_h - footer_h, page_w, page_h)

    return header_dst, wm_dst, footer_dst


def _compute_report_content_rect(
    page_w: float,
    page_h: float,
    content_top_y: Optional[float],
    header_bottom_y: float,
    footer_height: float,
) -> tuple[pymupdf.Rect, bool]:
    """Return target rect for the original report page and whether shifting occurred."""
    full_rect = pymupdf.Rect(0, 0, page_w, page_h)
    required_top = header_bottom_y + config.HEADER_CONTENT_GAP_PT

    if not config.ENABLE_SMART_HEADER_SHIFT or content_top_y is None:
        return full_rect, False

    if content_top_y >= required_top:
        # Plenty of top whitespace (e.g., Miracles Patholab reports): keep exact 1:1
        return full_rect, False

    # Content conflicts with Vision header: scale down gently to clear the header
    bottom_limit = page_h - (footer_height + config.SMART_SHIFT_BOTTOM_MARGIN_PT if footer_height > 0 else 0.0)
    avail_h = max(1.0, bottom_limit - required_top)
    src_h = max(1.0, page_h - content_top_y)
    scale = min(1.0, avail_h / src_h)

    target_w = page_w * scale
    target_h = page_h * scale
    x0 = (page_w - target_w) / 2.0
    # Place content's first visible ink right at required_top
    y0 = required_top - content_top_y * scale
    # Guarantee bottom edge does not overflow
    if y0 + target_h > bottom_limit and bottom_limit - target_h >= 0:
        y0 = bottom_limit - target_h

    return pymupdf.Rect(x0, y0, x0 + target_w, y0 + target_h), True


def _insert_multiply_watermark(
    page: pymupdf.Page,
    wm_rect: pymupdf.Rect,
    png_bytes: bytes,
) -> None:
    """Fallback for opaque white-background PDFs: overlay watermark using Multiply blend."""
    xref = page.insert_image(
        wm_rect,
        stream=png_bytes,
        keep_proportion=True,
        overlay=True,
    )
    doc = page.parent

    # Find XObject name bound to xref
    img_name = None
    for item in page.get_images(full=True):
        if item[0] == xref:
            img_name = item[7]
            break
    if not img_name:
        return

    # Register ExtGState with Multiply blend mode, resolving any indirect dicts
    gs_xref = doc.get_new_xref()
    doc.update_object(gs_xref, "<< /Type /ExtGState /BM /Multiply /ca 1.0 /CA 1.0 >>")
    gs_name = "GS_VisionWM"

    res_type, res_val = doc.xref_get_key(page.xref, "Resources")
    if res_type == "xref":
        target_res_xref = int(res_val.split()[0])
    else:
        target_res_xref = page.xref

    ext_key = "ExtGState" if target_res_xref != page.xref else "Resources/ExtGState"
    eg_type, eg_val = doc.xref_get_key(target_res_xref, ext_key)
    if eg_type == "xref":
        eg_xref = int(eg_val.split()[0])
        doc.xref_set_key(eg_xref, gs_name, f"{gs_xref} 0 R")
    elif eg_type == "dict":
        doc.xref_set_key(target_res_xref, f"{ext_key}/{gs_name}", f"{gs_xref} 0 R")
    else:
        # No ExtGState dict yet; create an indirect one cleanly
        eg_xref = doc.get_new_xref()
        doc.update_object(eg_xref, f"<< /{gs_name} {gs_xref} 0 R >>")
        doc.xref_set_key(target_res_xref, ext_key, f"{eg_xref} 0 R")

    # Wrap only the `/<img_name> Do` invocation in the last content stream
    contents = page.get_contents()
    if contents:
        last_xref = contents[-1]
        stream = doc.xref_stream(last_xref).decode("latin1")
        needle = f"/{img_name} Do"
        if needle in stream:
            patched = stream.replace(needle, f"/{gs_name} gs {needle}")
            doc.update_stream(last_xref, patched.encode("latin1"))


# ---------------------------------------------------------------------------
# Output filename safety & print-safe A4 geometry
# ---------------------------------------------------------------------------
def build_safe_output_path(input_path: Path, output_dir: Path = config.OUTPUT_DIR) -> Path:
    """Return a non-colliding output path preserving the original filename."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem
    ext = input_path.suffix or ".pdf"
    suffix = config.OUTPUT_SUFFIX
    candidate = output_dir / f"{stem}{suffix}{ext}"
    if not candidate.exists():
        return candidate

    counter = 1
    while True:
        candidate = output_dir / f"{stem}{suffix}_{counter}{ext}"
        if not candidate.exists():
            return candidate
        counter += 1


def _compute_print_safe_fit(
    src_w: float,
    src_h: float,
) -> tuple[float, float, pymupdf.Rect]:
    """Return (out_w, out_h, dst_rect) fitting src uniformly inside A4 safe margins."""
    if config.FORCE_A4_OUTPUT:
        if src_w > src_h:
            # Keep landscape reports in A4 landscape orientation
            out_w, out_h = config.A4_HEIGHT_PT, config.A4_WIDTH_PT
        else:
            out_w, out_h = config.A4_WIDTH_PT, config.A4_HEIGHT_PT
    else:
        out_w, out_h = src_w, src_h

    m_left = config.PRINT_MARGIN_LEFT_MM * config.MM_TO_PT
    m_right = config.PRINT_MARGIN_RIGHT_MM * config.MM_TO_PT
    m_top = config.PRINT_MARGIN_TOP_MM * config.MM_TO_PT
    m_bottom = config.PRINT_MARGIN_BOTTOM_MM * config.MM_TO_PT

    printable_w = max(1.0, out_w - m_left - m_right)
    printable_h = max(1.0, out_h - m_top - m_bottom)

    # Uniform proportional scale (never stretches or distorts)
    scale = min(printable_w / src_w, printable_h / src_h)
    dst_w = src_w * scale
    dst_h = src_h * scale
    dst_x0 = m_left + (printable_w - dst_w) / 2.0
    dst_y0 = m_top + (printable_h - dst_h) / 2.0
    return out_w, out_h, pymupdf.Rect(dst_x0, dst_y0, dst_x0 + dst_w, dst_y0 + dst_h)


# ---------------------------------------------------------------------------
# Step 3-5: Brand a single PDF report safely and atomically
# ---------------------------------------------------------------------------
def brand_pdf(
    input_path: Path,
    assets: TemplateAssets,
    output_dir: Path = config.OUTPUT_DIR,
) -> ProcessResult:
    """Apply Vision Pathology Lab branding to every page of input_path.

    Saves atomically into output_dir without modifying input_path, and verifies
    the resulting PDF opens cleanly with the exact same page count.
    """
    import time

    t0 = time.perf_counter()
    result = ProcessResult(input_path=input_path)

    if not input_path.exists() or not input_path.is_file():
        result.status = "failed"
        result.error = f"File not found: {input_path}"
        return result

    # Open source report PDF
    try:
        src_doc = pymupdf.open(input_path)
    except Exception as exc:
        result.status = "failed"
        result.error = f"Invalid or corrupted PDF: {exc}"
        return result

    header_doc: Optional[pymupdf.Document] = None
    footer_doc: Optional[pymupdf.Document] = None
    out_doc: Optional[pymupdf.Document] = None
    tmp_path: Optional[Path] = None

    try:
        if src_doc.needs_pass:
            raise EncryptedPDFError("PDF is password-protected.")

        num_pages = len(src_doc)
        if num_pages == 0:
            raise CorruptedPDFError("PDF contains 0 pages.")

        result.pages = num_pages
        header_doc = pymupdf.open(assets.header_pdf)
        if assets.footer_pdf is not None:
            footer_doc = pymupdf.open(assets.footer_pdf)

        out_doc = pymupdf.open()

        for page_idx in range(num_pages):
            src_page = src_doc[page_idx]
            page_rect = src_page.rect  # Rotation-normalized dimensions
            page_w, page_h = float(page_rect.width), float(page_rect.height)

            if (
                page_w < config.MIN_PAGE_DIMENSION_PT
                or page_h < config.MIN_PAGE_DIMENSION_PT
                or page_w > config.MAX_PAGE_DIMENSION_PT
                or page_h > config.MAX_PAGE_DIMENSION_PT
            ):
                raise UnsupportedPageSizeError(
                    f"Page {page_idx + 1} has unsupported dimensions: {page_w:.1f} x {page_h:.1f} pt"
                )

            header_dst, wm_dst, footer_dst = _compute_placement_rects(page_w, page_h, assets)

            # Decide whether original report needs gentle vertical shift to clear header
            content_top_y = _detect_content_top_y(
                src_page, header_dst.y1 + config.HEADER_CONTENT_GAP_PT
            )
            footer_h = footer_dst.height if footer_dst is not None else 0.0
            report_dst, shifted = _compute_report_content_rect(
                page_w, page_h, content_top_y, header_dst.y1, footer_h
            )
            if shifted:
                result.shifted_pages += 1

            # Check whether page has an opaque white background over the watermark
            use_multiply = (
                config.ALLOW_MULTIPLY_FALLBACK
                and _has_opaque_white_bg_over_watermark(src_page, wm_dst)
            )

            # Compose the branded page at native source dimensions first so all
            # existing alignments, watermark sizing, and header spacing remain
            # identical, then fit the complete page uniformly inside A4
            # printer-safe margins.
            composed_doc = pymupdf.open()
            try:
                composed_page = composed_doc.new_page(width=page_w, height=page_h)

                # Layer 1 (BOTTOM): Central Vision watermark behind report content
                if not use_multiply:
                    composed_page.insert_image(
                        wm_dst,
                        stream=assets.watermark_png_bytes,
                        keep_proportion=True,
                        overlay=False,
                    )

                # Layer 2 (MIDDLE): Original pathology report content, 100% preserved
                composed_page.show_pdf_page(
                    report_dst,
                    src_doc,
                    page_idx,
                    overlay=True,
                )

                # Optional fallback if original PDF had an opaque white background fill
                if use_multiply:
                    _insert_multiply_watermark(
                        composed_page, wm_dst, assets.watermark_png_bytes
                    )
                    result.multiply_pages += 1

                # Layer 3 (TOP): Crisp vector Vision Pathology Lab header
                composed_page.show_pdf_page(
                    header_dst,
                    header_doc,
                    0,
                    overlay=True,
                )

                # Optional Layer 3b (TOP): Template footer if template defines one
                if footer_doc is not None and footer_dst is not None:
                    composed_page.show_pdf_page(
                        footer_dst,
                        footer_doc,
                        0,
                        overlay=True,
                    )

                # Stage 2: Fit complete composed page proportionally onto A4
                # with print-safe margins on all four sides
                out_w, out_h, safe_dst = _compute_print_safe_fit(page_w, page_h)
                out_page = out_doc.new_page(width=out_w, height=out_h)
                out_page.show_pdf_page(
                    safe_dst,
                    composed_doc,
                    0,
                    overlay=True,
                )
            finally:
                composed_doc.close()

        # Preserve original PDF metadata gently (without touching medical content)
        src_meta = src_doc.metadata or {}
        out_doc.set_metadata(
            {
                "title": src_meta.get("title") or input_path.stem,
                "author": src_meta.get("author") or "",
                "subject": src_meta.get("subject") or "Vision Pathology Lab Report",
                "keywords": src_meta.get("keywords") or "",
                "creator": "Vision Pathology Lab PDF Branding Software",
                "producer": "Vision Pathology Lab PDF Branding Software",
            }
        )

        # Save atomically via temp file inside output_dir
        output_path = build_safe_output_path(input_path, output_dir)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{input_path.stem}_", suffix=".tmp.pdf", dir=str(output_dir)
        )
        os.close(fd)
        tmp_path = Path(tmp_name)

        out_doc.save(
            tmp_path,
            garbage=config.PDF_GARBAGE_LEVEL,
            deflate=config.PDF_DEFLATE,
            clean=False,
        )
        out_doc.close()
        out_doc = None

        # Verify saved PDF opens cleanly and page count matches input exactly
        with pymupdf.open(tmp_path) as check_doc:
            if len(check_doc) != num_pages:
                raise CorruptedPDFError(
                    f"Output verification failed: expected {num_pages} pages, got {len(check_doc)}."
                )

        os.replace(tmp_path, output_path)
        tmp_path = None

        result.output_path = output_path
        result.status = "ok"
        result.elapsed_sec = time.perf_counter() - t0
        return result

    except BrandingError as exc:
        result.status = "failed"
        result.error = str(exc)
        result.elapsed_sec = time.perf_counter() - t0
        return result
    except PermissionError as exc:
        result.status = "failed"
        result.error = f"Permission denied (close the file if it is open): {exc}"
        result.elapsed_sec = time.perf_counter() - t0
        return result
    except Exception as exc:
        result.status = "failed"
        result.error = f"Unexpected error: {exc}"
        result.elapsed_sec = time.perf_counter() - t0
        return result
    finally:
        if out_doc is not None:
            out_doc.close()
        if header_doc is not None:
            header_doc.close()
        if footer_doc is not None:
            footer_doc.close()
        src_doc.close()
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
