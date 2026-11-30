# Paper draft

The arXiv paper for VolArena (q-fin.ST). It is a draft: the confirmatory results are
missing, and placeholders of the form `[[RESULTS: ...]]` mark where they go.

| File | Content |
|---|---|
| `paper.md` | Text, in pandoc Markdown with LaTeX math. A YAML header holds the title, author, abstract and options |
| `refs.bib` | BibTeX references. Journal DOIs were checked on Crossref and arXiv ids on arxiv.org (2026-11-29) |

Every number in `paper.md` has an HTML comment, `<!-- source: docs/X.md -->`, that names
the file it comes from. Pandoc drops these comments from the output.

## Build

You need [pandoc](https://pandoc.org) 3.x, which includes `citeproc`. A PDF also needs a
LaTeX engine. Neither is installed by this repository.

```bash
cd docs/paper

# PDF (needs a TeX distribution with xelatex, e.g. TeX Live or MiKTeX)
pandoc paper.md --citeproc --pdf-engine=xelatex -o paper.pdf

# LaTeX source, e.g. for an arXiv upload (arXiv compiles the .tex itself)
pandoc paper.md --citeproc -s -o paper.tex

# HTML preview, no TeX needed (MathJax renders the math)
pandoc paper.md --citeproc -s --mathjax -o paper.html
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
the pandas 3 window-spacing fix). One row is computed rather than copied: the `log-har`
row of the common-window table (and the ratios against `log-har` quoted beside it), i.e.
mean QLIKE of `log-har` / `log-har-s` and TSFM / `log-har` on the windows selected by
`scripts/common_windows.py`. The remaining placeholders need the live looks (first look
2027-02-27), the `chronos-2-ft` checkpoint, or a dvol analysis that `results-v1.md` does not
contain.

## Before submission

1. Fill every remaining `[[RESULTS: ...]]` from the live looks (`volarena look`). Add a
   source comment to each new number.
2. Check that `grep -n "\[\[RESULTS" paper.md` returns nothing.
3. Check the length: 8–12 pages in the PDF build above.
4. Read the full text of every cited arXiv paper. Only abstracts were checked.
