"""Command-line & folder-based runner for Vision Pathology Lab PDF Branding Software.

Workflow:
    1. Place one or more original pathology report PDFs into input/
    2. Double-click run.bat (or run: python main.py)
    3. Branded PDFs are saved to output/ using the exact original filename
"""

from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import time

import config
from pdf_processor import (
    ProcessResult,
    TemplateError,
    brand_pdf,
    ensure_directories,
    extract_template_assets,
)


def setup_logging() -> logging.Logger:
    """Configure console + rotating file logging."""
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("vision_branding")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    file_handler = RotatingFileHandler(
        config.LOG_FILE,
        maxBytes=config.LOG_MAX_BYTES,
        backupCount=config.LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(logging.Formatter("%(message)s"))

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def find_input_pdfs(input_dir: Path) -> list[Path]:
    """Return all eligible PDF files directly inside input_dir, sorted by name."""
    if not input_dir.exists():
        return []
    return sorted(
        (
            p
            for p in input_dir.iterdir()
            if p.is_file()
            and p.suffix.lower() == ".pdf"
            and not p.name.startswith(".")
        ),
        key=lambda p: p.name.lower(),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply Vision Pathology Lab branding to pathology report PDFs."
    )
    parser.add_argument(
        "--refresh-assets",
        action="store_true",
        help="Force re-extraction of header and watermark assets from template/lab_template.pdf.",
    )
    parser.add_argument(
        "--opacity",
        type=float,
        default=None,
        help="Override watermark opacity for this run (0.0 to 1.0).",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Exit immediately without waiting for Enter (useful for automation).",
    )
    return parser.parse_args()


def _pause_if_needed(args: argparse.Namespace) -> None:
    """Keep the console window open when a packaged EXE is double-clicked."""
    if (
        getattr(sys, "frozen", False)
        and not args.no_pause
        and sys.stdin is not None
        and sys.stdin.isatty()
    ):
        try:
            print()
            input("Press Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass


def _run(args: argparse.Namespace) -> int:
    ensure_directories()
    logger = setup_logging()

    if args.opacity is not None:
        config.WATERMARK_OPACITY = max(0.0, min(1.0, args.opacity))

    logger.info("=" * 64)
    logger.info("  Vision Pathology Lab - Automated PDF Branding Software")
    logger.info("=" * 64)
    logger.info("Input folder    : %s", config.INPUT_DIR)
    logger.info("Output folder   : %s", config.OUTPUT_DIR)
    logger.info("Template file   : %s", config.TEMPLATE_PDF)
    logger.info("Watermark alpha : %.2f", config.WATERMARK_OPACITY)
    logger.info("-" * 64)

    # 1. Load & prepare template assets
    try:
        assets = extract_template_assets(
            template_path=config.TEMPLATE_PDF,
            force=args.refresh_assets,
        )
    except TemplateError as exc:
        logger.error("[ERROR] %s", exc)
        return 1
    except Exception as exc:
        logger.error("[ERROR] Unexpected failure loading template: %s", exc)
        return 1

    # 2. Discover input PDFs
    pdf_files = find_input_pdfs(config.INPUT_DIR)
    if not pdf_files:
        logger.info("No PDF files found in input/.")
        logger.info("Place one or more pathology report PDFs in '%s' and run again.", config.INPUT_DIR)
        return 0

    logger.info("Found %d PDF file(s) to process.", len(pdf_files))
    logger.info("-" * 64)

    # 3. Process each PDF independently so one error never halts the batch
    results: list[ProcessResult] = []
    batch_start = time.perf_counter()

    for idx, pdf_path in enumerate(pdf_files, start=1):
        logger.info("[%d/%d] Processing: %s", idx, len(pdf_files), pdf_path.name)
        res = brand_pdf(pdf_path, assets, config.OUTPUT_DIR)
        results.append(res)

        if res.status == "ok":
            extras = []
            if res.shifted_pages:
                extras.append(f"{res.shifted_pages} header-shifted page(s)")
            if res.multiply_pages:
                extras.append(f"{res.multiply_pages} multiply-watermark page(s)")
            extra_str = f" [{', '.join(extras)}]" if extras else ""
            logger.info(
                "       -> OK | %d page(s) | %.2fs | Saved: %s%s",
                res.pages,
                res.elapsed_sec,
                res.output_path.name if res.output_path else "?",
                extra_str,
            )
        else:
            logger.error("       -> FAILED | %s", res.error)

    # 4. Print summary
    succeeded = [r for r in results if r.status == "ok"]
    failed = [r for r in results if r.status == "failed"]
    total_pages = sum(r.pages for r in succeeded)
    batch_elapsed = time.perf_counter() - batch_start

    logger.info("-" * 64)
    logger.info(
        "Done in %.2fs | Succeeded: %d (%d page(s)) | Failed: %d",
        batch_elapsed,
        len(succeeded),
        total_pages,
        len(failed),
    )
    logger.info("Log saved to    : %s", config.LOG_FILE)
    logger.info("=" * 64)

    return 0 if not failed else 2


def main() -> int:
    # Ensure Windows consoles do not fail on special Unicode characters in filenames
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    args = parse_args()
    code = _run(args)
    _pause_if_needed(args)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
