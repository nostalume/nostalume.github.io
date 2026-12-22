# Publishing a note

Edit the original once in Noteloom. The site reads the committed revision
shown in `.generated/revision`. A public repository remains visible on GitHub
even when its files are absent from the website.

## Select a Markdown article

Place a TOML header at the very beginning of the source.

```toml
+++
title = "A notebook entry"
date = 2025-04-22
site = true
section = "research"
slug = "notebook-entry"
+++
```

The default section is `writing` at `/posts/`. Research uses `/research/`.
The optional slug defaults to the file stem or the name of the folder
containing `index.md`. Periods become hyphens. For other characters set a
lowercase ASCII slug containing letters, digits, underscores or hyphens.
Moving the parent directory preserves the address. Keep the slug when
renaming the file. Duplicate destinations stop the build.

Remove the flag or set `draft = true` to withdraw a note. The previously
published `special-relativity.md` retains `/posts/nostalgia/physics/sr/`
unless explicitly disabled with `site = false`. Hidden paths, `sources/`,
`manus/`, symlinks and uncommitted changes are excluded.

## Images and attachments

Use a leaf bundle for any article with local files.

```text
notebook-entry/
  index.md
  assets/
    figure.png
  results.csv
```

Images in `assets/` are public resources of the selected bundle.
Use `![Figure](assets/figure.png)` in the text. Declare other downloads as
`attachments = ["results.csv"]` in the header and link them with
`[Download data](./results.csv)`. Explicit attachments and images must resolve
inside the bundle. Keep private material outside the bundle.

MathJax loads for standard math delimiters or an explicit `math = true`.
Use `$...$` or `\(...\)` inline and `$$...$$` or `\[...\]` for displays.

## PDF reading page

Put the PDF beside `index.md`. In addition to the usual title, date and site
flag, add these fields inside the header.

```toml
type = "pdf"
document = "paper.pdf"
showReadingTime = false
```

Write the abstract below the header. Search covers the page text, not
the embedded PDF. Browsers can open the document directly or download it.
The file must exist in the source snapshot. Noteloom ignores generated PDFs
by design. This workflow does not automatically publish local builds or
compile Typst entries. Site-owned bundles under `content/` also support
native Hugo front matter, including YAML.

## Check a change

Run `python build.py --notes ../noteloom --offline`, `go test ./... -count=1`
and `python -m unittest discover -s tests`. Inspect the page, its downloads,
search and RSS with `hugo server`. The [README](README.md) lists prerequisites.
