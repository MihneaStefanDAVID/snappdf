<img src="assets/logo.png" width="112" alt="SnapPDF logo">

# SnapPDF

**Turns a PDF into one made only of pictures. It looks the same, but there is no text inside to select or copy.**

SnapPDF takes a "photo" of every page and puts the photos into a new PDF with the same page sizes.

## What it removes, and what it doesn't

- **Removed:** selectable text, fonts, links, form fields, annotations as editable objects, and metadata such as author and title.
- **Kept:** everything you can *see*, including visible annotations.
- **Not a redaction tool:** anything visible on the page can still be read, or recovered with text recognition (OCR).

## Features

- Convert several PDFs at once
- Leave pages out by clicking their thumbnails or typing `1, 3-5`
- Four quality levels, from 100 to 300 dpi
- JPEG for small files or PNG for lossless images
- Opens password-protected PDFs if you know the password (**the new file is not password-protected**)
- Never overwrites: `report.pdf` becomes `report_vp.pdf`, then `report_vp_2.pdf`; you can change the `vp` suffix
- Works entirely on your Mac; nothing is uploaded

## Using the app

1. Click **Choose PDFs…**
2. Optional: double-click a file to remove pages.
3. Click **✨ Snap it!** The new PDF appears next to the original.

## Requirements

- macOS 11 or newer on Apple Silicon
- Python 3.11 from [python.org](https://www.python.org/downloads/) (the app looks for it in `/Library/Frameworks/Python.framework/Versions/3.11`)

```bash
/Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pip install -r requirements.txt
./build.sh
open dist/SnapPDF.app
```

If the app doesn't open, check `~/Library/Logs/SnapPDF.log`.

## Command line

```bash
python3 snappdf.py report.pdf
python3 snappdf.py report.pdf --dpi 300 --png --remove "1,3-5" -o clean.pdf
```

Unlike the default naming, `-o` replaces a file that already has that name.

## Files

| File | Purpose |
| --- | --- |
| `snappdf.py` | Conversion, command line and app window (PyMuPDF + Tkinter) |
| `app/` | Launcher, icon and app metadata |
| `build.sh` | Puts everything together into `dist/SnapPDF.app` |
