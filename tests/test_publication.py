import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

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
        with self.assertRaisesRegex(ValueError, "duplicate route"):
            self.prepare()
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

    @patch("build.time.sleep")
    def test_network_interruption(self, sleep):
        with patch.object(build, "urlopen", side_effect=[ConnectionResetError(), io.BytesIO(b"[]")]):
            self.assertEqual(build.github("test"), [])
        sleep.assert_called_once()
        with patch.object(build, "urlopen", side_effect=TimeoutError()) as request:
            with self.assertRaises(TimeoutError):
                build.github("test")
            self.assertEqual(request.call_count, 3)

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
               '#assert(sys.inputs.at("personal") == "false")\n')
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
