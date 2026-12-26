#!/usr/bin/env python3
"""
SnapPDF — turn any PDF into a PDF made only of images.

Every page is "photographed" (rendered to an image, just like a screenshot)
and placed into a brand-new PDF with the same page sizes. The result looks
identical, but it no longer contains selectable/copyable text, fonts, links,
form fields, annotations or metadata — just one image per page.

Usage:
    python3 snappdf.py                       # open the app window
    python3 snappdf.py file.pdf [...]        # command line
        --dpi 200          quality (72–600, default 200)
        --png              lossless images (bigger file)
        --jpeg-quality 85  JPEG quality (1–100)
        --password PW      password for protected PDFs
        --remove "1,3-5"   pages to leave out of the result
        --suffix vp        output becomes name_<suffix>.pdf (default: vp)
        -o out.pdf         output file name (single input only)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
from pathlib import Path

import fitz  # PyMuPDF

APP_NAME = "SnapPDF"
HERE = Path(__file__).resolve().parent
LOGO_PNG = HERE / "assets" / "logo_128.png"


# ─────────────────────────────── conversion ────────────────────────────────

class NeedsPassword(Exception):
    pass


DEFAULT_SUFFIX = "vp"


def clean_suffix(suffix: str | None) -> str:
    """User text -> safe file-name suffix. Empty means the default `vp`."""
    s = (suffix or "").strip().strip("_").replace("/", "-").replace(":", "-")
    return s or DEFAULT_SUFFIX


def default_output(src: Path, suffix: str | None = None) -> Path:
    """`report.pdf` -> `report_vp.pdf`, never overwriting an existing file."""
    sfx = clean_suffix(suffix)
    out = src.with_name(f"{src.stem}_{sfx}.pdf")
    n = 2
    while out.exists():
        out = src.with_name(f"{src.stem}_{sfx}_{n}.pdf")
        n += 1
    return out


def parse_pages(text: str, page_count: int | None = None) -> set[int]:
    """"1, 3-5 8" -> {0, 2, 3, 4, 7}  (1-based input, 0-based result)."""
    result: set[int] = set()
    for token in text.replace(",", " ").replace(";", " ").split():
        try:
            if "-" in token:
                a, b = token.split("-", 1)
                lo, hi = int(a), int(b)
                if lo > hi:
                    lo, hi = hi, lo
            else:
                lo = hi = int(token)
        except ValueError:
            raise ValueError(f"“{token}” is not a page number or range") from None
        if lo < 1:
            raise ValueError("page numbers start at 1")
        if page_count is not None and hi > page_count:
            raise ValueError(f"page {hi} doesn't exist (the PDF has {page_count} pages)")
        result.update(range(lo - 1, hi))
    return result


def rasterize_pdf(
    src: Path,
    dst: Path,
    dpi: int = 200,
    use_png: bool = False,
    jpeg_quality: int = 85,
    password: str | None = None,
    progress=None,
    skip: set[int] | None = None,
) -> int:
    """Render every page of `src` to an image and write a new PDF to `dst`.

    `skip` holds 0-based page numbers that are left out of the result.
    Returns the number of pages written. `progress(i, total)` is called after
    each page.
    """
    src_doc = fitz.open(src)
    try:
        if src_doc.needs_pass:
            if not password or not src_doc.authenticate(password):
                raise NeedsPassword(str(src))

        out_doc = fitz.open()
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        skip = skip or set()
        bad = sorted(p + 1 for p in skip if p >= src_doc.page_count)
        if bad:
            raise ValueError(f"page {bad[0]} doesn't exist "
                             f"(the PDF has {src_doc.page_count} pages)")
        keep = [i for i in range(src_doc.page_count) if i not in skip]
        if not keep:
            raise ValueError("all pages were removed — nothing left to save")
        total = len(keep)

        for done, i in enumerate(keep, start=1):
            page = src_doc[i]
            # page.rect already accounts for page rotation, and get_pixmap
            # renders the page exactly as it appears on screen -> a "screenshot".
            pix = page.get_pixmap(matrix=matrix, alpha=False, annots=True)
            if use_png:
                img = pix.tobytes("png")
            else:
                img = pix.tobytes("jpeg", jpg_quality=jpeg_quality)

            rect = page.rect
            new_page = out_doc.new_page(width=rect.width, height=rect.height)
            new_page.insert_image(new_page.rect, stream=img)
            pix = None  # free memory right away (big pages are heavy)

            if progress:
                progress(done, total)

        # Don't carry over any metadata (author, original tool, title, ...)
        out_doc.set_metadata({"producer": APP_NAME, "creator": APP_NAME})
        out_doc.save(dst, garbage=4, deflate=True)
        out_doc.close()
        return total
    finally:
        src_doc.close()


# ─────────────────────────────── command line ──────────────────────────────

def cli(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="snappdf", description="PDF -> image-only PDF")
    ap.add_argument("pdfs", nargs="+", type=Path)
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--png", action="store_true", help="lossless PNG images")
    ap.add_argument("--jpeg-quality", type=int, default=85)
    ap.add_argument("--password", default=None)
    ap.add_argument("--remove", default="", help='pages to leave out, e.g. "1,3-5"')
    ap.add_argument("--suffix", default=DEFAULT_SUFFIX, help="output name_<suffix>.pdf")
    ap.add_argument("-o", "--output", type=Path, default=None)
    a = ap.parse_args(argv)

    if a.output and len(a.pdfs) > 1:
        ap.error("-o can only be used with a single PDF")
    dpi = max(72, min(600, a.dpi))
    quality = max(1, min(100, a.jpeg_quality))
    try:
        skip = parse_pages(a.remove)
    except ValueError as e:
        ap.error(str(e))

    rc = 0
    for src in a.pdfs:
        dst = a.output or default_output(src, a.suffix)
        try:
            def prog(i, n):
                print(f"\r  {src.name}: page {i}/{n}", end="", flush=True)
            n = rasterize_pdf(src, dst, dpi, a.png, quality, a.password, prog, skip)
            print(f"\r✓ {src.name} -> {dst.name} ({n} pages)            ")
        except NeedsPassword:
            print(f"✗ {src.name}: password protected (use --password)")
            rc = 1
        except Exception as e:  # noqa: BLE001
            print(f"✗ {src.name}: {e}")
            rc = 1
    return rc


# ──────────────────────────────── app window ───────────────────────────────

def gui(initial_files: list[str] | None = None) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    PINK = "#FF5C8A"
    BG = "#FFF6F8"
    TEXT = "#3B2A4A"
    MUTED = "#8A7A93"
    FONT = "Helvetica Neue"

    root = tk.Tk()
    root.title(APP_NAME)
    root.configure(bg=BG)
    # Always use the light macOS look, so native buttons match the pink theme
    # even when the system is in dark mode.
    try:
        root.tk.call("::tk::unsupported::MacWindowStyle", "appearance", root, "aqua")
    except tk.TclError:
        pass
    root.minsize(540, 580)
    root.geometry("580x640")

    logo_img = None
    if LOGO_PNG.exists():
        logo_img = tk.PhotoImage(file=str(LOGO_PNG))
        root.iconphoto(True, logo_img)

    files: list[Path] = []
    removed: dict[Path, set[int]] = {}    # pages to leave out, per file (0-based)
    passwords: dict[Path, str] = {}       # remembered while the app is open
    busy = {"on": False}

    # ── header ──
    header = tk.Frame(root, bg=BG)
    header.pack(fill="x", padx=24, pady=(20, 8))
    if logo_img:
        tk.Label(header, image=logo_img, bg=BG).pack(side="left")
    titles = tk.Frame(header, bg=BG)
    titles.pack(side="left", padx=14)
    tk.Label(titles, text=APP_NAME, font=(FONT, 30, "bold"), fg=PINK, bg=BG).pack(anchor="w")
    tk.Label(titles, text="Every page becomes a picture.\nLooks the same — no text inside.",
             font=(FONT, 13), fg=MUTED, bg=BG, justify="left").pack(anchor="w")

    # ── file list ──
    box = tk.Frame(root, bg="#FFFFFF", highlightthickness=2,
                   highlightbackground="#FFD6E2", highlightcolor="#FFD6E2")
    box.pack(fill="both", expand=True, padx=24, pady=8)
    listbox = tk.Listbox(box, borderwidth=0, highlightthickness=0, bg="#FFFFFF",
                         fg=TEXT, selectbackground="#FFD6E2", selectforeground=TEXT,
                         font=(FONT, 13), activestyle="none", selectmode="extended")
    listbox.pack(fill="both", expand=True, padx=10, pady=10)
    empty_hint = tk.Label(box, text="📄  Click “Choose PDFs…” to get started\n\n"
                               "Tip: double-click a PDF in this list to remove pages",
                          fg=MUTED, bg="#FFFFFF", font=(FONT, 13))

    def refresh_list():
        listbox.delete(0, "end")
        for f in files:
            r = removed.get(f)
            extra = f"     ✂︎ removing {len(r)} page{'s' if len(r) != 1 else ''}" if r else ""
            listbox.insert("end", f"  {f.name}{extra}")
        update_preview()
        if files:
            empty_hint.place_forget()
        else:
            empty_hint.place(relx=0.5, rely=0.5, anchor="center")

    def add_files(paths):
        for p in paths:
            p = Path(p)
            if p.suffix.lower() == ".pdf" and p.exists() and p not in files:
                files.append(p)
        refresh_list()

    def choose():
        paths = filedialog.askopenfilenames(
            title="Choose one or more PDFs", filetypes=[("PDF files", "*.pdf")])
        add_files(paths)

    def remove_selected():
        for idx in reversed(listbox.curselection()):
            removed.pop(files.pop(idx), None)
        refresh_list()

    # ── page picker: click thumbnails to remove pages ──
    def open_page_picker(_event=None):
        sel = listbox.curselection()
        if not files:
            messagebox.showinfo(APP_NAME, "Add a PDF first.")
            return
        if not sel:
            if len(files) == 1:
                sel = (0,)
            else:
                messagebox.showinfo(APP_NAME, "Select a PDF in the list first.")
                return
        path = files[sel[0]]

        try:
            doc = fitz.open(path)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_NAME, f"Couldn't open {path.name}:\n{e}")
            return
        while doc.needs_pass and not doc.authenticate(passwords.get(path, "")):
            pw = simpledialog.askstring(
                APP_NAME, f"“{path.name}” is password protected.\nEnter the password:",
                show="•", parent=root)
            if pw is None:
                doc.close()
                return
            passwords[path] = pw

        n = doc.page_count
        marked = set(removed.get(path, set()))
        COLS, THUMB_W = 4, 140
        RED, RED_BG = "#E5484D", "#FFE3E5"

        win = tk.Toplevel(root)
        win.title(f"Pages — {path.name}")
        win.configure(bg=BG)
        win.update_idletasks()  # the window must exist before its look can be set
        try:
            win.tk.call("::tk::unsupported::MacWindowStyle", "appearance", win, "aqua")
        except tk.TclError:
            pass
        win.geometry("820x720")
        win.minsize(500, 400)
        win.transient(root)
        win.grab_set()

        tk.Label(win, text="Click the pages you want to remove", bg=BG, fg=TEXT,
                 font=(FONT, 16, "bold")).pack(anchor="w", padx=20, pady=(16, 0))
        count_lbl = tk.Label(win, bg=BG, fg=MUTED, font=(FONT, 12))
        count_lbl.pack(anchor="w", padx=20)

        typed = tk.Frame(win, bg=BG)
        typed.pack(fill="x", padx=20, pady=(8, 6))
        tk.Label(typed, text="Or type pages to remove:", bg=BG, fg=TEXT,
                 font=(FONT, 12)).pack(side="left")
        typed_var = tk.StringVar()
        typed_entry = ttk.Entry(typed, textvariable=typed_var, width=16)
        typed_entry.pack(side="left", padx=6)
        tk.Label(typed, text="e.g. 1, 3-5", bg=BG, fg=MUTED,
                 font=(FONT, 11, "italic")).pack(side="left")

        # Scrollable grid of thumbnails
        outer = tk.Frame(win, bg="#FFFFFF", highlightthickness=2,
                         highlightbackground="#FFD6E2")
        outer.pack(fill="both", expand=True, padx=20, pady=6)
        canvas = tk.Canvas(outer, bg="#FFFFFF", highlightthickness=0)
        vbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        grid = tk.Frame(canvas, bg="#FFFFFF")
        canvas.create_window((0, 0), window=grid, anchor="nw")
        grid.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta, "units"))

        cells, images = [], []

        def paint(i):
            cell, img_lbl, num_lbl = cells[i]
            if i in marked:
                cell.config(bg=RED_BG, highlightbackground=RED)
                num_lbl.config(text=f"✕  page {i + 1}", fg=RED, bg=RED_BG)
                img_lbl.config(bg=RED_BG)
            else:
                cell.config(bg="#FFFFFF", highlightbackground="#EEE3E8")
                num_lbl.config(text=f"page {i + 1}", fg=MUTED, bg="#FFFFFF")
                img_lbl.config(bg="#FFFFFF")

        def update_count():
            keep = n - len(marked)
            count_lbl.config(
                text=f"{n} pages · removing {len(marked)} · keeping {keep}",
                fg=RED if keep == 0 else MUTED)

        def toggle(i):
            marked.symmetric_difference_update({i})
            paint(i)
            update_count()

        for i in range(n):
            cell = tk.Frame(grid, bg="#FFFFFF", highlightthickness=3,
                            highlightbackground="#EEE3E8", cursor="hand2")
            cell.grid(row=i // COLS, column=i % COLS, padx=8, pady=8, sticky="n")
            img_lbl = tk.Label(cell, text="…", width=18, height=10, bg="#FFFFFF", fg=MUTED)
            img_lbl.pack(padx=4, pady=(4, 0))
            num_lbl = tk.Label(cell, font=(FONT, 12), bg="#FFFFFF")
            num_lbl.pack(pady=(2, 4))
            for w in (cell, img_lbl, num_lbl):
                w.bind("<Button-1>", lambda e, i=i: toggle(i))
            cells.append((cell, img_lbl, num_lbl))
            paint(i)

        def render(start=0):
            """Draw thumbnails a few at a time so the window stays responsive."""
            if not win.winfo_exists() or doc.is_closed:
                return
            for i in range(start, min(start + 4, n)):
                page = doc[i]
                z = THUMB_W / max(page.rect.width, 1)
                pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
                img = tk.PhotoImage(data=pix.tobytes("ppm"))
                images.append(img)  # keep a reference, or Tk drops the image
                cells[i][1].config(image=img, text="", width=0, height=0)
            if start + 4 < n:
                win.after(1, render, start + 4)

        def apply_typed(_event=None):
            try:
                pages = parse_pages(typed_var.get(), n)
            except ValueError as e:
                messagebox.showwarning(APP_NAME, str(e), parent=win)
                return
            marked.clear()
            marked.update(pages)
            for i in range(n):
                paint(i)
            update_count()

        def select_none():
            marked.clear()
            for i in range(n):
                paint(i)
            update_count()

        ttk.Button(typed, text="Apply", command=apply_typed).pack(side="left", padx=6)
        typed_entry.bind("<Return>", apply_typed)

        def close():
            doc.close()
            win.grab_release()
            win.destroy()

        def save():
            if len(marked) >= n:
                messagebox.showwarning(APP_NAME, "You can't remove every page.", parent=win)
                return
            if marked:
                removed[path] = set(marked)
            else:
                removed.pop(path, None)
            refresh_list()
            close()

        bottom = tk.Frame(win, bg=BG)
        bottom.pack(fill="x", padx=20, pady=(6, 16))
        ttk.Button(bottom, text="Keep all pages", command=select_none).pack(side="left")
        save_btn = tk.Label(bottom, text="Done", bg=PINK, fg="white",
                            font=(FONT, 14, "bold"), padx=26, pady=8, cursor="hand2")
        save_btn.pack(side="right")
        save_btn.bind("<Button-1>", lambda e: save())
        ttk.Button(bottom, text="Cancel", command=close).pack(side="right", padx=10)
        win.protocol("WM_DELETE_WINDOW", close)

        update_count()
        win.after(10, render)

    listbox.bind("<Double-Button-1>", open_page_picker)

    row = tk.Frame(root, bg=BG)
    row.pack(fill="x", padx=24)
    ttk.Button(row, text="Choose PDFs…", command=choose).pack(side="left")
    ttk.Button(row, text="Remove pages…", command=open_page_picker).pack(side="left", padx=6)
    ttk.Button(row, text="Remove file", command=remove_selected).pack(side="left")

    # ── settings ──
    settings = tk.Frame(root, bg=BG)
    settings.pack(fill="x", padx=24, pady=(14, 4))

    def radio(parent, text, var, value):
        return tk.Radiobutton(parent, text=text, variable=var, value=value, bg=BG, fg=TEXT,
                              activebackground=BG, font=(FONT, 12))

    tk.Label(settings, text="Quality:", bg=BG, fg=TEXT,
             font=(FONT, 13, "bold")).grid(row=0, column=0, sticky="w")
    dpi_var = tk.IntVar(value=200)
    for c, (val, label) in enumerate([(100, "Low"), (150, "Normal"),
                                      (200, "Good"), (300, "Best")], start=1):
        radio(settings, f"{label} ({val} dpi)", dpi_var, val).grid(
            row=0, column=c, sticky="w", padx=(4, 0))

    tk.Label(settings, text="Format:", bg=BG, fg=TEXT,
             font=(FONT, 13, "bold")).grid(row=1, column=0, sticky="w", pady=(6, 0))
    png_var = tk.BooleanVar(value=False)
    radio(settings, "JPEG (small file)", png_var, False).grid(
        row=1, column=1, columnspan=2, sticky="w", padx=(4, 0), pady=(6, 0))
    radio(settings, "PNG (perfect, big file)", png_var, True).grid(
        row=1, column=3, columnspan=2, sticky="w", padx=(4, 0), pady=(6, 0))

    tk.Label(settings, text="Suffix:", bg=BG, fg=TEXT,
             font=(FONT, 13, "bold")).grid(row=2, column=0, sticky="w", pady=(10, 0))
    suffix_var = tk.StringVar(value="")
    sfx_row = tk.Frame(settings, bg=BG)
    sfx_row.grid(row=2, column=1, columnspan=4, sticky="w", padx=(4, 0), pady=(10, 0))
    tk.Label(sfx_row, text="name_", bg=BG, fg=MUTED, font=(FONT, 12)).pack(side="left")
    ttk.Entry(sfx_row, textvariable=suffix_var, width=14).pack(side="left")
    tk.Label(sfx_row, text=".pdf", bg=BG, fg=MUTED, font=(FONT, 12)).pack(side="left")
    sfx_preview = tk.Label(sfx_row, bg=BG, fg=MUTED, font=(FONT, 11, "italic"))
    sfx_preview.pack(side="left", padx=(10, 0))

    def update_preview(*_):
        name = files[0].stem if files else "name"
        sfx_preview.config(text=f"→ {name}_{clean_suffix(suffix_var.get())}.pdf")

    suffix_var.trace_add("write", update_preview)

    # ── progress + big button ──
    progress = ttk.Progressbar(root, mode="determinate")
    progress.pack(fill="x", padx=24, pady=(12, 4))
    status = tk.Label(root, text="", bg=BG, fg=MUTED, font=(FONT, 12))
    status.pack(padx=24, anchor="w")

    # A Label used as a button, because native macOS buttons ignore colors.
    go = tk.Label(root, text="✨  Snap it!", bg=PINK, fg="white",
                  font=(FONT, 16, "bold"), padx=28, pady=12, cursor="hand2")
    go.pack(pady=(10, 22))

    def set_status(text):
        root.after(0, lambda: status.config(text=text))

    def set_progress(value, maximum):
        root.after(0, lambda: progress.config(value=value, maximum=maximum))

    def ask_password(name):
        """Ask for the password on the main thread (Tk isn't thread-safe)."""
        result = {}
        ev = threading.Event()

        def ask():
            result["pw"] = simpledialog.askstring(
                APP_NAME, f"“{name}” is password protected.\nEnter the password:",
                show="•", parent=root)
            ev.set()

        root.after(0, ask)
        ev.wait()
        return result["pw"]

    def worker(jobs, dpi, use_png, suffix, skips):
        done, errors = [], []
        for k, src in enumerate(jobs, start=1):
            dst = default_output(src, suffix)
            prefix = f"[{k}/{len(jobs)}] {src.name}"

            def prog(i, n, prefix=prefix):
                set_progress(i, n)
                set_status(f"{prefix} — page {i} of {n}")

            password = passwords.get(src)
            while True:
                try:
                    rasterize_pdf(src, dst, dpi, use_png, 85, password, prog,
                                  skips.get(src))
                    done.append(dst)
                    break
                except NeedsPassword:
                    password = ask_password(src.name)
                    if password is not None:
                        passwords[src] = password
                    if password is None:
                        errors.append(f"{src.name}: cancelled (password)")
                        break
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{src.name}: {e}")
                    break
        root.after(0, lambda: finish(done, errors))

    def finish(done, errors):
        busy["on"] = False
        go.config(bg=PINK, text="✨  Snap it!")
        set_status(f"Done! {len(done)} PDF(s) created." if done else "Nothing was created.")
        if errors:
            messagebox.showwarning(APP_NAME, "Some files failed:\n\n" + "\n".join(errors))
        if done:
            names = "\n".join(f"• {d.name}" for d in done)
            if messagebox.askyesno(APP_NAME, f"All done! 🎉\n\n{names}\n\nShow in Finder?"):
                subprocess.run(["open", "-R", str(done[0])])

    def start(_event=None):
        if busy["on"]:
            return
        if not files:
            choose()
            if not files:
                return
        busy["on"] = True
        go.config(bg="#C9A9B6", text="Working…")
        threading.Thread(target=worker, args=(list(files), dpi_var.get(), png_var.get(),
                                                suffix_var.get(),
                                                {k: set(v) for k, v in removed.items()}),
                         daemon=True).start()

    go.bind("<Button-1>", start)
    go.bind("<Enter>", lambda e: busy["on"] or go.config(bg="#FF3F75"))
    go.bind("<Leave>", lambda e: busy["on"] or go.config(bg=PINK))

    # PDFs dropped on the Dock icon / "Open With → SnapPDF"
    try:
        root.createcommand("::tk::mac::OpenDocument", lambda *paths: add_files(paths))
    except tk.TclError:
        pass

    add_files(initial_files or [])
    refresh_list()
    root.lift()
    root.attributes("-topmost", True)
    root.after(300, lambda: root.attributes("-topmost", False))
    root.mainloop()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-psn_")]  # macOS adds -psn_*
    if os.environ.get("SNAPPDF_GUI") or not args:
        gui(args)          # launched from SnapPDF.app (or with no arguments)
    else:
        sys.exit(cli(args))
