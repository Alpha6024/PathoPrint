# Vision Pathology Lab – Automated PDF Branding Software

A lightweight, offline, folder-based Python application that applies **Vision Pathology Lab** branding (header + faded central watermark) to incoming pathology report PDFs on **every page** — eliminating double printing while preserving 100% of original medical data.

---

## Features

- **100% Offline & Local** – No web server, database, cloud service, or internet connection required.
- **Zero Medical Data Modification** – Direct PDF layering (no OCR, no text rewriting, no calculations). All test values, reference ranges, units, patient details, graphs/histograms, barcodes, QR codes, accreditation logos, signatures, page ordering, and page counts are preserved exactly as issued.
- **True PDF Layering** – Crisp vector **Vision Pathology Lab** header on top, faded transparent **Vision watermark** behind report content, and original report footers untouched.
- **Automatic Asset Extraction** – Reads `template/lab_template.pdf` directly and extracts/caches:
  - `assets/header.pdf` (lossless vector header)
  - `assets/header_preview.png` (high-resolution preview)
  - `assets/watermark.png` (300 DPI transparent RGBA watermark)
- **Smart Header Conflict Handling** – Incoming reports with top margin space (e.g., Miracles Patholab reports) stay at exact **1:1** scale and coordinates. If another lab's report places content in the header zone, it is gently shifted/scaled below the Vision header automatically.
- **Opaque Background Fallback** – If a report has a solid white background box or scanned white page covering the watermark area, the software automatically applies PDF **Multiply** blend mode so black text stays crisp black while the watermark remains visible.
- **Print-Safe A4 Output** – Always outputs exact ISO A4 (`210 × 297 mm`), uniformly scaling and centering the composed branded page inside configurable printer-safe margins (`4.5 mm` default on all four sides, ~`95.7%` scale) so `Sample Collected At`, headers, and footers stay sharp and never clip on physical printers.
- **Safe Output Naming & Error Isolation** – Preserves the exact original filename in `output/` (never overwriting input files or existing outputs; appends `_1`, `_2`, etc. on duplicates). One corrupted or password-protected PDF never stops the rest of the batch.
- **One-Click Execution** – Lab staff only need to double-click `run.bat`.

---

## Folder Structure

```text
Vision-Pathology-Software/
│
├── input/                  # Place original pathology report PDFs here
├── output/                 # Generated branded PDFs appear here (same filename)
├── template/
│   └── lab_template.pdf    # Vision Pathology Lab branding template PDF
├── assets/                 # Auto-extracted branding assets (header & watermark)
├── logs/
│   └── processing.log      # Timestamped processing history and error logs
│
├── main.py                 # Batch runner, CLI flags, logging, summary
├── pdf_processor.py        # Template analyzer and PDF branding engine
├── config.py               # Configurable paths, opacity, and layout settings
├── requirements.txt        # Minimal Python dependencies
├── run.bat                 # Double-click Windows launcher
└── README.md               # This file
```

---

## Installation (One-Time Setup)

1. Install **Python 3.11 or newer** from <https://www.python.org/> (check **"Add Python to PATH"** during installation).
2. Open Command Prompt / PowerShell inside `Vision-Pathology-Software/` and run:

```powershell
python -m pip install -r requirements.txt
```

Only two packages are required: `pymupdf` and `Pillow`.

---

## Daily Usage

1. Copy one or more original pathology report PDFs into the `input/` folder.
2. Double-click **`run.bat`**.
3. Wait a few seconds while the console displays progress.
4. Open the `output/` folder to find each branded report saved with its **exact original filename**:
   ```text
   <original_filename>.pdf
   ```
   (If a file with the same name already exists in `output/`, `_1`, `_2`, etc. is appended automatically so nothing is ever overwritten.)

---

## Optional Command-Line Options

```powershell
# Normal batch run
python main.py

# Override watermark opacity for a single run (0.0 to 1.0)
python main.py --opacity 0.55

# Force re-extraction of header and watermark after changing template
python main.py --refresh-assets
```

