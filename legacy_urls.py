"""Keep the public Nexus-Blog links and RSS identities across the move to the account site."""
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

PREFIX = "Nexus-Blog"
ORIGINAL = "https://nostalume.github.io/" + PREFIX + "/"
RELATIVITY = "posts/nostalgia/physics/sr/"
ARTICLES = (RELATIVITY, "posts/deploy-workflow1/", "posts/deploy-workflow2/")
TERMS = ("tag/deploy/", "tag/physics/", "tag/special-relativity/")
FEEDS = ("", "posts/", "tag/", *TERMS)
ATOM = "http://www.w3.org/2005/Atom"


def redirect(folder, target):
    # Only the fixed paths below can be destinations. Keep bookmarks to individual headings.
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Moved · Nostalume</title>
<link rel="canonical" href="/{target}"><meta name="robots" content="noindex">
<script>location.replace("/{target}" + location.search + location.hash)</script>
<noscript><meta http-equiv="refresh" content="0;url=/{target}"></noscript>
<a href="/{target}">Continue to Nostalume</a></html>
""", encoding="utf-8", newline="\n")


def include_relativity(posts, home, base):
    # Previously in Posts, now in Research. Only carry it forward while still published.
    items = posts.findall("item")
    url = base + RELATIVITY
    article = next((i for i in home.findall("item") if i.findtext("link") == url), None)
    if article is None or any(i.findtext("link") == url for i in items):
        return
    for item in items:
        posts.remove(item)
    items.append(article)
    items.sort(key=lambda i: parsedate_to_datetime(i.findtext("pubDate")), reverse=True)
    posts.extend(items)
    if items[0] is article and posts.find("lastBuildDate") is not None:
        posts.find("lastBuildDate").text = article.findtext("pubDate")


def write_feed(path, feed):
    path.write_bytes(ET.tostring(feed.getroot(), encoding="utf-8", xml_declaration=True))


def preserve(public):
    """Run on clean Hugo output so withdrawn pages never survive through old links."""
    home = ET.parse(public / "index.xml")
    base = home.findtext("channel/link")
    prefix = urlsplit(base).path.strip("/")
    if prefix and prefix != PREFIX:
        return

    old = public if prefix else public / PREFIX
    old_url = base if prefix else base + PREFIX + "/"
    if not prefix:
        for path in (*FEEDS, *ARTICLES, "archives/", "search/"):
            if (public / path / "index.html").is_file():
                redirect(old / path, path)
                if path in ("posts/", *TERMS):
                    redirect(old / path / "page/1", path)

    ET.register_namespace("atom", ATOM)
    ET.register_namespace("content", "http://purl.org/rss/1.0/modules/content/")
    guids = {base + path: ORIGINAL + path for path in (*ARTICLES, *TERMS)}
    for path in (*FEEDS, "research/"):
        source = public / path / "index.xml"
        if not source.is_file():
            continue
        feed = home if not path else ET.parse(source)
        channel = feed.find("channel")
        for item in channel.findall("item"):
            link = item.findtext("link")
            if link in guids:
                item.find("guid").text = guids[link]
        if not prefix:
            write_feed(source, feed)
        if path in FEEDS:
            if path == "posts/":
                include_relativity(channel, home.find("channel"), base)
            self_link = channel.find(f"{{{ATOM}}}link[@rel='self']")
            self_link.set("href", old_url + path + "index.xml")
            write_feed(old / path / "index.xml", feed)
