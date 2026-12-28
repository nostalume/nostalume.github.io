import hashlib
import io
from contextlib import redirect_stdout
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import build


def note(fields="site = true"):
    return f"+++\ntitle = 'A note'\ndate = 2025-01-01\n{fields}\n+++\n\nPublic text\n"


class Publication(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "notes"
        self.source.mkdir()
        self.git("init", "-q")
        self.out = self.root / ".generated/content"
        change = patch.object(build, "ROOT", self.root)
        change.start()
        self.addCleanup(change.stop)

    def git(self, *args):
        subprocess.run(["git", "-C", self.source, "-c", "user.name=Test",
                        "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                        *args], check=True, capture_output=True)

    def write(self, name, value):
        path = self.source / name
        path.parent.mkdir(exist_ok=True, parents=True)
        if isinstance(value, bytes):
            path.write_bytes(value)
        else:
            path.write_text(value, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Test input")

    def prepare(self):
        build.prepare(self.source, False)

    def report(self):
        with redirect_stdout(io.StringIO()) as log:
            self.prepare()
        return log.getvalue()

    def test_report_matches_prepared_routes_and_downloads(self):
        self.write("special-relativity.md", note("draft = false"))
        self.write("docs/index.md", note('site = true\nslug = "essay"\ntype = "pdf"\ndocument = "a.pdf"'))
        self.write("docs/a.pdf", b"first")
        self.write("unlisted.md", note("draft = true"))
        self.commit()
        first = self.report()
        self.assertIn("/posts/nostalgia/physics/sr/", first)
        self.assertIn("docs/index.md", first)
        self.assertIn("/posts/essay/a.pdf", first)
        self.assertNotIn("unlisted", first)
        self.assertNotIn("Withdrawn", first)
        self.assertNotIn(str(self.root), first)
        self.assertIn("Unchanged", self.report())
        self.write("docs/a.pdf", b"revision")
        self.write("special-relativity.md", note("site = false"))
        self.commit()
        update = self.report()
        self.assertIn("Updated", update)
        self.assertIn("Withdrawn", update)
        self.assertIn("/posts/nostalgia/physics/sr/", update)
        self.assertNotIn("Withdrawn", self.report())

    def test_preview_preserves_site_prefix_and_subdirectory_downloads(self):
        self.write("entry/index.md", note('site = true\nattachments = ["data/results.csv"]'))
        self.write("entry/data/results.csv", b"data")
        self.commit()
        with redirect_stdout(io.StringIO()) as log:
            build.prepare(self.source, False, "https://example.org/blog/")
        self.assertIn("/blog/posts/entry/data/results.csv", log.getvalue())

    def test_reading_font_cache(self):
        font = b"test font"
        pins = {"https://example.org/body.ttf": hashlib.sha256(font).hexdigest()}
        with patch.object(build, "FONTS", pins), patch.object(build, "download") as get:
            get.return_value = font
            args = build.reading_fonts(True)
            self.assertIn("--ignore-system-fonts", args)
            self.assertEqual(build.reading_fonts(False), args)
            get.assert_called_once()
            (self.root / ".fonts/body.ttf").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "body.ttf"):
                build.reading_fonts(False)
            get.return_value = b"bad download"
            with self.assertRaisesRegex(ValueError, "checksum"):
                build.reading_fonts(True)

    def test_selection_is_explicit_and_revision_bound(self):
        for name in (".private/page.md", "sources/x.md", "manus/t.md", "a/.agents/ignored.md"):
            self.write(name, note())
        self.write("scratch.md", note("draft = false"))
        self.write("draft.md", note("site = true\ndraft = true"))
        self.write("work/paper.en.md", note())
        self.commit()
        self.write("new.md", note())
        self.write("work/paper.en.md", "uncommitted changes")
        self.prepare()
        page = self.out / "posts/paper-en/index.md"
        self.assertEqual(list(self.out.rglob("*.md")), [page])
        self.assertEqual(page.read_text(encoding="utf-8"), note())

    def test_bundle_move_and_withdrawal(self):
        self.write("a/study/index.md", note('site = true\nsection = "research"\n'
                   'type = "pdf"\ndocument = "paper.pdf"\nattachments = ["diagram.svg"]'))
        for filename in ("paper.pdf", "diagram.svg", "assets/figure.png",
                         "assets/painting.kra", "other.pdf", "draft.md", "body.typ"):
            self.write("a/study/" + filename, b"data")
        self.commit()
        self.prepare()
        dest = self.out / "research/study"
        wanted = {"index.md", "paper.pdf", "diagram.svg", "assets/figure.png"}
        self.assertEqual({p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}, wanted)
        (self.source / "a").rename(self.source / "b")
        self.commit()
        self.prepare()
        self.assertTrue((dest / "paper.pdf").exists())
        self.write("b/study/index.md", note("site = false"))
        self.commit()
        self.prepare()
        self.assertFalse(dest.exists())

    def test_collision_preserves_previous_inputs(self):
        self.write("a/example.md", note())
        self.commit()
        self.prepare()
        self.write("b/example.md", note())
        self.commit()
        with self.assertRaisesRegex(ValueError, "duplicate route") as error:
            self.prepare()
        for expected in ["a/example.md", "b/example.md", "/posts/example/", "slug"]:
            self.assertIn(expected, str(error.exception))
        self.assertEqual((self.out / "posts/example/index.md").read_text(encoding="utf-8"), note())

    def test_resource_scope(self):
        for doc in ("../paper.pdf", "/paper.pdf", "C:\\paper.pdf", ".private/x.pdf",
                    "https://example.com/x.pdf", "missing.pdf", "note.typ"):
            with self.subTest(doc=doc):
                self.write("a/index.md", note(f'site = true\ntype = "pdf"\ndocument = {json.dumps(doc)}'))
                self.commit()
                with self.assertRaises(ValueError):
                    self.prepare()

    def test_legacy_entry_and_opt_out(self):
        self.write("special-relativity.md", note("draft = false"))
        self.commit()
        self.prepare()
        old = self.out / "research/special-relativity/index.md"
        self.assertIn("posts/nostalgia/physics/sr/", old.read_text(encoding="utf-8"))
        self.assertNotIn(b"\r", old.read_bytes())
        self.write("special-relativity.md", note("site = false"))
        self.commit()
        self.prepare()
        self.assertFalse(old.exists())

    def test_portfolio(self):
        project = dict(name="one", fork=False, private=False, topics=["portfolio"],
                       homepage="https://example.org/", url="", html_url="https://github.com/nostalume/one",
                       description="One", license={"spdx_id": "MIT"})
        repos = [project, dict(project, fork=True), dict(project, topics=[]), dict(project, private=True)]
        with patch.object(build, "github", side_effect=[repos, []]):
            entries = build.portfolio()
        self.assertEqual([p["name"] for p in entries], ["one"])
        self.assertEqual(entries[0]["version"], "")

    def test_api_token_is_optional_and_never_forwarded(self):
        for token in ("", "test"):
            with (patch.object(build, "API_TOKEN", token),
                  patch.object(build, "download", return_value=b"[]") as get):
                self.assertEqual(build.github("users/nostalume/repos"), [])
                request = get.call_args.args[0]
                self.assertEqual(request.host, "api.github.com")
                self.assertEqual(request.get_header("Authorization"), "Bearer test" if token else None)
                self.assertNotIn("Authorization", request.headers)  # Headers copied on redirect.

    @patch("build.time.sleep")
    def test_network_interruption(self, sleep):
        with patch.object(build, "urlopen", side_effect=[ConnectionResetError(), io.BytesIO(b"[]")]):
            self.assertEqual(build.github("test"), [])
        sleep.assert_called_once()
        with patch.object(build, "urlopen", side_effect=TimeoutError()) as request:
            with self.assertRaises(TimeoutError):
                build.github("test")
            self.assertEqual(request.call_count, 3)

    @unittest.skipUnless(shutil.which("typst"), "Typst is needed to test withdrawals")
    def test_withdraw_broken_entry_by_removing_marker(self):
        self.write("stay.md", note())
        self.write("a.typ", '#metadata((site: true)) <publication>\n#title[Example]')
        self.commit()
        self.assertIn("entry commit", self.report())
        self.write("a.typ", '#metadata((site: false)) <publication>\n#panic("broken entry")')
        self.commit()
        with self.assertRaisesRegex(RuntimeError, "a.typ.*remove.*<publication>"):
            self.prepare()
        self.assertTrue((self.out / "research/a/paper.pdf").exists())
        self.write("a.typ", '#panic("broken entry")')
        self.commit()
        result = self.report()
        self.assertIn("Withdrawn", result)
        self.assertIn("/research/a/paper.pdf", result)
        self.assertFalse((self.out / "research/a").exists())
        self.assertTrue((self.out / "posts/stay/index.md").is_file())

    def test_entry_boundaries(self):
        self.write("paper/body.typ", '#panic("not an entry")')
        self.write("sources/sample.typ", '#panic("unpublished") <publication>')
        self.write(".private/entry.typ", '#panic("private") <publication>')
        self.write("plain.md", note())
        self.commit()
        with patch.object(build, "typeset", side_effect=AssertionError):
            self.prepare()
        self.assertTrue((self.out / "posts/plain/index.md").exists())

    @unittest.skipUnless(shutil.which("typst"), "Typst is needed to test PDF builds")
    def test_typst_update_and_withdraw(self):
        mark = '#metadata((site: true, date: "2025-06-08", summary: "A study")) <publication>\n'
        doc = ('#title[One study]\n#import "/helpers.typ": thing\n#thing\n'
               '#assert(sys.inputs.at("personal") == "false")\n'
               '#assert(sys.inputs.at("site") == "true")\n')
        entry = "paper/notes.en.typ"
        self.write(entry, mark + doc)
        self.write("helpers.typ", '#let thing = [First edition]')
        self.write("paper/other.typ", '#panic("not selected")')
        self.commit()
        self.prepare()
        bundle = self.out / "research/notes-en"
        page = json.loads((bundle / "index.md").read_text(encoding="utf-8"))
        self.assertEqual(page["title"], "One study")
        self.assertEqual(page["date"], "2025-06-08")
        self.assertEqual(page["description"], "A study")
        self.assertEqual(page["summary"], "A study")
        self.assertEqual(page["document"], "paper.pdf")
        self.assertEqual({p.name for p in bundle.iterdir()}, {"index.md", "paper.pdf"})
        self.assertFalse(list(self.out.rglob("*.typ")))
        pdf = bundle / "paper.pdf"
        old = pdf.read_bytes()
        self.assertTrue(old.startswith(b"%PDF-"))
        self.prepare()
        self.assertEqual(pdf.read_bytes(), old)
        self.write("helpers.typ", '#let thing = [Revised edition]')
        self.commit()
        self.prepare()
        self.assertNotEqual(pdf.read_bytes(), old)
        current = pdf.read_bytes()
        self.write(entry, '#metadata((site: true, slug: "../outside")) <publication>\n' + doc)
        self.commit()
        with self.assertRaisesRegex(ValueError, "slug"):
            self.prepare()
        self.assertEqual(pdf.read_bytes(), current)
        self.write(entry, doc)
        self.commit()
        self.prepare()
        self.assertFalse(bundle.exists())

    @unittest.skipUnless(shutil.which("typst"), "Typst is needed to compile editions")
    def test_editions_share_a_page_and_withdraw_individually(self):
        primary = '#metadata((site: true, slug: "one")) <publication>\n#title[Original]'
        extra = ('#metadata((site: true, slug: "one", edition: "zh", '
                 'summary: "Second abstract")) <publication>\n#title[Second]')
        self.write("z/paper.typ", primary)
        self.commit()
        self.prepare()
        folder = self.out / "research/one"
        original = (folder / "paper.pdf").read_bytes()
        self.write("a/paper.typ", extra)
        self.commit()
        report = self.report()
        for expected in ["z/paper.typ", "a/paper.typ", "/research/one/paper-zh.pdf"]:
            self.assertIn(expected, report)
        index = folder / "index.md"
        self.assertEqual(json.loads(index.read_text("utf-8"))["title"], "Original")
        self.assertEqual(original, (folder / "paper.pdf").read_bytes())
        self.assertIn("Second abstract", index.read_text("utf-8"))
        other = (folder / "paper-zh.pdf").read_bytes()
        self.write("z/paper.typ", "#title[Not selected]")
        self.commit()
        self.assertIn("Withdrawn  /research/one/paper.pdf", self.report())
        self.assertFalse((folder / "paper.pdf").exists())
        self.assertEqual(other, (folder / "paper-zh.pdf").read_bytes())
        self.assertEqual(json.loads(index.read_text("utf-8"))["title"], "Second")
        self.write("a/paper.typ", extra.replace("site: true", "site: false"))
        self.commit()
        self.assertIn("Withdrawn  Second  /research/one/", self.report())
        self.assertFalse(folder.exists())

    @unittest.skipUnless(shutil.which("typst"), "Typst is needed to compile editions")
    def test_grouping_requires_explicit_slugs_and_unique_identifiers(self):
        for edition, slug in [('"/en"', ', slug: "book"'), ('"en"', ''), ('""', ', slug: "book"')]:
            self.write("a.typ", f'#metadata((site: true, edition: {edition}{slug})) <publication>\n#title[A]')
            self.commit()
            with self.assertRaisesRegex(ValueError, r"a.typ.*edition"):
                self.prepare()
        doc = '#metadata((site: true, edition: "en", slug: "book")) <publication>\n#title[A]'
        self.write("a.typ", doc)
        self.write("b.typ", doc)
        self.commit()
        with self.assertRaisesRegex(ValueError, r"(?=.*a.typ)(?=.*b.typ)(?=.*edition)"):
            self.prepare()
        self.write("b.typ", "")
        self.write("book.typ", '#metadata((site: true)) <publication>\n#title[Independent]')
        self.commit()
        with self.assertRaisesRegex(ValueError, "duplicate route"):
            self.prepare()
        self.write("book.typ", "")
        self.write("book.md", note('site = true\nsection = "research"\nslug = "book"'))
        self.commit()
        with self.assertRaisesRegex(ValueError, "duplicate route"):
            self.prepare()

    def copy_site(self):
        project = Path(__file__).resolve().parents[1]
        for name in ("go.mod", "go.sum", "hugo.toml"):
            shutil.copyfile(project / name, self.root / name)
        for name in ("layouts", "content", "assets"):
            shutil.copytree(project / name, self.root / name)

    @unittest.skipUnless(shutil.which("hugo"), "Requires Hugo")
    def test_project_site_and_root_migration(self):
        self.copy_site()
        # Exercise the old routes independently of which posts are live.
        for number in (1, 2):
            post = self.root / "content/posts" / f"deploy-workflow{number}.md"
            post.write_text(note('tag = ["deploy"]'), encoding="utf-8")
        self.write("special-relativity.md", note('tag = ["physics", "special relativity"]'))
        self.write("new.md", note())
        self.commit()
        self.prepare()
        public = self.root / "public"
        old = public / "Nexus-Blog"
        base = "https://nostalume.github.io/"
        original = base + "Nexus-Blog/"
        article = "posts/nostalgia/physics/sr/"

        def entries(path):
            channel = ET.parse(public / path / "index.xml").find("channel")
            self.assertEqual(channel.find("{http://www.w3.org/2005/Atom}link").get("href"),
                             base + path + "index.xml")
            return [(i.findtext("guid"), i.findtext("link")) for i in channel.findall("item")]

        build.render(original, local=False)
        project_items = ET.parse(public / "posts/index.xml").findall("channel/item")
        self.assertEqual([i.findtext("guid") for i in project_items].count(original + article), 1)
        self.assertFalse((old / "index.html").exists())

        build.render(base, local=False)
        terms = ("tag/deploy/", "tag/physics/", "tag/special-relativity/")
        for path in ("", "posts/", "tag/", *terms):
            self.assertTrue((old / path / "index.html").is_file())
            self.assertTrue(entries("Nexus-Blog/" + path))
        for path in ("posts/", *terms):
            html = (old / path / "page/1/index.html").read_text("utf-8")
            self.assertIn(f'location.replace("/{path}" + location.search + location.hash)', html)
        for path in ("archives/", "search/", article, "posts/deploy-workflow1/", "posts/deploy-workflow2/"):
            self.assertTrue((old / path / "index.html").is_file())
        self.assertIn((original + "tag/physics/", base + "tag/physics/"), entries("tag/"))
        self.assertFalse((old / "posts/new/index.html").exists())
        for name in ("index.html", "index.xml"):
            self.assertNotIn(b"\r", (old / name).read_bytes())
        sr = (original + article, base + article)
        for path in ("", "research/", "Nexus-Blog/", "Nexus-Blog/posts/", "Nexus-Blog/tag/physics/"):
            self.assertEqual(entries(path).count(sr), 1)
        self.assertNotIn(sr, entries("posts/"))
        self.assertIn((base + "posts/new/", base + "posts/new/"), entries("Nexus-Blog/posts/"))
        self.assertNotIn("Nexus-Blog/", (public / "sitemap.xml").read_text("utf-8"))

        self.write("special-relativity.md", note("site = false"))
        self.commit()
        self.prepare()
        build.render(base, local=True)
        self.assertFalse((old / article / "index.html").exists())
        self.assertFalse((old / "tag/physics/index.xml").exists())
        for path in ("", "Nexus-Blog/", "Nexus-Blog/posts/"):
            self.assertNotIn(sr, entries(path))

        build.render(original, local=False)
        self.assertFalse(any(p.is_file() for p in old.rglob("*")))
        self.assertIn(original + "posts/deploy-workflow1/", (public / "posts/index.xml").read_text("utf-8"))

    @unittest.skipUnless(shutil.which("hugo") and shutil.which("typst"), "Requires Hugo and Typst")
    def test_rendered_links_search_and_subscriptions(self):
        self.copy_site()
        self.write("a/index.md", note('site = true\nattachments = ["file.csv"]') + """
## Here

[Next](../b%20c.md?tab=1#there) [English](./book.en.typ#L12)
[Original](../special-relativity.md) [Unselected](../hidden.typ)
[Download](./file.csv) [Website](https://example.org/doc.md)
[Outside](../../b%20c.md) [Local](#here) [References](../sources/references.bib)
""")
        self.write("a/file.csv", "test")
        self.write("b c.md", note('site = true\nslug = "second"') + "## There\n\n[First](a/index.md#here)")
        self.write("special-relativity.md", note("draft = false"))
        self.write("hidden.typ", '#panic("must never run")')
        for code, title in [("zh", "中文版"), ("en", "An edition")]:
            self.write(f"a/book.{code}.typ", f'#metadata((site: true, slug: "book", edition: "{code}")) '
                       f'<publication>\n#title[{title}]')
        self.commit()
        public = self.root / "public"

        def render():
            self.prepare()
            with redirect_stdout(io.StringIO()) as log:
                build.render("https://example.org/blog/", local=True)
            return (public / "posts/a/index.html").read_text("utf-8"), log.getvalue()

        html, logs = render()
        self.assertIn("hidden.typ", logs)
        for target in ("/blog/posts/second/?tab=1#there", "/blog/posts/nostalgia/physics/sr/",
                       "/blog/research/book/", "/blog/posts/a/file.csv", "https://example.org/doc.md"):
            self.assertIn(target, html)
        for text in ("hidden.typ", "L12", "b%20c.md", "book.en.typ", "references.bib", ">Outside</a>"):
            self.assertNotIn(text, html)
        self.assertIn("Unselected", html)
        self.assertIn("References", html)
        self.assertIn("/blog/posts/a/#here", (public / "posts/second/index.html").read_text("utf-8"))
        book = (public / "research/book/index.html").read_text("utf-8")
        self.assertNotIn("<object", book)
        for filename in ("paper-en.pdf", "paper-zh.pdf"):
            self.assertIn(filename, book)
        entries = json.loads((public / "index.json").read_text("utf-8"))
        result = [p for p in entries if p["permalink"] == "/blog/research/book/"]
        self.assertEqual(len(result), 1)
        self.assertIn("中文版", str(result))
        self.assertEqual((public / "index.xml").read_text("utf-8").count("/research/book/</link>"), 1)
        self.write("a/book.en.typ", "")
        self.write("b c.md", note("site = false"))
        self.commit()
        html, logs = render()
        self.assertNotIn("/blog/research/book/", html)
        self.assertNotIn("/blog/posts/second/", html)
        self.assertIn("English", html)
        self.assertIn("book.en.typ", logs)
        self.assertFalse((public / "research/book/paper-en.pdf").exists())
        self.assertTrue((public / "research/book/paper-zh.pdf").is_file())
        self.assertNotIn("An edition", (public / "index.json").read_text("utf-8"))
        self.write("a/book.zh.typ", "")
        self.commit()
        render()
        self.assertFalse((public / "research/book").joinpath("index.html").exists())
        for path in ("index.json", "index.xml", "research/index.xml", "sitemap.xml"):
            self.assertNotIn("/research/book/", (public / path).read_text("utf-8"))

    def test_local_reference_messages_do_not_mask_other_warnings(self):
        output = "WARN  [noteloom] a.md: omitted link to b.md\nWARN  Duplicate target path\n"
        fake = subprocess.CompletedProcess(["hugo"], 0, stdout=output)
        with patch.object(subprocess, "run", return_value=fake), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "warnings"):
                build.render(None, local=True)
