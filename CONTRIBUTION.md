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
by design. For a Typst source, use the entry marker below instead of
committing a generated file. Site-owned bundles under `content/` also support
native Hugo front matter, including YAML.

## Typst manuscripts

Add one declaration to the document you want to compile. Leave shared
chapters, bibliography files and other editions free of publication markers.

```typst
#metadata((site: true)) <publication>
```

The default section is Research. The first plain `title` element supplies
the heading. For a styled title or a template with no title element, specify
a plain string. The optional date is an ISO calendar date. Without it, the
site uses the date of the latest commit to the entry file in UTC.

```typst
#metadata((
  site: true,
  section: "research",
  title: "Free fields",
  date: "2026-01-20",
  slug: "free-field-en",
  summary: "A note on particle polarization and field equations.",
)) <publication>
```

Use distinct slugs for independently published editions. Remove the entire
publication declaration to withdraw a manuscript. A valid entry can also use
`site: false`. Typst still has to evaluate a marked entry to read that setting,
so a syntax error there can prevent the update. A successful deployment removes
the withdrawn page and PDF from the website. Published filenames are `index.html` and `paper.pdf`.
Search uses the page title and optional summary.

Typst 0.15.1 reads the selected entry in an isolated copy of the committed
tree, with its shared sources and the Manus version pinned by that commit.
The compiler receives `personal=false`. Hidden paths, symlinks and
`info.typ` are excluded. Check the PDF and its embedded metadata before
making an entry public. A name typed into the source will still be visible.

The PDF creation timestamp is fixed to the publication date for reproducible
builds. A failed compilation stops the update. Source code and generated
PDFs stay separate. Save an exact copy separately if a particular historical
rendering must survive changes to the source, fonts or typesetter.

## Reading fonts

With a marked Typst entry, an online build caches [Noto Serif SC and Noto Sans SC](https://github.com/notofonts/noto-cjk)
and [TeX Gyre Termes](https://ctan.org/pkg/tex-gyre) in `.fonts/` (about 43 MB).
The build checks the pinned file digests and uses this directory with the
embedded Typst fonts. No system installation is needed. To populate the cache
for a local checkout, run `python build.py --notes ../noteloom` with those
entries selected. Offline previews without a cache use installed fonts and
may paginate differently. Refresh a damaged cache by building online.

If an entry calls for a font unavailable to the site, check the warning and
inspect the rendered PDF. To keep local print settings, use the site input
when passing fonts to Manus. For example, inside the existing `fonts` dictionary,
preserve your math settings and add this spread.

```typst
..if sys.inputs.at("site", default: "false") == "true" {
  (main: "Libertinus Serif", cjk: "Noto Serif SC",
   head: ("Libertinus Serif", "Noto Sans SC"))
} else { (:) },
```

The build passes `site=true` for typesetting. Only publication metadata selects
the entry. The print build can omit this input.

## Check a change

Read the selected source paths, page URLs and downloads in the terminal.
After the first run, changes compare prepared files against the previous
successful local preparation, including images and rebuilt PDFs. The report
does not inspect the live site. A failed preparation leaves the last inputs
in place. If two entries claim one URL, set distinct slugs and run again.

Run `python build.py --notes ../noteloom --offline`, `go test ./... -count=1`
and `python -m unittest discover -s tests`. Inspect the page, its downloads,
search and RSS with `hugo server`. The [README](README.md) lists prerequisites.
