"""Odin manual as a nicely formatted PDF, zero dependencies.

The manual text lives in nextsteps.MANUAL (single source: terminal
`odin manual`, docs/MANUAL.md and this PDF never drift). This module
renders that text into a real PDF with a small built-in writer:
dark/gold ODIN header, quick-map table, the 10 steps, finished
checklist and page numbers. No reportlab/fpdf needed, so it works
on a weak laptop exactly like the rest of Odin.
"""
import os
import re
import textwrap
from pathlib import Path

# A4 in points.
PAGE_W, PAGE_H = 595.28, 841.89
MARGIN = 48
CONTENT_W = PAGE_W - 2 * MARGIN

DARK = (0.07, 0.07, 0.09)
GOLD = (0.98, 0.78, 0.16)
GOLD_DARK = (0.62, 0.45, 0.02)
INK = (0.13, 0.13, 0.15)
GREY = (0.42, 0.42, 0.45)
ROW_ALT = (0.97, 0.95, 0.89)

# Helvetica average character widths (per 1000 units) are close enough
# with a conservative factor; wrapping uses textwrap on characters.
_CHAR_W = {" ": 0.28, "i": 0.28, "l": 0.28, "j": 0.28, "f": 0.30,
           "t": 0.33, "r": 0.36, "m": 0.86, "w": 0.80, "M": 0.86,
           "W": 0.94, ".": 0.28, ",": 0.28, ":": 0.28, ";": 0.28,
           "'": 0.24, '"': 0.36, "-": 0.36, "(": 0.33, ")": 0.33,
           "/": 0.28, "[": 0.28, "]": 0.28}


def _text_width(text, size, bold=False):
    w = 0.0
    for ch in text:
        if ch in _CHAR_W:
            w += _CHAR_W[ch]
        elif ch.isupper() or ch.isdigit():
            w += 0.62
        else:
            w += 0.52
    return w * size * (1.04 if bold else 1.0)


def _wrap(text, size, width, bold=False, first_indent=0):
    """Greedy word wrap by measured width; long words are hard-split."""
    width = max(10.0, float(width or 0))
    first_indent = max(0.0, min(float(first_indent or 0), width - 10.0))
    lines, cur, avail = [], "", width - first_indent
    for word in text.split():
        while _text_width(word, size, bold) > width:
            cut = max(1, int(len(word) * width /
                             _text_width(word, size, bold)))
            if cur:
                lines.append(cur)
                cur, avail = "", width
            lines.append(word[:cut])
            word = word[cut:]
        trial = f"{cur} {word}".strip()
        if cur and _text_width(trial, size, bold) > avail:
            lines.append(cur)
            cur, avail = word, width
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines or [""]


def _esc(text):
    text = (text.replace("\u2014", "-").replace("\u2013", "-")
            .replace("\u2019", "'").replace("\u201c", '"')
            .replace("\u201d", '"').replace("\u2022", "-")
            .replace("\u2192", "->"))
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


class _Page:
    def __init__(self):
        self.ops = []

    def rect(self, x, y, w, h, color):
        self.ops.append(
            f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
            f"{x:.1f} {y:.1f} {w:.1f} {h:.1f} re f")

    def line(self, x1, y1, x2, y2, color, width=1.0):
        self.ops.append(
            f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG "
            f"{width:.1f} w {x1:.1f} {y1:.1f} m {x2:.1f} {y2:.1f} l S")

    def text(self, x, y, s, size=10.5, bold=False, color=INK):
        font = "F2" if bold else "F1"
        self.ops.append(
            f"BT /{font} {size:.1f} Tf "
            f"{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
            f"{x:.1f} {y:.1f} Td ({_esc(s)}) Tj ET")

    def stream(self):
        return "\n".join(self.ops).encode("latin-1", "replace")


