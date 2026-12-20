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
    with urlopen(Request(url, headers={"User-Agent": "OpenIntelligenceLab/0.1"}), timeout=15) as response:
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
            status = f"失败 · {type(exc).__name__}"
            print(name, status)
            with db:
                db.execute("INSERT INTO runs VALUES(?,?,?,?)", (now(), name, 0, status))
    return successes


def render(db, folder):
    rows = db.execute("""SELECT *, count(*) OVER(PARTITION BY digest) AS copies
                         FROM articles ORDER BY id DESC""").fetchall()
    esc = html.escape
    topics = sorted({r["topic"] for r in rows})
    page = """<!doctype html><html lang="zh"><meta charset=utf-8>
    <meta name=viewport content="width=device-width,initial-scale=1">
    <title>研究收件箱</title><style>
    body{max-width:840px;margin:5vh auto;padding:0 5%;background:#f5f6f2;color:#182f37;font:16px/1.65 system-ui}
    small,a{color:#006d62} article{background:white;padding:22px;margin:16px 0;border-radius:12px}
    input,select{padding:12px;border:1px solid #bdd0cb;border-radius:8px;font:inherit;max-width:90%}
    h2{font-size:19px}p{overflow-wrap:anywhere}summary{cursor:pointer}
    </style><small>OPEN INTELLIGENCE LAB　/　01</small><h1>研究收件箱</h1>
    <input id=q placeholder="搜索标题、来源或摘要"> <select id=t><option value="">全部主题</option>"""
    page += "".join(f"<option>{esc(x)}</option>" for x in topics)
    page += '</select> <span id=n></span><details><summary>最近采集记录 · UTC</summary>'
    for run in db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 12"):
        page += "<div>" + esc(" · ".join([run["at"], run["source"], run["status"]])) + "</div>"
    page += "</details>"
    report = ["# 研究资料索引", now(), "仅列来源记录，内容未经独立核实。"]
    for row in rows:
        r = {k: esc(str(v)) for k, v in dict(row).items()}
        flag = " · 文本重复" if row["copies"] > 1 else ""
        page += f"""<article data-topic="{r['topic']}"><small>{r['topic']}　/　{r['source']} · 未验证{flag}</small>
        <h2><a href="{r['url']}" target="_blank" rel="noreferrer">{r['title']} ↗</a></h2>
        <p>{r['excerpt'] or '来源未提供摘要'}</p>
        <small>发布或更新 {r['published'] or '未知'}　采集 {r['collected']}</small></article>"""
        title = re.sub(r"([^\w\s])", r"\\\1", row["title"])
        report.extend([f"## {title}", f"{r['source']} · {r['topic']} · 未验证{flag}",
                       f"发布或更新 {r['published'] or '未知'} | 采集 {r['collected']}",
                       "<" + row["url"].replace(">", "%3E").replace("<", "%3C").replace(" ", "%20") + ">"])
    page += """<script>
    const q=document.querySelector('#q'),t=document.querySelector('#t');
    function filter(){
      let count=0;
      for(const a of document.querySelectorAll('article')){
        a.hidden=(t.value && t.value!==a.dataset.topic)||!a.textContent.toLowerCase().includes(q.value.toLowerCase());
        if(!a.hidden) count++;
      }
      document.querySelector('#n').textContent=count+' 条';
    }
    q.oninput=t.onchange=filter;filter();
    </script></html>"""
    (folder / "index.html").write_text(page, encoding="utf8")
    (folder / "report.md").write_text("\n\n".join(report), encoding="utf8")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["demo", "collect", "view"])
    cli.add_argument("--open", action="store_true")
    args = cli.parse_args()
    folder = Path(__file__).resolve().parent / ("demo-data" if args.mode == "demo" else "data")
    db = connect(folder)
    failed = False
    if args.mode == "demo":
        for i, topic in enumerate(sorted({x[0] for x in SOURCES.values()})):
            ingest(db, "演示数据", topic, [(f"示例 {i+1} · {topic}", f"https://example.org/{i}", "",
                                        f"{topic}：本条为虚构样例，仅用于测试检索和导出。")])
    elif args.mode == "collect":
        failed = not collect(db)
    render(db, folder)
    db.close()
    print(folder / "index.html")
    if args.open:
        webbrowser.open((folder / "index.html").as_uri())
    if failed:
        raise SystemExit("所有来源均失败，保留历史记录。")


if __name__ == "__main__":
    main()
