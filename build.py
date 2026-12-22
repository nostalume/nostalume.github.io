"""Assemble the public Hugo inputs from one committed Noteloom snapshot."""
import argparse
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import tomllib
from urllib.parse import urlsplit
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


def select(archive, target):
    """Read tracked regular files only. Never mount a whole source directory."""
    chosen = []
    with tarfile.open(fileobj=io.BytesIO(archive)) as reader:
        files = {}
        for member in reader:
            if not member.isfile() or "\\" in member.name or ":" in member.name:
                continue
            path = PurePosixPath(*PurePosixPath(member.name).parts[1:])
            if visible(path):
                files[path] = member
        for src, member in files.items():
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
            section = meta.get("section", "research" if legacy else "writing")
            if section not in ("writing", "research"):
                raise ValueError(f"{src}: unknown section {section!r}")
            slug = meta.get("slug", (src.parent.name if bundle else src.stem).replace(".", "-"))
            if not isinstance(slug, str) or not SLUG.fullmatch(slug):
                raise ValueError(f"{src}: set a lowercase URL slug")
            if any(k in meta for k in ("url", "aliases", "outputs", "build", "_build")):
                raise ValueError(f"{src}: use slug instead of overriding the output route")
            if legacy:
                fields = {"url": "posts/nostalgia/physics/sr/"}
                for name in ("summary", "description"):
                    if name not in meta:
                        fields[name] = "Lorentz transformations, spacetime symmetry and four-vector dynamics."
                header = "".join(f"{key} = {json.dumps(value)}\n" for key, value in fields.items())
                text = text.replace("+++\n", "+++\n" + header, 1)
            folder = "posts" if section == "writing" else "research"
            dest = target / folder / slug
            if dest.exists() or (ROOT / "content" / folder / slug).exists() or (
                ROOT / "content" / folder / (slug + ".md")
            ).exists():
                raise ValueError(f"{src}: duplicate route {folder}/{slug}")
            dest.mkdir(parents=True)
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
    return chosen


def github(path):
    request = Request("https://api.github.com/" + path, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "nostalume-site",
    })
    with urlopen(request, timeout=20) as response:
        return json.load(response)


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
            with urlopen(url, timeout=45) as response:
                archive = response.read()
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
        chosen = select(archive, stage / "content")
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