*(Changing `template/lab_template.pdf` automatically triggers re-extraction on the next run.)*

---

## Customization (`config.py`)

| Setting | Default | Description |
| :--- | :--- | :--- |
| `WATERMARK_OPACITY` | `0.72` | Adjust watermark visibility (`0.50` = lighter, `1.00` = full template color). |
| `ASSET_RENDER_DPI` | `300` | Resolution used when extracting the transparent watermark image. |
| `ENABLE_SMART_HEADER_SHIFT` | `True` | Automatically shift/scale pages whose content overlaps the top header. |
| `HEADER_CONTENT_GAP_PT` | `10.0` | Minimum whitespace gap (points) maintained below the Vision header. |
| `ALLOW_MULTIPLY_FALLBACK` | `True` | Keeps the watermark visible on PDFs with solid white background fills. |
| `FORCE_A4_OUTPUT` | `True` | Always outputs exact ISO A4 (`210 × 297 mm`; preserves landscape as `297 × 210 mm`). |
| `PRINT_MARGIN_TOP_MM` | `4.5` | Top printer-safe margin in millimeters (`LEFT`/`RIGHT`/`BOTTOM` also default to `4.5`). |
| `OUTPUT_SUFFIX` | `""` | Empty keeps the exact original filename; set a string to append a custom suffix. |

---

## Error Handling & Logs

Every run logs details to `logs/processing.log` (automatically rotated at 2 MB). The software safely handles:

- Empty `input/` folder
- Corrupted or invalid PDF files
- Password-protected PDFs
- Zero-page PDFs
- Missing or invalid `template/lab_template.pdf`
- Unsupported/extreme page dimensions
- Duplicate output filenames
- Permission errors (e.g., if an output PDF is currently open in a viewer)
- Missing `output/`, `assets/`, or `logs/` folders (recreated automatically)

---

## Troubleshooting

- **"Python 3 is not installed or not added to PATH"** – Re-run the Python installer and enable **"Add Python to PATH"**.
- **"Required Python packages are missing"** – Run `python -m pip install -r requirements.txt`.
- **"Template PDF not found"** – Ensure the Vision Pathology Lab template exists at `template/lab_template.pdf`.
- **"Permission denied"** – Close the PDF viewer that has the target file open and run `run.bat` again.
- **Watermark looks too dark or too light** – Edit `WATERMARK_OPACITY` in `config.py` (for example, `0.55` for fainter or `0.85` for stronger) and re-run.

---

## Building the Standalone Windows Distribution (PyInstaller)

To distribute the software to another Windows computer **without requiring Python**, run:

```bat
build_exe.bat
```

*(Pass `--no-pause` for non-interactive/automated builds.)*

The build script automatically:
1. Detects and uses `.venv\` or `venv\` (or falls back to system Python 3.11+).
2. Installs `pyinstaller` if missing.
3. Builds a `--onedir` console executable (`VisionPathologyBranding.exe`) excluding unused heavy optional packages (`onnxruntime`, `networkx`, `pymupdf_layout`, `pymupdf4llm`, etc.).
4. Copies **only** `template\lab_template.pdf` and creates clean empty `input\`, `output\`, `logs\`, and `assets\` folders (enforces a safety check so no patient reports or test PDFs are ever bundled).
5. Copies `README_DIST.md` as `README.md` inside the distribution folder.
6. Generates a ZIP-ready archive at:
   - `dist\VisionPathologyLab-Windows\`
   - `dist\VisionPathologyLab-Windows.zip`

### Target Machine Requirements

- Windows 10 or Windows 11 (64-bit)
- No Python installation required
- On first launch of an unsigned executable, Windows SmartScreen may show a warning (**More info** → **Run anyway**).
- If a clean Windows installation reports a missing `VCRUNTIME140.dll`, install the official Microsoft Visual C++ 2015–2022 Redistributable (x64).