class _Doc:
    """Flow layout: header on page 1, footer + page number on all."""

    def __init__(self, title, subtitle):
        self.title, self.subtitle = title, subtitle
        self.pages = []
        self.page = None
        self.y = 0
        self._new_page(first=True)

    def _new_page(self, first=False):
        self.page = _Page()
        self.pages.append(self.page)
        if first:
            self.page.rect(0, PAGE_H - 118, PAGE_W, 118, DARK)
            self.page.rect(0, PAGE_H - 124, PAGE_W, 6, GOLD)
            self.page.text(MARGIN, PAGE_H - 62, "ODIN", 34, True, GOLD)
            self.page.text(MARGIN, PAGE_H - 86,
                           "make your own AI", 12, False,
                           (0.92, 0.92, 0.92))
            self.page.text(MARGIN, PAGE_H - 106, self.subtitle, 10.5,
                           False, (0.75, 0.75, 0.75))
            self.y = PAGE_H - 152
        else:
            self.page.rect(0, PAGE_H - 34, PAGE_W, 34, DARK)
            self.page.rect(0, PAGE_H - 38, PAGE_W, 4, GOLD)
            self.page.text(MARGIN, PAGE_H - 24, "ODIN manual", 11,
                           True, GOLD)
            self.page.text(PAGE_W - MARGIN - 150, PAGE_H - 24,
                           "when to select which option", 9, False,
                           (0.8, 0.8, 0.8))
            self.y = PAGE_H - 66

    def _need(self, height):
        if self.y - height < MARGIN + 14:
            self._new_page()

    def heading(self, text):
        self._need(34)
        self.y -= 10
        self.page.text(MARGIN, self.y, text, 14, True, GOLD_DARK)
        self.y -= 6
        self.page.line(MARGIN, self.y, PAGE_W - MARGIN, self.y,
                       GOLD, 1.6)
        self.y -= 16

    def para(self, text, size=10.5, bold_prefix=None, indent=0,
             space_after=5, color=INK):
        if bold_prefix:
            # Bold label, then wrapped remainder on following lines.
            self._need(15)
            self.page.text(MARGIN + indent, self.y, bold_prefix,
                           size, True, INK)
            pw = _text_width(bold_prefix, size, True) + 9
            lines = _wrap(text, size, CONTENT_W - indent - pw)
            first = lines[0] if lines else ""
            if first:
                self.page.text(MARGIN + indent + pw, self.y, first,
                               size, False, color)
            self.y -= 14.5
            for extra in lines[1:]:
                self._need(15)
                self.page.text(MARGIN + indent + 14, self.y, extra,
                               size, False, color)
                self.y -= 14.5
            self.y -= space_after - 4
            return
        for ln in _wrap(text, size, CONTENT_W - indent):
            self._need(15)
            self.page.text(MARGIN + indent, self.y, ln, size,
                           False, color)
            self.y -= 14.5
        self.y -= space_after

    def bullet(self, text):
        lines = _wrap(text, 10.5, CONTENT_W - 18)
        for i, ln in enumerate(lines):
            self._need(15)
            if i == 0:
                self.page.text(MARGIN + 2, self.y, "-", 10.5, True,
                               GOLD_DARK)
            self.page.text(MARGIN + 16, self.y, ln, 10.5)
            self.y -= 14.5
        self.y -= 2

    def checklist(self, text):
        lines = _wrap(text, 10.5, CONTENT_W - 26)
        for i, ln in enumerate(lines):
            self._need(16)
            if i == 0:
                self.page.rect(MARGIN + 2, self.y - 1, 10, 10,
                               (1, 1, 1))
                self.page.ops.append(
                    f"{GOLD_DARK[0]:.3f} {GOLD_DARK[1]:.3f} "
                    f"{GOLD_DARK[2]:.3f} RG 1.1 w "
                    f"{MARGIN + 2:.1f} {self.y - 1:.1f} 10 10 re S")
            self.page.text(MARGIN + 22, self.y, ln, 10.5)
            self.y -= 15
        self.y -= 3

    def table_row(self, num, label, when, alt=False):
        num_w, label_w = 30, 205
        when_w = CONTENT_W - num_w - label_w
        label_lines = _wrap(label, 9.8, label_w - 8, bold=True)
        when_lines = _wrap(when, 9.8, when_w - 8)
        rows = max(len(label_lines), len(when_lines))
        height = rows * 12.5 + 7
        self._need(height + 2)
        top = self.y + 11
        if alt:
            self.page.rect(MARGIN, top - height, CONTENT_W, height,
                            ROW_ALT)
        self.page.text(MARGIN + 4, self.y, num, 11, True, GOLD_DARK)
        ly = self.y
        for ln in label_lines:
            self.page.text(MARGIN + num_w, ly, ln, 9.8, True)
            ly -= 12.5
        wy = self.y
        for ln in when_lines:
            self.page.text(MARGIN + num_w + label_w, wy, ln, 9.8)
            wy -= 12.5
        self.y = top - height - 3
        self.page.line(MARGIN, self.y + 2, PAGE_W - MARGIN,
                       self.y + 2, (0.88, 0.86, 0.78), 0.6)

    def finish(self):
        total = len(self.pages)
        for i, page in enumerate(self.pages, 1):
            page.line(MARGIN, 40, PAGE_W - MARGIN, 40,
                      (0.85, 0.83, 0.75), 0.7)
            page.text(MARGIN, 27,
                      "Odin - make your own AI. Teacher APIs train "
                      "only; your AI answers offline.", 8, False, GREY)
            label = f"Page {i} of {total}"
            page.text(PAGE_W - MARGIN - _text_width(label, 8), 27,
                      label, 8, False, GREY)
        return self.pages


