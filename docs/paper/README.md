# Paper draft

The arXiv paper for VolArena (q-fin.ST). It is a draft: the confirmatory results are
missing, and placeholders of the form `[[RESULTS: ...]]` mark where they go.

| File | Content |
|---|---|
| `paper.md` | Text, in pandoc Markdown with LaTeX math. A YAML header holds the title, author, abstract and options |
| `refs.bib` | BibTeX references. Journal DOIs were checked on Crossref and arXiv ids on arxiv.org (2026-11-29). Chong & Hendry (1986) was checked on Crossref and Mincer & Zarnowitz (1969), an NBER book chapter without a DOI, on nber.org (2026-11-30) |
| `paper.html` | Built HTML version (see below); do not edit by hand |
| `build_html.py`, `paper-template.html`, `paper.css`, `paper-html.lua` | HTML build: script, pandoc's html5 template without its default styles, inline stylesheet (light and dark), and a filter that numbers table captions and makes wide tables scroll |

Every number in `paper.md` has an HTML comment, `<!-- source: docs/X.md -->`, that names
the file it comes from. Pandoc drops these comments from the output.

## Build

### HTML (no install needed)

`pypandoc_binary` ships its own pandoc binary, so the HTML version builds with `uv` alone:

```bash
cd docs/paper
uv run --no-project --with pypandoc_binary python build_html.py   # writes paper.html
```

The output is a standalone HTML5 file with citations rendered by `--citeproc`, a table of
contents, numbered sections, math as native MathML, a navigation bar back to the leaderboard
(`paper-nav.html`) and the stylesheet of `paper.css` inlined (the site's palette, headings in
the self-hosted Source Serif 4, 760 px column, light and dark via `prefers-color-scheme`,
tables that scroll horizontally on phones). The page loads no script and nothing from a
third party; a Content-Security-Policy without `script-src` enforces it, and the build fails
if a `<script>` appears. The `<!-- source -->` comments are not copied to the HTML.

### PDF and LaTeX

You need [pandoc](https://pandoc.org) 3.x, which includes `citeproc`. A PDF also needs a
LaTeX engine. Neither is installed by this repository.

```bash
cd docs/paper

# PDF (needs a TeX distribution with xelatex, e.g. TeX Live or MiKTeX)
pandoc paper.md --citeproc --pdf-engine=xelatex -o paper.pdf

# LaTeX source, e.g. for an arXiv upload (arXiv compiles the .tex itself)
pandoc paper.md --citeproc -s -o paper.tex

```

With `--citeproc`, the reference list is rendered into the document. The default style is
Chicago author–date. For another style, add `--csl <style>.csl`.

For arXiv, upload `paper.tex` (and no `.bib`, since the references are already rendered).
Or use `--natbib` to keep BibTeX:

```bash
pandoc paper.md --natbib -s -o paper.tex   # then upload paper.tex and refs.bib
```

## Status (2026-11-30)

The pre-live results are filled from `docs/results-v1.md` (frozen code, regenerated after
the pandas 3 window-spacing fix), including the model-versus-market section (Deribit
implied volatility). One row is computed rather than copied: the `log-har` row of the
common-window table (and the ratios against `log-har` quoted beside it), i.e. mean QLIKE of
`log-har` / `log-har-s` and TSFM / `log-har` on the windows selected by
`scripts/common_windows.py`. The operations figures in Section 4.2 come from
`volarena live-report` run on 2026-11-30. The remaining placeholders need the live looks
(first look 2027-02-27) or the `chronos-2-ft` checkpoint.

Length: about 6,150 words of prose including the abstract, without tables, references and
appendices. The power table and the amendment log are appendices.

## Before submission

1. Fill every remaining `[[RESULTS: ...]]` from the live looks (`volarena look`). Add a
   source comment to each new number.
2. Check that `grep -n "\[\[RESULTS" paper.md` returns nothing.
3. Check the length: 8–12 pages in the PDF build above.
4. Read the full text of every cited arXiv paper. Only abstracts were checked.
