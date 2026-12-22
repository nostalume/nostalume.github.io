"""Assemble the public Hugo inputs from one committed Noteloom snapshot."""
import argparse
import io
import json
from http.client import IncompleteRead
from datetime import date, datetime, timezone
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import tomllib
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
EXCLUDED = {"sources", "manus"}
IMAGES = {".avif", ".gif", ".jpg", ".jpeg", ".png", ".svg", ".webp"}
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]*")


def visible(path):
    return all(not part.startswith(".") and part.casefold() not in EXCLUDED
               for part in path.parts)


def front_matter(text):
    if not text.startswith("+++\n"):
        return {}
    match = re.search(r"(?m)^\+\+\+[ \t]*$", text[4:])
    if not match:
        raise ValueError("Unclosed TOML front matter")
    return tomllib.loads(text[4:4 + match.start()])


def asset_path(value):
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError(f"Invalid local resource {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.name or not visible(path):
        raise ValueError(f"Invalid local resource {value!r}")
    return path


def destination(src, meta, target, default_section):
    section = meta.get("section", default_section)
    if section not in ("writing", "research"):
        raise ValueError(f"{src}: unknown section {section!r}")
    stem = src.parent.name if src.name == "index.md" else src.stem
    slug = meta.get("slug", stem.replace(".", "-"))
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise ValueError(f"{src}: set a lowercase URL slug")
    if any(k in meta for k in ("url", "aliases", "outputs", "build", "_build")):
        raise ValueError(f"{src}: use slug instead of overriding the output route")
    folder = "posts" if section == "writing" else "research"
    dest = target / folder / slug
    native = ROOT / "content" / folder / slug
    if dest.exists() or native.exists() or native.with_suffix(".md").exists():
        raise ValueError(f"{src}: duplicate route {folder}/{slug}")
    dest.mkdir(parents=True)
    return dest


def regular_files(reader):
    """Both archives have one enclosing directory. Never follow links."""
    for member in reader:
        if not member.isfile() or "\\" in member.name or ":" in member.name:
            continue
        path = PurePosixPath(*PurePosixPath(member.name).parts[1:])
        if path.parts and path.name.casefold() != "info.typ" and not any(
            part.startswith(".") for part in path.parts
        ):
            yield path, member


def unpack_sources(reader, root):
    for path, member in regular_files(reader):
        output = root / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(reader.extractfile(member).read())


def manuscript_sources(reader, root, notes, revision):
    # The private build root is separate from the directory mounted by Hugo.
    unpack_sources(reader, root)
    if notes is None:
        ref = github(f"repos/nostalume/noteloom/contents/manus?ref={revision}")
        if ref.get("type") != "submodule":
            raise ValueError("Expected a pinned Manus submodule")
        url = f"https://codeload.github.com/nostalume/Manus/tar.gz/{ref['sha']}"
        templates = download(url)
    else:
        entry = subprocess.check_output(
            ["git", "-C", notes, "ls-tree", revision, "manus"], text=True
        ).split()
        if not entry or entry[1] != "commit":
            return
        templates = subprocess.check_output([
            "git", "-C", notes / "manus", "archive", "--format=tar", "--prefix=manus/", entry[2]
        ])
    with tarfile.open(fileobj=io.BytesIO(templates)) as archive:
        unpack_sources(archive, root / "manus")


def entry_date(src, notes, revision):
    if notes is None:
        query = urlencode({"sha": revision, "path": str(src), "per_page": 1})
        latest = github(f"repos/nostalume/noteloom/commits?{query}")[0]
        return latest["commit"]["committer"]["date"][:10]
    local = subprocess.check_output([
        "git", "-C", notes, "log", "-1", "--format=%cI", revision, "--", str(src)
    ], text=True).strip()
    return datetime.fromisoformat(local).astimezone(timezone.utc).date().isoformat()


def typeset(src, root, target, notes, revision):
    """Only explicit publication metadata can turn a Typst entry into a page."""
    entry = root / src
    expr = "(flags: query(<publication>).map(it => it.value), titles: query(title).map(it => it.body))"
    if not shutil.which("typst"):
        raise RuntimeError(f"{src}: install Typst 0.15.1 to build selected manuscripts")
    args = ["--root", root, "--input", "personal=false"]
    info = json.loads(subprocess.check_output(
        ["typst", "eval", *args, "--in", entry, "--format", "json", expr], cwd=root
    ))
    flags = info["flags"]
    if not flags:
        return False
    if len(flags) != 1 or not isinstance(flags[0], dict):
        raise ValueError(f"{src}: expected one publication dictionary")
    meta = flags[0]
    if meta.get("site") is not True or meta.get("draft", False):
        return False
    title = meta.get("title")
    if not title and info["titles"]:
        body = info["titles"][0]
        if isinstance(body, dict) and body.get("func") == "text":
            title = body.get("text")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{src}: provide a plain title in the publication metadata")
    published = date.fromisoformat(meta.get("date") or entry_date(src, notes, revision))
    summary = meta.get("summary", "")
    if not isinstance(summary, str):
        raise ValueError(f"{src}: use a plain string for summary")
    dest = destination(src, meta, target, "research")
    # Keep unchanged PDFs stable across scheduled builds.
    stamp = (published - date(1970, 1, 1)).days * 86400
    subprocess.run(["typst", "compile", *args, "--creation-timestamp", str(stamp),
                    entry, dest / "paper.pdf"], cwd=root, check=True)
    header = dict(title=title, date=published.isoformat(), type="pdf", document="paper.pdf",
                  showReadingTime=False, description=summary, summary=summary)
    (dest / "index.md").write_text(json.dumps(header, ensure_ascii=False), encoding="utf-8")
    return True


def select(archive, target, notes, revision, work):
    """Read tracked regular files only. Never mount a whole source directory."""
    chosen = []
    with tarfile.open(fileobj=io.BytesIO(archive)) as reader:
        files = {p: m for p, m in regular_files(reader) if visible(p)}
        papers = []
        for src, member in files.items():
            if src.suffix == ".typ" and b"<publication>" in reader.extractfile(member).read():
                papers.append(src)
            if src.suffix != ".md":
                continue
            text = reader.extractfile(member).read().decode("utf-8-sig").replace("\r\n", "\n")
            try:
                meta = front_matter(text)
            except ValueError as error:
                raise ValueError(f"{src}: {error}") from error

            # Preserve the one previously published route while the original note
            # still uses its pre-opt-in header. Explicit false always wins.
            legacy = src.as_posix() == "special-relativity.md"
            if meta.get("site", legacy) is not True or meta.get("draft", False):
                continue
            if not meta.get("title") or not meta.get("date"):
                raise ValueError(f"{src}: title and date are required")
            bundle = src.name == "index.md"
            dest = destination(src, meta, target, "research" if legacy else "writing")
            if legacy:
                fields = {"url": "posts/nostalgia/physics/sr/"}
                for name in ("summary", "description"):
                    if name not in meta:
                        fields[name] = "Lorentz transformations, spacetime symmetry and four-vector dynamics."
                header = "".join(f"{key} = {json.dumps(value)}\n" for key, value in fields.items())
                text = text.replace("+++\n", "+++\n" + header, 1)
            (dest / "index.md").write_text(text, encoding="utf-8")
            chosen.append(str(src))

            attachments = meta.get("attachments", [])
            if not isinstance(attachments, list):
                raise ValueError(f"{src}: attachments must be a list")
            resources = {asset_path(name) for name in attachments}
            if meta.get("type") == "pdf":
                doc = asset_path(meta.get("document"))
                if doc.suffix.lower() != ".pdf":
                    raise ValueError(f"{src}: document must name a PDF")
                resources.add(doc)
            if resources and not bundle:
                raise ValueError(f"{src}: use an index.md bundle for files")
            if bundle:
                resources.update(p.relative_to(src.parent) for p in files
                                 if p.is_relative_to(src.parent / "assets")
                                 and p.suffix.lower() in IMAGES)
            for relative in resources:
                source = src.parent / relative
                if source not in files or relative.suffix.lower() in (".md", ".html", ".typ", ".kra", ".psd"):
                    raise ValueError(f"{src}: missing or unsupported resource {relative}")
                output = dest / relative
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(reader.extractfile(files[source]).read())
        if papers:
            manuscript_sources(reader, work, notes, revision)
            for src in papers:
                if typeset(src, work, target, notes, revision):
                    chosen.append(str(src))
    return chosen


def download(url):
    # Only repeat reads interrupted in transit. Never replace a failed fetch with an empty site.
    for attempt in range(3):
        try:
            with urlopen(url, timeout=30) as response:
                return response.read()
        except HTTPError as error:
            if error.code not in (502, 503, 504) or attempt == 2:
                raise
        except (URLError, TimeoutError, ConnectionError, IncompleteRead):
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


def github(path):
    request = Request("https://api.github.com/" + path, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "nostalume-site",
    })
    return json.loads(download(request))


