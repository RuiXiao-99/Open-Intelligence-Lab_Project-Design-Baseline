import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import research as app

RSS = b'<rss><channel><item><title>News</title><link>https://a.org/x?utm_source=a</link></item></channel></rss>'


class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = app.connect(self.folder)
        self.addCleanup(self.db.close)

    def test_repeat(self):
        for data in (RSS, RSS.replace(b'?utm_source=a', b'#top')):
            app.ingest(self.db, "test", "AI", app.parse(data))
        rows = self.db.execute("select * from articles").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertIn("utm_source", rows[0]["url"])

    def test_atom(self):
        data = b'<feed xmlns="urn:test"><entry><title>A</title><link href="https://a.org"/></entry></feed>'
        self.assertEqual(next(app.parse(data))[1], "https://a.org")

    def test_crossref(self):
        data = b'{"message":{"items":[{"title":["Paper"],"URL":"https://doi.org/x","published":{"date-parts":[[2026,1]]}}]}}'
        self.assertEqual(next(app.parse(data))[:3], ("Paper", "https://doi.org/x", "2026-1"))

    @patch("research.fetch", side_effect=[TimeoutError(), b"<bad", RSS, RSS, RSS, RSS])
    def test_partial_failure(self, fetch):
        self.assertEqual(app.collect(self.db), 4)
        self.assertEqual(self.db.execute("select count(*) from runs").fetchone()[0], 6)

    def test_export(self):
        app.ingest(self.db, "test", "AI", [("A", "javascript:alert(1)", "", ""),
                    ("B", "https://a.org", "", "&lt;script&gt;alert(1)")])
        app.render(self.db, self.folder)
        page = (self.folder / "index.html").read_text(encoding="utf8")
        self.assertNotIn("javascript:", page)
        self.assertNotIn("<script>alert", page)
        self.assertIn("<https://a.org>", (self.folder / "report.md").read_text(encoding="utf8"))


    def test_upgrade(self):
        self.db.execute("DROP TABLE translations")
        app.ingest(self.db, "legacy", "AI", [("Title", "https://a.org", "", "Text")])
        db = app.connect(self.folder)
        self.addCleanup(db.close)
        db.execute("INSERT INTO translations SELECT id,digest,'译文','test','today' FROM articles")
        app.render(db, self.folder)
        page = (self.folder / "index.html").read_text(encoding="utf8")
        for word in ["译文", "Title", "Text"]:
            self.assertIn(word, page)

    def test_summary(self):
        self.assertEqual(app.summary(""), "")
        self.assertEqual(app.summary("Short"), "Short")
        self.assertLessEqual(len(app.summary("Long. " * 200)), 621)

    @patch("urllib.request.build_opener")
    def test_enrich(self, opener):
        opener.return_value.open.return_value.__enter__.return_value.read.return_value = (
            b'<meta property="og:description" content="New summary">')
        app.ingest(self.db, "test", "AI", [("A", "https://github.blog/a", "", ""),
                                          ("B", "https://example.org/x", "", "")])
        with patch("time.sleep"):
            app.enrich(self.db, 2)
        self.assertEqual(opener.return_value.open.call_count, 1)
        self.assertEqual(self.db.execute("SELECT excerpt FROM articles WHERE title='A'").fetchone()[0], "New summary")

if __name__ == "__main__":
    unittest.main()
