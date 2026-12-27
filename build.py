"""Assemble the public Hugo inputs from one committed Noteloom snapshot."""
import argparse
import hashlib
import io
import json
import os
from collections import Counter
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

import legacy_urls

ROOT = Path(__file__).resolve().parent
# Keep the workflow's read token out of Hugo, Typst and other child processes.
API_TOKEN = os.environ.pop("SITE_GITHUB_TOKEN", "")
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


def destination(src, meta, target, default_section, pages):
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
    route = f"{folder}/{slug}"
    previous = pages.get(route)
    can_group = src.suffix == ".typ" and "slug" in meta
    if previous and can_group and previous.get("groupable"):
        return dest, previous
    other = previous["sources"][0] if previous else None
    for path in (native, native.with_suffix(".md")):
        if path.exists():
            other = path.relative_to(ROOT).as_posix()
    if other:
        raise ValueError(f"{src} and {other}: duplicate route /{route}/. Set distinct slug values.")
    pages[route] = dict(sources=[str(src)], url=f"/{route}/", title=meta["title"], downloads=[])
    if can_group:
        pages[route]["groupable"] = True
    dest.mkdir(parents=True)
    return dest, pages[route]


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


# Reading copies use the same font files on the author’s machine and in CI.
NOTO = ("https://raw.githubusercontent.com/notofonts/noto-cjk/"
        "f8d157532fbfaeda587e826d4cd5b21a49186f7c/")
TERMES = "https://mirrors.ctan.org/fonts/tex-gyre/opentype/"
FONTS = {
    NOTO + "Serif/Variable/TTF/Subset/NotoSerifSC-VF.ttf":
        "5326cfb097e3ab26fcb39329752b5c0a439bf8d5c4649520e4b492939c352a09",
    NOTO + "Sans/Variable/TTF/Subset/NotoSansSC-VF.ttf":
        "d68bafcb48a2707749396aa12bbbd833cb70401f3a9a689fd2902c7e0d295964",
    TERMES + "texgyretermes-regular.otf":
        "cc3fe7c707b81428d23d54df3eadd9228a2bf6a4d43125d94df56f5f63134659",
    TERMES + "texgyretermes-bold.otf":
        "2fb3e952065fa153c7e4e64e04b98b9d79225739b6025aa3f0f0782d299ff61e",
    TERMES + "texgyretermes-italic.otf":
        "6dd103a1672e50568cd2f8a706ccd48443d44d7d073a59d2286f4e6f746575d6",
    TERMES + "texgyretermes-bolditalic.otf":
        "1bf6af99cb0e26c12951317032d79b96ae009551e59ccf02a5b24f325ecfec87",
}


def reading_fonts(online):
    cache = ROOT / ".fonts"
    if not online and not cache.is_dir():
        print("Offline preview uses installed fonts. Build once online to cache the reading fonts.")
        return []
    cache.mkdir(exist_ok=True)
    for url, digest in FONTS.items():
        path = cache / url.rsplit("/", 1)[1]
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            continue
        if not online:
            raise ValueError(f"{path.name} is missing or changed. Refresh the font cache online.")
        data = download(url)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{path.name} does not match its pinned font checksum")
        path.write_bytes(data)
    return ["--ignore-system-fonts", "--font-path", cache]


def entry_date(src, notes, revision):
    if notes is None:
        query = urlencode({"sha": revision, "path": str(src), "per_page": 1})
        latest = github(f"repos/nostalume/noteloom/commits?{query}")[0]
        return latest["commit"]["committer"]["date"][:10]
    local = subprocess.check_output([
        "git", "-C", notes, "log", "-1", "--format=%cI", revision, "--", str(src)
    ], text=True).strip()
    return datetime.fromisoformat(local).astimezone(timezone.utc).date().isoformat()


def typst_messages(result, root):
    return result.stderr.replace("\\\\?\\", "").replace(str(root) + os.sep, "").strip()


EDITION_LABELS = {"": "Original", "en": "English", "zh": "中文", "manus": "Manus", "prx": "PRX style"}


def pdf_pages(path):
    """Use the physical page count when Poppler is available."""
    if shutil.which("pdfinfo"):
        result = subprocess.run(["pdfinfo", path], capture_output=True, env=dict(os.environ, LC_ALL="C"))
        match = re.search(rb"(?m)^Pages:\s+(\d+)", result.stdout)
        if result.returncode == 0 and match:
            return int(match[1])
    return None


def write_manuscript(dest, page):
    # An unlabelled original always precedes the explicitly named editions.
    versions = page.pop("versions")
    ordered = [versions[key] for key in sorted(versions)]
    first = ordered[0]
    page["title"] = first["title"]
    page["sources"] = [v.pop("source") for v in ordered]
    page["downloads"] = [v["file"] for v in ordered]
    header = dict(title=first["title"], date=first["date"], type="pdf", document=first["file"],
                  showReadingTime=False, description=first["summary"], summary=first["summary"])
    if len(ordered) > 1 or "" not in versions:
        for item in ordered:
            pdf = dest / item["file"]
            item["pages"] = pdf_pages(pdf)
            item["kb"] = max(1, round(pdf.stat().st_size / 1024))
        header["editions"] = ordered
        header["othereditions"] = [v[field] for v in ordered[1:] for field in ("title", "summary")
                                   if v[field] and v[field] != first[field]]
    (dest / "index.md").write_text(json.dumps(header, ensure_ascii=False), encoding="utf-8")


