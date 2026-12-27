"""Configuration settings for Vision Pathology Lab PDF Branding Software."""

from pathlib import Path
import sys

# ---------------------------------------------------------------------------
# Project directories (all resolved relative to the executable directory when
# packaged with PyInstaller, or relative to this file when run from source).
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
TEMPLATE_DIR = BASE_DIR / "template"
ASSETS_DIR = BASE_DIR / "assets"
LOGS_DIR = BASE_DIR / "logs"

TEMPLATE_PDF = TEMPLATE_DIR / "lab_template.pdf"
LOG_FILE = LOGS_DIR / "processing.log"

# Extracted branding assets (auto-generated from TEMPLATE_PDF if missing/stale)
HEADER_PDF = ASSETS_DIR / "header.pdf"
HEADER_PREVIEW_PNG = ASSETS_DIR / "header_preview.png"
WATERMARK_PNG = ASSETS_DIR / "watermark.png"
FOOTER_PDF = ASSETS_DIR / "footer.pdf"
ASSET_META_FILE = ASSETS_DIR / ".template_meta.json"

# ---------------------------------------------------------------------------
# Branding appearance settings
# ---------------------------------------------------------------------------
# Opacity applied to the central Vision watermark (0.0 = invisible, 1.0 = full
# template color). The supplied template PDF already uses soft pastel tones,
# so 0.72 closely matches the printed reference while keeping dense medical
# tables effortless to read. Adjust freely (e.g., 0.50 to 1.00).
WATERMARK_OPACITY = 0.72

# DPI used when extracting raster branding assets (watermark & header preview)
ASSET_RENDER_DPI = 300

# Near-white threshold (0-255) for converting watermark background to alpha
WATERMARK_WHITE_THRESHOLD = 250
WATERMARK_FEATHER_RANGE = 16  # pixels transitioning smoothly from 0 -> 255 alpha

# ---------------------------------------------------------------------------
# Template region boundaries (in PDF points, 72 pt = 1 inch)
# Default values automatically detected from GD AND HUMANCARE NEW LOGO.pdf,
# used as safe fallbacks if auto-detection finds no clear split.
# ---------------------------------------------------------------------------
DEFAULT_HEADER_BOTTOM_PT = 80.0
HEADER_REGION_MAX_SCAN_PT = 160.0   # Search for header elements above this Y
WATERMARK_REGION_START_PT = 220.0   # Watermark elements live below this Y
FOOTER_REGION_START_PT = 700.0      # Detect optional template footer below this Y

# Vertical padding added around detected regions when clipping
HEADER_CLIP_PADDING_PT = 4.0
WATERMARK_CLIP_PADDING_PT = 2.0

# ---------------------------------------------------------------------------
# Smart header conflict avoidance
# ---------------------------------------------------------------------------
# If the incoming report already has blank space at the top (like Miracles
# Patholab reports, where patient info begins at ~142 pt), the report stays
# untouched at exact 1:1 scale and coordinates.
# If another lab's report places text/images inside the Vision header zone,
# the original page is gently scaled down and shifted below the header.
HEADER_CONTENT_GAP_PT = 10.0
SMART_SHIFT_BOTTOM_MARGIN_PT = 12.0
ENABLE_SMART_HEADER_SHIFT = True

# ---------------------------------------------------------------------------
# A4 print-safe output page settings
# ---------------------------------------------------------------------------
# Final PDFs are always saved at exact ISO A4 dimensions (210 x 297 mm) and
# the composed branded page is uniformly scaled & centered inside these
# printer-safe margins so headers ("Sample Collected At") and footers
# ("Page X of Y") never clip on physical printers.
MM_TO_PT = 72.0 / 25.4
A4_WIDTH_PT = 210.0 * MM_TO_PT    # 595.2756 pt
A4_HEIGHT_PT = 297.0 * MM_TO_PT   # 841.8898 pt

FORCE_A4_OUTPUT = True
PRINT_MARGIN_TOP_MM = 4.5
PRINT_MARGIN_BOTTOM_MM = 4.5
PRINT_MARGIN_LEFT_MM = 4.5
PRINT_MARGIN_RIGHT_MM = 4.5

# ---------------------------------------------------------------------------
# Output & PDF optimization settings
# ---------------------------------------------------------------------------
# Empty suffix preserves the exact original filename (e.g. "Report.pdf").
# Duplicate filenames automatically receive "_1", "_2", etc.
OUTPUT_SUFFIX = ""
PDF_GARBAGE_LEVEL = 4
PDF_DEFLATE = True

# Reasonable page dimension bounds (in PDF points)
MIN_PAGE_DIMENSION_PT = 100.0
MAX_PAGE_DIMENSION_PT = 5000.0

# Optional: if a report has an opaque full-page white background rectangle or
# image hiding an underlay watermark, apply Multiply blend mode instead so
# black text stays pure black while the watermark remains visible.
ALLOW_MULTIPLY_FALLBACK = True
OPAQUE_BG_COVERAGE_THRESHOLD = 0.65

# Log retention / formatting
LOG_MAX_BYTES = 2 * 1024 * 1024  # 2 MB
LOG_BACKUP_COUNT = 3