def portfolio():
    projects = []
    page = 1
    while True:
        batch = github(f"users/nostalume/repos?type=owner&per_page=100&page={page}")
        for repo in batch:
            if repo["private"] or repo["fork"] or "portfolio" not in repo["topics"]:
                continue
            name = repo["name"]
            releases = github(f"repos/nostalume/{name}/releases?per_page=1")
            home = repo["homepage"] or ""
            projects.append(dict(
                name=name, url=repo["html_url"], description=repo["description"] or "",
                homepage=home if urlsplit(home).scheme == "https" else "",
                license=(repo.get("license") or {}).get("spdx_id", ""),
                version=releases[0]["tag_name"] if releases else "",
                release=releases[0]["html_url"] if releases else "",
            ))
        if len(batch) < 100:
            return sorted(projects, key=lambda entry: entry["name"].casefold())
        page += 1


def prepare(notes, online):
    generated = ROOT / ".generated"
    if generated.is_symlink() or (generated.exists() and not (generated / "revision").is_file()):
        raise ValueError("Unrecognized .generated directory")
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".prepare-") as name:
        temp = Path(name)
        if notes is None:
            revision = github("repos/nostalume/noteloom/commits/main")["sha"]
            url = f"https://codeload.github.com/nostalume/noteloom/tar.gz/{revision}"
            archive = download(url)
        else:
            git = ["git", "-C", notes]
            revision = subprocess.check_output(
                [*git, "rev-parse", "--verify", "HEAD^{commit}"], text=True
            ).strip()
            archive = subprocess.check_output(
                [*git, "archive", "--format=tar", "--prefix=notes/", revision]
            )
        stage = temp / "new"
        (stage / "content").mkdir(parents=True)
        (stage / "data").mkdir()
        chosen = select(archive, stage / "content", notes, revision, temp / "typesetting")
        projects = portfolio() if online else []
        (stage / "data/portfolio.json").write_text(json.dumps(projects), encoding="utf-8")
        (stage / "revision").write_text(revision + "\n", encoding="ascii")
        print(f"Noteloom {revision} | {len(chosen)} entries | {len(projects)} projects")
        if generated.exists():
            generated.rename(temp / "previous")
        try:
            stage.rename(generated)
        except OSError:
            if (temp / "previous").exists():
                (temp / "previous").rename(generated)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=Path, help="Use HEAD of a local Noteloom checkout")
    parser.add_argument("--offline", action="store_true", help="Skip project discovery, requires --notes")
    parser.add_argument("--prepare", action="store_true", help="Prepare inputs for hugo server")
    parser.add_argument("--base-url", help="Override the site address for this build")
    args = parser.parse_args()
    if args.offline and not args.notes:
        parser.error("--offline requires --notes")
    prepare(args.notes, not args.offline)
    if not args.prepare:
        command = ["hugo", "--gc", "--minify", "--panicOnWarning",
                   "--printPathWarnings", "--cleanDestinationDir"]
        if args.base_url:
            command += ["--baseURL", args.base_url]
        subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
