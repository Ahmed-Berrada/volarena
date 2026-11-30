"""Build paper.html from paper.md and refs.bib with the pandoc binary of pypandoc_binary.

    cd docs/paper && uv run --with pypandoc_binary python build_html.py

Standalone HTML5, citations rendered by citeproc, MathJax from a CDN, a table of contents,
and the inline stylesheet of paper.css (light and dark) in place of pandoc's default styles
(paper-template.html is pandoc's html5 template without them). HTML comments in paper.md,
which carry the source of every number, are not copied to the output.
"""

import re
from pathlib import Path

import pypandoc

HERE = Path(__file__).resolve().parent
MATHJAX = "https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-mml-chtml.js"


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
            f"--mathjax={MATHJAX}",
            "--toc",
            "--toc-depth=2",
            "--number-sections",
            "--section-divs",
            f"--template={HERE / 'paper-template.html'}",
            f"--include-in-header={HERE / 'paper.css'}",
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
    print(f"wrote {out} ({len(html):,} bytes), pandoc {pypandoc.get_pandoc_version()}")


if __name__ == "__main__":
    main()
