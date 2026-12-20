"""Build a private portable reading desk from OIL and the v0.2 inbox."""
import json
import sqlite3
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def records(root):
    notes = root / "titles.json"
    notes = json.loads(notes.read_text(encoding="utf8")) if notes.exists() else {}
    items = {}
    queries = [
        ("data/database/oil.sqlite3", """SELECT doc_id,d.title,s.name,d.url,
         d.body,d.published_at,d.language FROM document d JOIN source s USING(source_id)"""),
        ("data/library.db", """SELECT canonical,title,source,url,excerpt,published,''
         FROM articles""")]
    for name, query in queries:
        path = root / name
        if not path.exists():
            continue
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            for key, title, source, url, body, date, lang in db.execute(query):
                if not url or urlsplit(url).scheme not in ("https", "http"):
                    continue
                zh, brief, passage = (notes.get(key, []) + ["", "", ""])[:3]
                entry = dict(passage=passage, title=title, source=source, url=url, body=body or "",
                             date=(date or "")[:30], lang=lang, zh=zh, brief=brief)
                old = items.setdefault(url, entry)
                if len(entry["body"]) > len(old["body"]):
                    old["body"] = entry["body"]
        finally:
            db.close()
    return sorted(items.values(), key=lambda r: (bool(r["brief"]), r["lang"]=="zh", bool(r["body"])), reverse=True)


def build(root):
    rows = records(root)
    if not rows:
        raise SystemExit("未找到资料，请检查 data/database/oil.sqlite3 或 data/library.db")
    template = (root / "desk.html").read_text(encoding="utf8")
    out = root / "data" / "READ.html"
    out.write_text(template.replace("__DATA__", json.dumps(rows, ensure_ascii=False).replace("<", r"\u003c")), encoding="utf8")
    print(len(rows), out)
    return out


if __name__ == "__main__":
    webbrowser.open(build(ROOT).as_uri())
