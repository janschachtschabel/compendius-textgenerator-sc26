"""Render the services guide (main page and chapters) as light HTML pages, for reading outside GitHub.

Run from the repository root after changing the guide:

    .venv/Scripts/python docs/uebergabe/leitfaden_html.py

Writes docs/uebergabe/leitfaden-html/. Links between guide pages point to the HTML pages, links to other repository
files point to GitHub, images point to docs/uebergabe/bilder (nothing is copied).
"""

import os
import re
import shutil
from pathlib import Path

from markdown_it import MarkdownIt

REPO = Path(__file__).resolve().parents[2]
SRC_DIR = REPO / "docs/uebergabe"
OUT = SRC_DIR / "leitfaden-html"
BLOB = "https://github.com/janschachtschabel/compendius-textgenerator-sc26/blob/main/"
PAGES = [SRC_DIR / "leitfaden-dienste.md", *sorted((SRC_DIR / "leitfaden").glob("*.md"))]
RENDERED = {page.resolve() for page in PAGES}

CSS = """
:root { color-scheme: light; }
body { background: #ffffff; color: #1f2933; font: 15px/1.6 -apple-system, "Segoe UI", Roboto, sans-serif;
       max-width: 980px; margin: 0 auto; padding: 24px 16px 64px; }
h1, h2, h3 { color: #111827; line-height: 1.3; margin-top: 1.6em; }
h1 { font-size: 1.8em; border-bottom: 1px solid #dde2e8; padding-bottom: .3em; margin-top: .2em; }
h2 { font-size: 1.35em; border-bottom: 1px solid #eef1f4; padding-bottom: .2em; }
a { color: #2f6db5; }
code { background: #f1f4f7; color: #1f2933; padding: .1em .35em; border-radius: 4px; font-size: .9em;
       font-family: "JetBrains Mono", Consolas, monospace; }
pre { background: #f6f8fa; border: 1px solid #dde2e8; border-radius: 6px; padding: 12px 14px; overflow-x: auto; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 1em 0; font-size: .93em; display: block; overflow-x: auto; }
th, td { border: 1px solid #dde2e8; padding: 6px 10px; vertical-align: top; text-align: left; }
th { background: #f1f4f7; }
tr:nth-child(even) td { background: #fafbfc; }
blockquote { border-left: 4px solid #d9822b; background: #fff8f0; margin: 1em 0; padding: .5em 1em; color: #52606d; }
img { max-width: 100%; border: 1px solid #eef1f4; border-radius: 6px; }
"""


def target(page: Path) -> Path:
    return OUT / page.relative_to(SRC_DIR).with_suffix(".html")


def fix_links(html: str, page: Path) -> str:
    """Point relative links at the HTML pages, at GitHub, or (images) back at the source folder."""
    out_dir = target(page).parent

    def repl(match: re.Match[str]) -> str:
        attr, url = match.group(1), match.group(2)
        if re.match(r"^[a-z]+:", url) or url.startswith("#"):
            return match.group(0)
        path, _, anchor = url.partition("#")
        resolved = (page.parent / path).resolve()
        if resolved in RENDERED:
            new = os.path.relpath(target(resolved), out_dir)
        elif attr == "src":
            new = os.path.relpath(resolved, out_dir)
        else:
            new = BLOB + resolved.relative_to(REPO).as_posix()
        new = Path(new).as_posix()
        return f'{attr}="{new}{"#" + anchor if anchor else ""}"'

    return re.sub(r'(href|src)="([^"]+)"', repl, html)


def checkboxes(html: str) -> str:
    """Show markdown task-list boxes as box characters (tight and loose lists)."""
    html = re.sub(r"<li>(\s*<p>)?\[ \] ", lambda m: f"<li>{m.group(1) or ''}&#9744; ", html)
    return re.sub(r"<li>(\s*<p>)?\[x\] ", lambda m: f"<li>{m.group(1) or ''}&#9745; ", html)


def main() -> None:
    md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    shutil.rmtree(OUT, ignore_errors=True)
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip()
        body = checkboxes(fix_links(md.render(text), page))
        out = target(page)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            '<!doctype html>\n<html lang="de"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f"<style>{CSS}</style></head>\n<body>\n{body}</body></html>\n",
            encoding="utf-8",
            newline="\n",
        )
        print(out.relative_to(REPO).as_posix())


if __name__ == "__main__":
    main()
