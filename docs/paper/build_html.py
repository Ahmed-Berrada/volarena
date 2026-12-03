"""Build paper.html from paper.md and refs.bib with the pandoc binary of pypandoc_binary.

    cd docs/paper && uv run --with pypandoc_binary python build_html.py

Standalone HTML5, citations rendered by citeproc, math as native MathML (no script and no
third-party request: the page carries a CSP without script-src), a table of contents, a
navigation bar back to the leaderboard (paper-nav.html), social metadata, and the inline
stylesheet of paper.css (light and dark, the site's palette and self-hosted heading font) in
place of pandoc's default styles (paper-template.html is pandoc's html5 template without
them). HTML comments in paper.md, which carry the source of every number, are not copied.
"""

import re
from pathlib import Path

import pypandoc

HERE = Path(__file__).resolve().parent
SITE_URL = "https://ahmed-berrada.github.io/volarena/"
HEAD = (
    "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
    "style-src 'unsafe-inline'; img-src data:; font-src 'self'; base-uri 'none'; "
    "form-action 'none'\" />\n"
    f'  <link rel="canonical" href="{SITE_URL}paper.html" />\n'
    '  <meta property="og:type" content="article" />\n'
    '  <meta property="og:title" content="Three Shortcuts That Manufacture a Foundation-Model '
    'Win" />\n'
    '  <meta property="og:description" content="A live, pre-registered benchmark of '
    'realized-volatility forecasts: econometric models against time-series foundation '
    'models." />\n'
    f'  <meta property="og:url" content="{SITE_URL}paper.html" />\n'
    f'  <meta property="og:image" content="{SITE_URL}og.png" />\n'
    '  <meta name="twitter:card" content="summary_large_image" />\n'
)


def main() -> None:
    out = HERE / "paper.html"
    pypandoc.convert_file(
        str(HERE / "paper.md"),
        "html5",
        format="markdown",
        outputfile=str(out),
        extra_args=[
            "--standalone",
            "--citeproc",
            f"--bibliography={HERE / 'refs.bib'}",
            "--mathml",
            "--toc",
            "--toc-depth=2",
            "--number-sections",
            "--section-divs",
            f"--template={HERE / 'paper-template.html'}",
            f"--include-in-header={HERE / 'paper.css'}",
            f"--include-before-body={HERE / 'paper-nav.html'}",
            f"--lua-filter={HERE / 'paper-html.lua'}",
            "--metadata",
            "lang=en",
        ],
        cworkdir=str(HERE),
    )
    html = out.read_text(encoding="utf-8")
    # Pandoc drops the <!-- source --> comments; strip any that slip through.
    stripped = re.sub(r"<!--.*?-->\n?", "", html, flags=re.S)
    if stripped != html:
        out.write_text(stripped, encoding="utf-8")
        html = stripped
    if "Content-Security-Policy" not in html:
        html = html.replace('<meta charset="utf-8" />\n', '<meta charset="utf-8" />\n  ' + HEAD, 1)
        out.write_text(html, encoding="utf-8")
    assert "<script" not in html, "the paper page must not load any script"
    print(f"wrote {out} ({len(html):,} bytes), pandoc {pypandoc.get_pandoc_version()}")


if __name__ == "__main__":
    main()
