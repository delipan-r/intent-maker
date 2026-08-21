from __future__ import annotations

import argparse
import html
from pathlib import Path

import markdown


ROOT = Path(__file__).resolve().parents[1]
GUIDES = (
    ("DEVELOPER_GUIDE.md", "DEVELOPER_GUIDE.html"),
    ("SME_GUIDE.md", "SME_GUIDE.html"),
)

STYLES = """
:root {
  color-scheme: light;
  --ink: #17212b;
  --muted: #566573;
  --teal: #087f70;
  --teal-soft: #e4f5f1;
  --blue: #1769aa;
  --blue-soft: #e8f2fb;
  --coral: #c44f4f;
  --coral-soft: #fff0ed;
  --gold: #a96d08;
  --gold-soft: #fff6d9;
  --line: #cbd6dd;
  --code: #fff5d6;
  --page: #ffffff;
  --canvas: #eaf1f5;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
::selection { color: #ffffff; background: var(--blue); }
body {
  margin: 0;
  color: var(--ink);
  background: var(--canvas);
  font-family: Georgia, "Times New Roman", serif;
  font-size: 17px;
  line-height: 1.65;
}
main {
  position: relative;
  overflow: hidden;
  width: min(100% - 32px, 1040px);
  margin: 32px auto;
  padding: clamp(28px, 5vw, 72px);
  background: var(--page);
  border: 1px solid var(--line);
  box-shadow: 0 12px 40px rgb(23 33 43 / 8%);
}
main::before {
  position: absolute;
  inset: 0 0 auto;
  height: 8px;
  content: "";
  background: linear-gradient(90deg, var(--teal) 0 28%, var(--blue) 28% 55%, var(--coral) 55% 78%, var(--gold) 78% 100%);
}
h1, h2, h3 {
  font-family: "Trebuchet MS", "Segoe UI", sans-serif;
  line-height: 1.2;
  letter-spacing: 0;
  scroll-margin-top: 20px;
}
h1 { margin-top: 0; color: #123c3a; font-size: 2.35rem; border-bottom: 4px solid var(--teal); padding-bottom: 16px; }
h2 { margin-top: 2.3em; color: var(--blue); font-size: 1.65rem; border-bottom: 2px solid currentColor; padding-bottom: 8px; }
h2:nth-of-type(4n + 2) { color: var(--teal); }
h2:nth-of-type(4n + 3) { color: var(--coral); }
h2:nth-of-type(4n) { color: var(--gold); }
h3 { margin-top: 1.8em; color: #a33e3e; font-size: 1.25rem; }
a { color: var(--blue); text-decoration-thickness: 1px; text-underline-offset: 3px; }
a:hover { color: var(--coral); }
code, pre { font-family: Consolas, "Courier New", monospace; }
code { padding: 0.12em 0.3em; color: #714b00; background: var(--code); border-radius: 3px; font-size: 0.9em; }
pre { overflow-x: auto; padding: 18px; background: #172b35; color: #eef7f6; border-left: 5px solid var(--coral); }
pre code { padding: 0; color: inherit; background: transparent; }
table { width: 100%; margin: 1.5em 0; border-collapse: collapse; font-size: 0.94em; }
th, td { padding: 10px 12px; border: 1px solid var(--line); text-align: left; vertical-align: top; }
th { color: #ffffff; background: #24566f; font-family: "Trebuchet MS", "Segoe UI", sans-serif; }
tbody tr:nth-child(odd) { background: #f2faf8; }
tbody tr:nth-child(even) { background: #fffaf0; }
tbody td:first-child { border-left: 3px solid var(--teal); font-weight: 600; }
blockquote { margin-left: 0; padding: 8px 20px; border-left: 4px solid var(--blue); background: var(--blue-soft); }
li { margin: 0.3em 0; }
.toc { margin: 28px 0 40px; padding: 18px 24px; border: 1px solid #bed5e8; border-left: 5px solid var(--blue); background: var(--blue-soft); }
.toc ul { columns: 2; padding-left: 20px; }
.toc li { break-inside: avoid; }
.toc a { color: var(--ink); }
.callout {
  margin: 24px 0;
  padding: 18px 22px;
  border: 1px solid;
  border-left-width: 6px;
  box-shadow: 0 5px 16px rgb(23 33 43 / 7%);
}
.callout strong {
  display: block;
  margin-bottom: 4px;
  font-family: "Trebuchet MS", "Segoe UI", sans-serif;
  font-size: 1.08rem;
}
.callout p { margin: 6px 0 0; }
.callout--output { color: #104941; border-color: #8ccfc2; border-left-color: var(--teal); background: var(--teal-soft); }
.callout--future { color: #713838; border-color: #efb7aa; border-left-color: var(--coral); background: var(--coral-soft); }
@media (max-width: 700px) {
  body { font-size: 16px; }
  main { width: 100%; margin: 0; padding: 24px 18px 48px; border: 0; box-shadow: none; }
  h1 { font-size: 1.9rem; }
  .toc ul { columns: 1; }
  table { display: block; overflow-x: auto; white-space: normal; }
}
@media print {
  body { background: white; font-size: 11pt; }
  main { width: 100%; margin: 0; padding: 0; border: 0; box-shadow: none; }
  .toc { break-after: page; }
  a { color: inherit; }
  main::before { display: none; }
  pre, table, blockquote, .callout { break-inside: avoid; }
}
""".strip()


def render(source: Path, destination: Path) -> None:
    text = source.read_text(encoding="utf-8")
    for markdown_name, html_name in GUIDES:
        text = text.replace(f"]({markdown_name})", f"]({html_name})")
    converter = markdown.Markdown(
        extensions=("fenced_code", "tables", "toc", "sane_lists"),
        extension_configs={"toc": {"permalink": True, "title": "Contents"}},
        output_format="html5",
    )
    content = converter.convert("[TOC]\n\n" + text)
    title = source.stem.replace("_", " ").title()
    document = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="generator" content="IntentMaker tools/render_guides.py">
  <title>{html.escape(title)}</title>
  <style>{STYLES}</style>
</head>
<body>
  <main>{content}</main>
</body>
</html>
"""
    destination.write_text(document, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Render standalone ITIRF usage guides")
    parser.add_argument("--docs-root", type=Path, default=ROOT / "docs")
    arguments = parser.parse_args()
    for markdown_name, html_name in GUIDES:
        render(arguments.docs_root / markdown_name, arguments.docs_root / html_name)


if __name__ == "__main__":
    main()