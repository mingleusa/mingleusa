#!/usr/bin/env python3
"""Build Jordan_Mingle_Resume.pdf from RESUME.md.

    python3 scripts/resume_pdf.py
    python3 scripts/resume_pdf.py tailored/<job>/resume.md tailored/<job>/Jordan_Mingle_Resume_<Job>.pdf

Turns RESUME.md into a one-page printable HTML page and prints it to PDF with headless
Google Chrome. Only the Markdown that RESUME.md uses is handled: the name, the contact line,
section headings, the skills table, job and project entries, bullets and paragraphs.

The PDF is laid out for applicant tracking systems: the skills table becomes one line per
category, and each job's dates come right after its title in the text, so a parser keeps
them together. The script checks that order with pdftotext when it is installed.
"""

import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "RESUME.md"
OUTPUT = ROOT / "Jordan_Mingle_Resume.pdf"
FONTS = ROOT.parent / "fonts" / "Lato"  # ../fonts/Lato in the assets folder; falls back to Noto Sans
DATES = re.compile(r"^_((?:19|20)\d\d(?:\s*-\s*(?:(?:19|20)\d\d|Present))?)_$")  # "2018 - 2021", "2021 - Present" or "2008"

CSS = """
@page { size: Letter; margin: 0.4in 0.5in; }
* { box-sizing: border-box; }
body { margin: 0; font-family: Lato, "Noto Sans", sans-serif; font-size: 9.4pt; line-height: 1.2; color: #111; }
a { color: inherit; text-decoration: none; }
h1 { font-size: 22pt; font-weight: 900; margin: 0 0 2pt; }
.contact { font-size: 8.8pt; margin: 0 0 6pt; }
h2 { font-size: 10pt; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase;
     border-bottom: 1px solid #555; padding-bottom: 2pt; margin: 7pt 0 3pt; }
.entry { display: flex; justify-content: space-between; gap: 12pt; margin: 4pt 0 1pt; }
.entry h3 { font-size: 10pt; font-weight: 700; margin: 0; }
.entry .date { white-space: nowrap; }
.entry.project { justify-content: flex-start; align-items: baseline; }
.sub { font-style: italic; font-size: 0.95em; }
p { margin: 0 0 2pt; }
ul { margin: 0 0 2pt; padding-left: 14pt; }
li { margin: 0 0 1pt; }
.skills p { margin-bottom: 1.5pt; }
"""


def font_faces() -> str:
    faces = []
    for weight, style, name in [(400, "normal", "Regular"), (400, "italic", "Italic"),
                                (700, "normal", "Bold"), (900, "normal", "Black")]:
        path = FONTS / f"Lato-{name}.ttf"
        if path.exists():
            faces.append(f'@font-face {{ font-family: Lato; font-weight: {weight}; font-style: {style}; '
                         f'src: url("{path.as_uri()}"); }}')
    return "\n".join(faces)


def inline(text: str, show_urls: bool = False) -> str:
    """Escape the text, then apply links, bold and italics."""
    out = html.escape(text, quote=False)
    out = re.sub(r"&lt;([^\s&]+@[^\s&]+)&gt;", r'<a href="mailto:\1">\1</a>', out)

    def link(match: re.Match) -> str:
        label, url = match.group(1), match.group(2)
        if show_urls:  # on paper a link is only its text, so print where it goes
            label = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
        return f'<a href="{html.escape(url)}">{label}</a>'

    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![\w/])_(.+?)_(?![\w/])", r"<em>\1</em>", out)
    return out


def cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


def skills_table(rows: list[str]) -> str:
    """One line per column: 'Frontend: Svelte, SvelteKit, ...'."""
    header = [re.sub(r"\*", "", cell) for cell in cells(rows[0])]
    body = [cells(row) for row in rows[2:]]  # rows[1] is the |---| separator
    lines = []
    for col, name in enumerate(header):
        items = [row[col] for row in body if col < len(row) and row[col] not in ("", "-")]
        lines.append(f"<p><strong>{html.escape(name)}:</strong> {inline(', '.join(items))}</p>")
    return '<div class="skills">' + "".join(lines) + "</div>"