def typeset(src, root, target, notes, revision, pages, fonts):
    """Only explicit publication metadata can turn a Typst entry into a page."""
    entry = str(src)
    expr = "(flags: query(<publication>).map(it => it.value), titles: query(title).map(it => it.body))"
    if not shutil.which("typst"):
        raise RuntimeError(f"{src}: install Typst 0.15.1 to build selected manuscripts")
    args = ["--root", root, "--input", "personal=false", "--input", "site=true",
            "--diagnostic-format", "short", *fonts]
    result = subprocess.run(
        ["typst", "eval", *args, "--in", entry, "--format", "json", expr],
        cwd=root, capture_output=True, encoding="utf-8",
    )
    if result.returncode:
        raise RuntimeError(
            f"{src}: could not read publication metadata. To withdraw a broken entry, "
            f"remove the entire <publication> declaration.\n{typst_messages(result, root)}"
        )
    info = json.loads(result.stdout)
    flags = info["flags"]
    if not flags:
        return
    if len(flags) != 1 or not isinstance(flags[0], dict):
        raise ValueError(f"{src}: expected one publication dictionary")
    meta = flags[0]
    if meta.get("site") is not True or meta.get("draft", False):
        return
    title = meta.get("title")
    if not title and info["titles"]:
        body = info["titles"][0]
        if isinstance(body, dict) and body.get("func") == "text":
            title = body.get("text")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"{src}: provide a plain title in the publication metadata")
    try:
        published = date.fromisoformat(meta.get("date") or entry_date(src, notes, revision))
    except (TypeError, ValueError) as error:
        raise ValueError(f"{src}: use a date like 2026-01-20") from error
    summary = meta.get("summary", "")
    if not isinstance(summary, str):
        raise ValueError(f"{src}: use a plain string for summary")
    code = meta.get("edition", "")
    if "edition" in meta and ("slug" not in meta or not isinstance(code, str) or not SLUG.fullmatch(code)):
        raise ValueError(f"{src}: edition requires an explicit slug and a lowercase identifier")
    dest, page = destination(src, dict(meta, title=title), target, "research", pages)
    versions = page.setdefault("versions", {})
    if code in versions:
        other = versions[code]["source"]
        raise ValueError(f"{src} and {other}: duplicate edition {code or '(original)'} for {page['url']}. "
                         "Use different edition identifiers or separate slugs.")
    filename = f"paper-{code}.pdf" if code else "paper.pdf"
    versions[code] = dict(source=str(src), file=filename, title=title, summary=summary,
                          label=EDITION_LABELS.get(code, code), date=published.isoformat())
    if not meta.get("date"):
        page.setdefault("dates", {})[str(src)] = f"{published} (entry commit)"
    # Keep unchanged PDFs stable across scheduled builds.
    stamp = (published - date(1970, 1, 1)).days * 86400
    result = subprocess.run(
        ["typst", "compile", *args, "--creation-timestamp", str(stamp),
         entry, dest / filename],
        cwd=root, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
    )
    messages = typst_messages(result, root)
    if result.returncode:
        raise RuntimeError(f"{src}: PDF compilation failed\n{messages}")
    missing = sorted(set(re.findall(r"unknown font family: (.+)", messages)))
    if missing:
        print(f"Warning  {src} uses fallback fonts for {', '.join(missing)}")
    warnings = Counter(
        re.sub(r":\d+:\d+: warning:", ": warning:", line) if line.startswith("@preview/") else line
        for line in messages.splitlines() if line and "unknown font family:" not in line
    )
    for line, count in warnings.items():
        print(line + (f" ({count} occurrences)" if count > 1 else ""))


def select(archive, target, notes, revision, work, online=False):
    """Read tracked regular files only. Never mount a whole source directory."""
    pages = {}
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
            if "edition" in meta or "editions" in meta:
                raise ValueError(f"{src}: use edition on a Typst entry")
            bundle = src.name == "index.md"
            dest, page = destination(src, meta, target, "research" if legacy else "writing", pages)
            if legacy:
                fields = {"url": legacy_urls.RELATIVITY}
                page["url"] = "/" + fields["url"]
                for name in ("summary", "description"):
                    if name not in meta:
                        fields[name] = "Lorentz transformations, spacetime symmetry and four-vector dynamics."
                header = "".join(f"{key} = {json.dumps(value)}\n" for key, value in fields.items())
                text = text.replace("+++\n", "+++\n" + header, 1)
            (dest / "index.md").write_text(text, encoding="utf-8", newline="\n")

            attachments = meta.get("attachments", [])
            if not isinstance(attachments, list):
                raise ValueError(f"{src}: attachments must be a list")
            resources = {asset_path(name) for name in attachments}
            if meta.get("type") == "pdf":
                doc = asset_path(meta.get("document"))
                if doc.suffix.lower() != ".pdf":
                    raise ValueError(f"{src}: document must name a PDF")
                resources.add(doc)
            page["downloads"] = sorted(str(item) for item in resources)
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
            fonts = reading_fonts(online)
            for src in papers:
                typeset(src, work, target, notes, revision, pages, fonts)
            for route, page in pages.items():
                if "versions" in page:
                    page.pop("groupable", None)
                    write_manuscript(target / route, page)
    return pages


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
    if API_TOKEN:
        request.add_unredirected_header("Authorization", "Bearer " + API_TOKEN)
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


