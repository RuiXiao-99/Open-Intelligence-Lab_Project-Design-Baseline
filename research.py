"""Local research inbox. Python 3.11+."""
import argparse
import hashlib
import html
import json
import re
import sqlite3
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, unquote_plus
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

SOURCES = {
    "OpenAI": ("大模型", "https://openai.com/news/rss.xml"),
    "Hugging Face": ("大模型", "https://huggingface.co/blog/feed.xml"),
    "TechCrunch": ("创业与融资", "https://techcrunch.com/category/startups/feed/"),
    "MIT News": ("前沿研究", "https://news.mit.edu/rss/topic/artificial-intelligence2"),
    "GitHub Blog": ("产业应用", "https://github.blog/feed/"),
    "Crossref": ("前沿研究", "https://api.crossref.org/works?query.title=large+language+models&rows=20"),
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean(value):
    return " ".join(html.unescape(re.sub("<[^>]*>", " ", value)).split())


def canonical(url):
    parts = urlsplit(url)
    if any(ord(c) < 32 for c in url) or parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise ValueError("invalid source URL")
    query = "&".join(p for p in parts.query.split("&") if not
                     unquote_plus(p.split("=")[0]).lower().startswith(("utm_", "fbclid", "gclid")))
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", query, ""))


def parse(data):
    if data.lstrip().startswith(b"{"):
        for item in json.loads(data)["message"]["items"]:
            yield (next(iter(item.get("title") or []), ""), item.get("URL", ""),
                   str(item.get("published", {}).get("date-parts", [[]])[0]).strip("[]").replace(", ", "-"),
                   item.get("abstract", ""))
        return
    if b"<!DOCTYPE" in data.replace(b"\0", b"").upper():
        raise ValueError("DTD disabled")
    root = ET.fromstring(data)
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    if root.tag not in ("rss", "feed", "RDF"):
        raise ValueError("unsupported feed")
    for item in root.findall(".//item") + root.findall(".//entry"):
        link = next((x.get("href") or x.text or "" for x in item.findall("link")
                     if x.get("rel", "alternate") == "alternate"), "")
        yield (item.findtext("title") or "", link.strip(),
               item.findtext("pubDate") or item.findtext("published") or item.findtext("updated") or "",
               item.findtext("description") or item.findtext("summary") or item.findtext("content") or "")


def connect(folder):
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "library.db")
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS articles(
      id INTEGER PRIMARY KEY, source TEXT, topic TEXT, title TEXT, url TEXT,
      published TEXT, collected TEXT, excerpt TEXT, canonical TEXT UNIQUE, digest TEXT);
    CREATE TABLE IF NOT EXISTS translations(article INTEGER PRIMARY KEY,digest TEXT,zh TEXT,engine TEXT,stamp TEXT);
    CREATE TABLE IF NOT EXISTS runs(at TEXT, source TEXT, added INTEGER, status TEXT);
    """)
    return db


def ingest(db, source, topic, rows):
    added = skipped = 0
    with db:
        for title, url, date, body in rows:
            try:
                key = canonical(url)
            except ValueError:
                skipped += 1
                continue
            title, excerpt = clean(title), clean(body)
            if not title:
                skipped += 1
                continue
            digest = hashlib.sha256((excerpt or title).encode()).hexdigest()
            added += db.execute("""INSERT INTO articles VALUES(NULL,?,?,?,?,?,?,?,?,?)
                                ON CONFLICT(canonical) DO NOTHING""",
                                (source, topic, title, url, date, now(), excerpt, key, digest)).rowcount
        status = f"新增 {added} · 无效 {skipped}"
        db.execute("INSERT INTO runs VALUES(?,?,?,?)", (now(), source, added, status))
    print(source, status)


def fetch(url):
    for attempt in range(2):
        try:
            response = urlopen(Request(url, headers={"User-Agent": "OpenIntelligenceLab/0.2"}), timeout=15)
            break
        except OSError as exc:
            if attempt or hasattr(exc, "code"):
                raise
            import time
            time.sleep(2)
    with response:
        data = response.read(4_000_001)
        if len(data) > 4_000_000:
            raise ValueError("response too large")
        return data


def collect(db):
    successes = 0
    for name, (topic, url) in SOURCES.items():
        try:
            ingest(db, name, topic, parse(fetch(url)))
            successes += 1
        except (OSError, ValueError, ET.ParseError, KeyError, TypeError, IndexError, AttributeError) as exc:
            status = f"失败 · {type(exc).__name__} · {str(exc)[:140]}"
            print(name, status)
            with db:
                db.execute("INSERT INTO runs VALUES(?,?,?,?)", (now(), name, 0, status))
    return successes


def summary(text):
    if len(text) <= 620:
        return text
    cut = max(text.rfind(mark, 0, 620) for mark in (". ", "! ", "? ", "。"))
    return text[:cut+1] if cut > 180 else text[:620].rsplit(" ", 1)[0] + "…"


def enrich(db, limit):
    from html.parser import HTMLParser
    from urllib.request import build_opener, HTTPRedirectHandler
    from time import sleep

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    class Description(HTMLParser):
        def handle_starttag(self, tag, attrs):
            meta = dict(attrs)
            if tag == "meta" and (meta.get("name") or meta.get("property") or "").lower() in (
                    "description", "og:description", "twitter:description"):
                self.values.append(clean(meta.get("content") or ""))

    opener = build_opener(NoRedirect())
    hosts = {urlsplit(url).hostname for _, url in SOURCES.values()}
    db.execute('CREATE TABLE IF NOT EXISTS attempts(article INTEGER PRIMARY KEY,stamp TEXT)')
    attempts = 0
    for row in db.execute("SELECT * FROM articles WHERE excerpt='' ORDER BY COALESCE((SELECT stamp FROM attempts WHERE article=id),'') ASC,id DESC").fetchall():
        url = row["url"]
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in hosts or attempts >= limit:
            continue
        attempts += 1
        with db:
            db.execute('INSERT OR REPLACE INTO attempts VALUES(?,?)', (row['id'], now()))
        try:
            with opener.open(Request(url, headers={"User-Agent": "OpenIntelligenceLab/0.2"}), timeout=10) as res:
                parser = Description()
                parser.values = []
                parser.feed(res.read(300000).decode("utf8", "replace"))
            body = max(parser.values, key=len, default="")
            if body and body != row["title"]:
                with db:
                    db.execute("UPDATE articles SET excerpt=?,digest=? WHERE id=?",
                               (body, hashlib.sha256(body.encode()).hexdigest(), row["id"]))
                print("已补充", row["id"])
        except (OSError, ValueError) as exc:
            print(row["source"], type(exc).__name__)
        sleep(1)


def translate(db, limit):
    import argostranslate.package as packages
    import argostranslate.translate as translator

    def english_chinese(p):
        return p.from_code == "en" and p.to_code == "zh"

    model = next(filter(english_chinese, packages.get_installed_packages()), None)
    if not model:
        print("首次下载英译中模型…", flush=True)
        packages.update_package_index()
        model = next(filter(english_chinese, packages.get_available_packages()))
        packages.install_from_path(model.download())
    engine = "Argos en→zh " + str(model.package_version)
    for row in db.execute("""SELECT * FROM articles a WHERE NOT EXISTS
            (SELECT 1 FROM translations t WHERE t.article=a.id AND t.digest=a.digest)
            ORDER BY id DESC LIMIT ?""", (limit,)).fetchall():
        text = row["title"] + "\n\n" + summary(row["excerpt"])
        zh = translator.translate(text, "en", "zh")
        with db:
            db.execute("INSERT OR REPLACE INTO translations VALUES(?,?,?,?,?)",
                       (row["id"], row["digest"], zh, engine, now()))
        print("已翻译", row["id"], flush=True)


def render(db, folder):
    rows = db.execute("""SELECT a.*,count(*) OVER(PARTITION BY a.digest) AS copies,
                         t.zh,t.engine,t.stamp FROM articles a LEFT JOIN translations t
                         ON t.article=a.id AND t.digest=a.digest ORDER BY a.id DESC""").fetchall()
    runs = [" · ".join([r["at"],r["source"],r["status"]])
            for r in db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 12")]
    payload = json.dumps([[dict(r, summary=summary(r["excerpt"])) for r in rows], runs],
                         ensure_ascii=False).replace("<", "\\u003c")
    page = Path(__file__).with_name("reader.html").read_text(encoding="utf8").replace("__PAYLOAD__", payload)
    esc = html.escape
    report = ["# 研究资料索引", now(), "仅列来源记录，内容未经独立核实。"]
    for row in rows:
        r = {k: esc(str(v)) for k, v in dict(row).items()}
        flag = " · 文本重复" if row["copies"] > 1 else ""
        title = re.sub(r"([^\w\s])", r"\\\1", row["title"])
        report.extend([f"## {title}", f"{r['source']} · {r['topic']} · 未验证{flag}",
                       f"发布或更新 {r['published'] or '未知'} | 采集 {r['collected']}",
                       "<" + row["url"].replace(">", "%3E").replace("<", "%3C").replace(" ", "%20") + ">"])
    (folder / "index.html").write_text(page, encoding="utf8")
    (folder / "report.md").write_text("\n\n".join(report), encoding="utf8")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["demo", "collect", "view", "translate", "enrich"])
    cli.add_argument("--open", action="store_true")
    cli.add_argument("--limit", type=int, default=20)
    args = cli.parse_args()
    if args.limit < 1:
        cli.error("--limit must be positive")
    folder = Path(__file__).resolve().parent / ("demo-data" if args.mode == "demo" else "data")
    db = connect(folder)
    failed = False
    if args.mode == "demo":
        for i, topic in enumerate(sorted({x[0] for x in SOURCES.values()})):
            ingest(db, "演示数据", topic, [(f"示例 {i+1} · {topic}", f"https://example.org/{i}", "",
                                        f"{topic}：本条为虚构样例，仅用于测试检索和导出。")])
        with db:
            db.execute("""INSERT OR REPLACE INTO translations
               SELECT id,digest,title || char(10) || '这是用于测试对照阅读的虚构样例。','人工示例',?
               FROM articles WHERE source='演示数据'""", (now(),))
            db.execute("UPDATE articles SET excerpt='This fictional sample is for testing bilingual reading. ' WHERE source='演示数据'")
    elif args.mode == "collect":
        failed = not collect(db)
    elif args.mode == "translate":
        translate(db, args.limit)
    elif args.mode == "enrich":
        enrich(db, args.limit)
    render(db, folder)
    db.close()
    print(folder / "index.html")
    if args.open:
        webbrowser.open((folder / "index.html").as_uri())
    if failed:
        raise SystemExit("所有来源均失败，保留历史记录。")


if __name__ == "__main__":
    main()