def convert(markdown: str) -> str:
    lines = [line.rstrip() for line in markdown.splitlines()]
    parts: list[str] = []
    bullets: list[str] = []
    title = "Resume"
    i = 0

    def flush() -> None:
        if bullets:
            parts.append("<ul>" + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    while i < len(lines):
        line = lines[i].strip()
        if not line or line == "---" or line.startswith("<img") or OUTPUT.name in line:  # the banner and the link to this PDF
            flush()
        elif line.startswith("- "):
            bullets.append(inline(line[2:]))
        else:
            flush()
            if line.startswith("# "):
                title = line[2:].strip()
                parts.append(f"<h1>{inline(title)}</h1>")
                # The first paragraph after the name is the headline and contact line.
                i += 1
                while i < len(lines) and not lines[i].strip():
                    i += 1
                parts.append(f'<p class="contact">{inline(lines[i].strip(), show_urls=True)}</p>')
            elif line.startswith("## "):
                parts.append(f"<h2>{inline(line[3:])}</h2>")
            elif line.startswith("### "):
                heading = inline(line[4:]).replace("<strong>", "").replace("</strong>", "")
                # The next non-blank line is either the dates (jobs) or a details line (projects).
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                nxt = lines[j].strip() if j < len(lines) else ""
                dates = DATES.match(nxt)
                if dates:
                    parts.append(f'<div class="entry"><h3>{heading}</h3>'
                                 f'<span class="date">{html.escape(dates.group(1))}</span></div>')
                    i = j
                elif nxt.startswith("_") and nxt.endswith("_"):
                    parts.append(f'<div class="entry project"><h3>{heading}</h3>'
                                 f'<span class="sub">{inline(nxt[1:-1])}</span></div>')
                    i = j
                else:
                    parts.append(f'<div class="entry"><h3>{heading}</h3></div>')
            elif line.startswith("|"):
                rows = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    rows.append(lines[i])
                    i += 1
                parts.append(skills_table(rows))
                continue
            else:
                parts.append(f"<p>{inline(line)}</p>")
        i += 1
    flush()

    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f"<title>{html.escape(title)} - Resume</title>"
            f"<style>{font_faces()}{CSS}</style></head><body>{''.join(parts)}</body></html>")


def check(pdf: Path) -> None:
    """Fail when a parser reading the PDF's raw text would see a job's dates away from its title."""
    if not shutil.which("pdftotext"):
        print("pdftotext not installed; skipped the reading-order check")
        return
    raw = subprocess.run(["pdftotext", "-raw", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    pages = raw.count("\f") + (0 if raw.endswith("\f") else 1)
    first = next((line for line in raw.splitlines() if line.strip()), "")
    if DATES.match(f"_{first.strip()}_"):
        sys.exit(f"Reading-order check failed: the PDF text starts with dates ({first.strip()})")
    for match in re.finditer(r"^### \*\*(.+?)\*\*.*\n+_((?:19|20)\d\d(?:\s*-\s*\S+)?)_", SOURCE.read_text(), re.M):
        role, dates = match.group(1), match.group(2)
        if not re.search(re.escape(role) + r"[^\n]*\s+" + re.escape(dates), raw):
            sys.exit(f"Reading-order check failed: '{dates}' does not follow '{role}' in the PDF text")
    print(f"Reading order OK: every job's dates follow its title ({pages} page{'s' if pages != 1 else ''})")


def main() -> None:
    global SOURCE, OUTPUT
    if len(sys.argv) == 3:  # a tailored resume: resume_pdf.py tailored/<job>/resume.md tailored/<job>/Name.pdf
        SOURCE, OUTPUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    elif len(sys.argv) != 1:
        sys.exit("Usage: resume_pdf.py [SOURCE.md OUTPUT.pdf]")
    chrome = next((c for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
    if not chrome:
        sys.exit("Google Chrome or Chromium is needed to print the PDF")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "resume.html"
        page.write_text(convert(SOURCE.read_text()), encoding="utf-8")
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={OUTPUT}", page.as_uri()],
                       check=True, capture_output=True)
    print(f"Wrote {OUTPUT.relative_to(ROOT) if OUTPUT.is_relative_to(ROOT) else OUTPUT}")
    check(OUTPUT)


if __name__ == "__main__":
    main()
