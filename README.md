# [Nostalume](https://nostalume.github.io/)

[简体中文](README.zh.md) · [Writing and PDF guide](CONTRIBUTION.md)

A personal site for writing, research and creative software. Hugo renders
articles with PaperMod. Impasto and Noteloom keep their own repositories.

## Run locally

Use Python 3.11 or later, standard Hugo 0.172.4 and the Go version in
[go.mod](go.mod) or newer. The Python script uses only the standard library. Selected Typst sources
also need Typst 0.15.1, their packages and the pinned Manus templates.
Replace `python` with `python3` if needed.

```sh
python build.py
go test ./... -count=1
python -m unittest discover -s tests
hugo server
```

The first command downloads one public Noteloom snapshot, discovers public
projects, prepares the ignored `.generated/` inputs and builds `public/`.
Publish only the contents of `public/`. Running Hugo alone reuses the last
prepared inputs. The terminal lists the selected sources, reading URLs and
downloads. Changes refer to the last successful preparation in this checkout.
A withdrawal takes effect on the website only after a successful deployment.

To use a local checkout without fetching project data, run
`python build.py --notes ../noteloom --offline`. This reads committed HEAD.
Hugo still needs the pinned theme in the Go cache on first use.
Initialize the Manus submodule in the checkout when building local manuscripts.
For a matching offline preview, first run `python build.py --notes ../noteloom`
with the manuscripts selected. This warms the [font cache](CONTRIBUTION.md#reading-fonts)
and imported Typst packages.
Add `--prepare` to update inputs without building pages.

## Publication

- Use `site = true` in a note's TOML header. See the [guide](CONTRIBUTION.md)
  for sections, files, URLs and withdrawal.
- To publish a Typst manuscript, add `#metadata((site: true)) <publication>`
  to the entry file. The site regenerates the current PDF and its reading
  page from source. Give explicitly selected [editions](CONTRIBUTION.md#share-a-reading-page)
  a common slug to present several PDFs on one page.
- Use ordinary [relative links](CONTRIBUTION.md#link-to-other-notes) to other
  Markdown and Typst files in a selected note. The site links to their reading
  pages when available. Following a reference never adds an entry to the site.
- Add the `portfolio` topic to a public, non-fork repository owned by
  [nostalume](https://github.com/nostalume) to list it at the next refresh.
  Impasto and Noteloom are permanent editorial selections.
- [Site](.github/workflows/site.yml) validates pull requests. Main pushes,
  manual runs on main and the daily schedule can deploy changed output.
  A separate repository needs its own authorization to request a dispatch.
  No cross-repository credentials are part of this site.

## Equations

Hugo renders [LaTeX formulas](CONTRIBUTION.md#mathematics) to MathML at build time.
Use `$...$` inline and `$$...$$` for displays. Readers need no external script.

## Existing links and subscriptions

The workflow selects the base URL from the repository name. To test both
locations, run each build separately. Each replaces `public/`.

```sh
python build.py --base-url https://nostalume.github.io/Nexus-Blog/
python build.py --base-url https://nostalume.github.io/
```

The project build serves the original paths directly. At the account root,
[the compatibility step](legacy_urls.py) creates redirects for published pages
and their old pagination links. With JavaScript enabled, the redirects keep
the query string and section fragment. Legacy feeds keep stable item IDs and
link to current reading pages. Withdrawing an article removes its redirect
and feed entries. Tag feeds disappear when their last article is withdrawn.

`hugo server` previews the theme and content. To check the redirects,
build with `--base-url` set to the preview address and serve `public/`
with a static web server.

## Credits

Site code is under [Apache 2.0](LICENSE). The [Impasto study](assets/impasto.png)
is “Poppies & Citrus” by [Impasto contributors, Impasto 0.5](https://github.com/nostalume/impasto),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Hugo resizes and converts the study to WebP for display.
