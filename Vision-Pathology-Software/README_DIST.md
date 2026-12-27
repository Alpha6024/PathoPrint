# Vision Pathology Lab – Automated PDF Branding Software (Windows Standalone)

A self-contained, offline Windows application that applies **Vision Pathology Lab** branding (vector header + faded central watermark) to every page of incoming pathology report PDFs — with **no Python installation required**.

---

## Quick Start

1. **Extract** the entire ZIP folder to any location on your Windows PC (for example, `C:\VisionPathologyLab\`).
   > Do not move `VisionPathologyBranding.exe` out of its folder — keep it beside `_internal\`, `template\`, `input\`, `output\`, and `logs\`.
2. **Copy** one or more original pathology report PDFs into the **`input`** folder.
3. **Double-click** **`VisionPathologyBranding.exe`**.
4. Wait a few seconds while the console processes each report, then press **Enter** to close.
5. Open the **`output`** folder to collect your branded PDFs (saved with the exact original filename, e.g. `Pratima Bansode.pdf`).

---

## Folder Layout

```text
VisionPathologyLab-Windows/
├── VisionPathologyBranding.exe   # Double-click to run
├── _internal/                    # Bundled runtime libraries (do not modify)
├── template/
│   └── lab_template.pdf          # Vision Pathology Lab branding template
├── input/                        # Put original pathology report PDFs here
├── output/                       # Branded PDFs appear here (exact original filename)
├── assets/                       # Auto-generated header & watermark cache
├── logs/                         # Timestamped processing logs (processing.log)
└── README.md                     # This guide
```

---

## Key Guarantees

- **100% Offline** – No internet connection, server, database, or account required.
- **Zero Medical Data Changes** – Uses direct PDF layering (no OCR or rewriting). Original test values, ranges, units, patient details, graphs/histograms, barcodes, QR codes, accreditation logos, signatures, page ordering, and page counts are preserved untouched.
- **Print-Safe A4 Layout** – Outputs exact A4 (`210 × 297 mm`) with printer-safe margins (`4.5 mm` on all four sides, ~`95.7%` scale) so `Sample Collected At`, the Vision logo, and footers print large, sharp, and unclipped.
- **Safe Output Naming** – Keeps the exact original filename in `output/` and never overwrites your original PDFs or previous outputs (`_1`, `_2`, etc. is appended for duplicate filenames).
- **Isolated Errors** – A corrupted or password-protected PDF is logged and skipped without stopping other reports in the batch.
- **Smart Layout Handling** – Leaves reports with top whitespace (e.g., Miracles Patholab) at exact 1:1 scale, shifts conflicting headers downward automatically, and keeps watermarks visible on opaque white-background PDFs via Multiply blend mode.

---

## Optional Command-Line Usage

You can also run the executable from Command Prompt or PowerShell:

```powershell
# Normal batch run (without waiting for Enter)
.\VisionPathologyBranding.exe --no-pause

# Adjust watermark opacity for a single run (0.0 to 1.0; default is 0.72)
.\VisionPathologyBranding.exe --opacity 0.60

# Force re-extraction of branding assets after replacing template\lab_template.pdf
.\VisionPathologyBranding.exe --refresh-assets
```

*(Replacing `template\lab_template.pdf` automatically triggers re-extraction on the next run.)*

---

## System Requirements

- Windows 10 or Windows 11 (64-bit)
- No Python installation required
- If Windows SmartScreen warns about an unrecognized app on first launch (unsigned executable), click **More info** → **Run anyway**.
- On a fresh Windows machine, if the executable reports a missing `VCRUNTIME140.dll`, install the official Microsoft Visual C++ 2015–2022 Redistributable (x64).

---

## Troubleshooting

- **"Template PDF not found"** – Ensure `template\lab_template.pdf` exists inside the same folder as `VisionPathologyBranding.exe`.
- **"Permission denied"** – Close any PDF viewer that currently has the target output file open and run again.
- **Password-protected / corrupted PDFs** – Check `logs\processing.log` for the exact filename and error reason.
- **No PDFs processed** – Verify the original `.pdf` files are placed directly inside the `input\` folder (not in subfolders).