def publication_report(stage, generated, pages, prefix):
    """Compare prepared inputs, including changed figures and compiled dependencies."""
    previous = generated / "selection.json"
    known = previous.is_file()
    old = json.loads(previous.read_text(encoding="utf-8")) if known else {}
    current = {}
    for key, page in pages.items():
        folder = stage / "content" / key
        files = {}
        for path in folder.rglob("*"):
            if path.is_file():
                with path.open("rb") as stream:
                    files[path.relative_to(folder).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
        current[page["url"]] = dict(page, files=files)
    (stage / "selection.json").write_text(json.dumps(current), encoding="utf-8")

    lines = ["Compared with the last local preparation" if known else "Initial local selection"]
    for url, page in sorted(current.items()):
        before = old.get(url)
        status = "Selected" if not known else "Added"
        if before:
            status = "Unchanged" if before["files"] == page["files"] else "Updated"
        lines.append(f"  {status}  {page['title']}  {prefix}{url}")
        for source in page["sources"]:
            date_hint = page.get("dates", {}).get(source)
            lines.append("    " + source + ("  " + date_hint if date_hint else ""))
        lines.extend("    " + prefix + url + name for name in page["downloads"])
    for url, page in sorted(old.items()):
        if url not in current:
            lines.append(f"  Withdrawn  {page['title']}  {prefix}{url}")
            lines.extend("    " + src for src in (page.get("sources") or [page["source"]]))
        remaining = current.get(url, {}).get("downloads", [])
        for name in page["downloads"]:
            if name not in remaining:
                lines.append(f"    Withdrawn  {prefix}{url}{name}")
    return "\n".join(lines)


def prepare(notes, online, base_url=""):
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
        chosen = select(archive, stage / "content", notes, revision, temp / "typesetting", online)
        # Private lookup tables for the render hook. Only selected sources enter the map.
        routes = {src: "/" + key for key, page in chosen.items() for src in page["sources"]}
        origins = {route: src for src, route in routes.items() if src.endswith(".md")}
        (stage / "data/noteloom.json").write_text(
            json.dumps(dict(routes=routes, origins=origins, excluded=sorted(EXCLUDED),
                            local=notes is not None)), encoding="utf-8"
        )
        projects = portfolio() if online else []
        (stage / "data/portfolio.json").write_text(json.dumps(projects), encoding="utf-8")
        (stage / "revision").write_text(revision + "\n", encoding="ascii")
        report = publication_report(stage, generated, chosen, urlsplit(base_url).path.rstrip("/"))
        if generated.exists():
            generated.rename(temp / "previous")
        try:
            stage.rename(generated)
        except OSError:
            if (temp / "previous").exists():
                (temp / "previous").rename(generated)
            raise
        print(f"Noteloom {revision} | pages {len(chosen)} | projects {len(projects)}")
        print(report, flush=True)


def render(base_url, *, local):
    command = ["hugo", "--gc", "--minify", "--printPathWarnings", "--cleanDestinationDir"]
    if base_url:
        command += ["--baseURL", base_url]
    if local:
        preview(command)
    else:
        subprocess.run([*command, "--panicOnWarning"], cwd=ROOT, check=True)
    legacy_urls.preserve(ROOT / "public")


def preview(command):
    # Local builds also explain which references turned into plain text.
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    print(result.stdout, end="")
    result.check_returncode()
    warnings = re.findall(r"(?m)^WARN[ \t]+(.+)$", result.stdout)
    if any(not warning.startswith("[noteloom] ") for warning in warnings):
        raise RuntimeError("Hugo reported warnings. Check the build output above.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=Path, help="Use HEAD of a local Noteloom checkout")
    parser.add_argument("--offline", action="store_true", help="Skip project discovery, requires --notes")
    parser.add_argument("--prepare", action="store_true", help="Prepare inputs for hugo server")
    parser.add_argument("--base-url", help="Override the site address for this build")
    args = parser.parse_args()
    if args.offline and not args.notes:
        parser.error("--offline requires --notes")
    prepare(args.notes, not args.offline, args.base_url or "")
    if not args.prepare:
        render(args.base_url, local=args.notes is not None)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Build failed. No changes or withdrawals deployed.\n{error}") from error