def _parse_manual(manual):
    """Split MANUAL into (intro, quick-map rows, [(heading, [lines])])."""
    intro, rows, sections = [], [], []
    mode, current = "intro", None
    buf = []

    def flush():
        nonlocal buf
        if mode == "intro" and buf:
            intro.append(" ".join(buf))
        elif mode == "section" and current is not None and buf:
            current[1].append(" ".join(buf))
        buf = []

    for raw in manual.splitlines():
        line = raw.strip()
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            flush()
            title = line[3:].strip()
            if title.lower().startswith("quick map"):
                mode, current = "map", None
            else:
                mode = "section"
                current = (title, [])
                sections.append(current)
            continue
        if not line:
            flush()
            continue
        if mode == "section" and buf and (
                buf[0].startswith("[ ]") or line.startswith("[ ]") or _LABEL_RE.match(line)
                or re.match(r"^\d{3,5}\s*=", line)
                or line.startswith("odin ")):
            flush()
        if mode == "map":
            m = re.match(r"^(\d+)\.\s+(.*?)\s+-\s+select\s+(.*)$", line)
            if m:
                rows.append((m.group(1), m.group(2),
                             "Select " + m.group(3)))
                continue
            m = re.match(r"^(\d+)\.\s+(.*)$", line)
            if m:
                rows.append((m.group(1), m.group(2), ""))
                continue
        buf.append(line)
    flush()
    return intro, rows, sections


_LABEL_RE = re.compile(
    r"^(Situation|Select|What happens|Done when|Next step|"
    r"Topic tip|Model tip|How many links\?|Your own notes/PDFs|"
    r"If it fails|If answers are weak|Common mistake|"
    r"Old adapter downloaded but not merged\?|Job running or stuck\?|"
    r"Deeper proof, run these commands|Online 24x7[^:]*|Warning|"
    r"Deployed AI \([^)]*\)|Local AI \([^)]*\)|"
    r"Account/keys problem\?)\s*:\s*(.*)$")


def render_manual_pdf(manual, out_path):
    """Render nextsteps.MANUAL text to out_path. Returns page count."""
    intro, rows, sections = _parse_manual(manual)
    doc = _Doc("Odin manual",
               "When to select which option, step by step - "
               "start here (recommended)")
    for para in intro:
        doc.para(para, size=11, space_after=7)
    if rows:
        doc.heading("Quick map - the main menu (type odin, then a number)")
        for i, (num, label, when) in enumerate(rows):
            doc.table_row(num, label, when, alt=bool(i % 2))
        doc.y -= 6
    for title, paras in sections:
        doc.heading(title)
        for para in paras:
            if para.startswith("[ ]"):
                doc.checklist(para[3:].strip())
                continue
            m = _LABEL_RE.match(para)
            if m:
                doc.para(m.group(2), bold_prefix=m.group(1) + ":")
            elif re.match(r"^\d{3,5}\s*=", para):
                doc.bullet(para)
            elif para.startswith("odin ") or "  odin " in para[:40]:
                doc.para(para, indent=14, color=GREY)
            else:
                doc.para(para)
    pages = doc.finish()
    _write_pdf(pages, Path(out_path))
    return len(pages)


def _write_pdf(pages, out_path):
    objects = []  # bytes per object, 1-based

    def add(body):
        objects.append(body if isinstance(body, bytes)
                       else body.encode("latin-1"))
        return len(objects)

    font1 = add("<< /Type /Font /Subtype /Type1 "
                "/BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font2 = add("<< /Type /Font /Subtype /Type1 "
                "/BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    page_ids = []
    content_ids = []
    for page in pages:
        stream = page.stream()
        cid = add(b"<< /Length " + str(len(stream)).encode() +
                  b" >>\nstream\n" + stream + b"\nendstream")
        content_ids.append(cid)
        page_ids.append(None)  # filled after Pages object exists
    pages_id = len(objects) + len(pages) + 1
    for i, cid in enumerate(content_ids):
        pid = add(
            f"<< /Type /Page /Parent {pages_id} 0 R "
            f"/MediaBox [0 0 {PAGE_W:.0f} {PAGE_H:.0f}] "
            f"/Resources << /Font << /F1 {font1} 0 R /F2 {font2} 0 R >> >> "
            f"/Contents {cid} 0 R >>")
        page_ids[i] = pid
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    real_pages_id = add(f"<< /Type /Pages /Kids [{kids}] "
                        f"/Count {len(pages)} >>")
    assert real_pages_id == pages_id
    info_id = add("<< /Title (Odin Manual - when to select which "
                  "option) /Author (Odin) /Creator (Odin) >>")
    catalog_id = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} "
            f"/Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.write_bytes(bytes(out))
    os.replace(tmp, out_path)


def manual_pdf_path():
    """Where the manual PDF is saved: Downloads, else Documents/home.

    ODIN_MANUAL_DIR overrides (tests, servers)."""
    override = os.getenv("ODIN_MANUAL_DIR")
    if override:
        return Path(override).expanduser() / "Odin-Manual.pdf"
    home = Path.home()
    for name in ("Downloads", "Documents"):
        folder = home / name
        if folder.is_dir():
            return folder / "Odin-Manual.pdf"
    return home / "Odin-Manual.pdf"
