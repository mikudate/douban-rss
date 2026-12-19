import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import refresh as r


def example(kind="book", status="done", private=False):
    return {"status": status, "is_private": private, "create_time": "2026-12-11 04:03:13",
            "comment": "<b>&", "rating": {"value": 4},
            "subject": {"id": "42", "type": kind, "title": "A & B"}}


def fake_rsshub(cards):
    for card in cards:
        item = ET.Element("item")
        for key, src in (("title", "title"), ("link", "url"), ("description", "description")):
            ET.SubElement(item, key).text = card[src]
        yield item


class FeedTest(unittest.TestCase):
    def test_users(self):
        self.assertEqual(r.user_id("https://book.douban.com/people/fangwu/collect"), "fangwu")
        self.assertEqual(r.user_id(123), "123")
        with self.assertRaises(ValueError):
            r.user_id("")

    def test_done_only(self):
        values = [example("game"), example("game", "mark"), example("game", "doing"),
                  example("game", private=True), example()]
        rows = r.normalize({"interests": values}, "game")
        self.assertEqual(len(rows), 1)
        card = r.card(rows[0], "game", "5", "Test")
        self.assertEqual(card["url"], "https://www.douban.com/game/42/")
        self.assertIn("&lt;b&gt;&amp;", card["description"])
        self.assertIn("★★★★☆", card["description"])

    @patch("refresh.transform", fake_rsshub)
    def test_distinct_readers(self):
        rows = r.normalize({"interests": [example()]}, "book")
        root = r.render({"slug": "books", "title": "读过"},
                        [("one", "1", "甲", rows), ("two", "2", "乙", rows)])
        items = root.findall("channel/item")
        self.assertEqual(len({i.findtext("guid") for i in items}), 2)
        self.assertEqual(items[0].findtext("pubDate"), "Thu, 10 Dec 2026 20:03:13 GMT")

    def test_channel_icon(self):
        for slug in ("books", "games"):
            channel = r.render({"slug": slug, "title": slug}, []).find("channel")
            self.assertEqual(channel.findtext("image/url"), r.BASE + "/icon.png")
            self.assertEqual(channel.findtext("image/title"), channel.findtext("title"))
            self.assertEqual(channel.findtext("image/link"), channel.findtext("link"))
            self.assertEqual(channel.findtext("category"), "豆瓣")

            self.assertEqual(channel.findtext(f"{{{r.ATOM}}}icon"), r.BASE + "/icon.png")
            self.assertEqual(channel.findtext(f"{{{r.ATOM}}}logo"), r.BASE + "/icon.png")

    def test_bangumi_cover_size(self):
        for kind, path in (("book", "view/subject/l/public"), ("game", "lpic")):
            row = r.normalize({"interests": [example(kind)]}, kind)[0]
            row["cover"] = f"https://img3.doubanio.com/{path}/s42.jpg"
            desc = r.card(row, kind, "1", "甲")["description"]
            expected = "view/subject/s/public" if kind == "book" else "lpic"
            self.assertIn(f'src="https://img3.doubanio.com/{expected}/s42.jpg"', desc)
            self.assertIn('width="100"', desc)
            self.assertNotIn("72px", desc)

    def test_game_metadata_and_cached_subtitle(self):
        game = example("game")
        subtitle = "视觉小说/文字冒险/PC/Mac/Linux/AMENTEAM/2026-12-01"
        game["subject"].update(title="AMEN: The Quiet Exodus", card_subtitle=subtitle,
                               release_date="2026-12-01")
        row = r.normalize({"interests": [game]}, "game")[0]
        self.assertEqual(row["info"], "2026-12-01")
        for info in (row["info"], subtitle, "冒险/PC/Mac/Studio", ""):
            desc = r.card(dict(row, info=info), "game", "5", "Test")["description"]
            self.assertIn("AMEN: The Quiet Exodus", desc)
            self.assertNotRegex(desc, "视觉小说|文字冒险|PC|Mac|Linux|AMENTEAM|Studio")
            self.assertEqual("2026-12-01" in desc, info.endswith("2026-12-01"))
            self.assertNotIn("<br><br>", desc)
            self.assertNotIn("<small></small>", desc)

    def test_compact_lines(self):
        row = r.normalize({"interests": [example()]}, "book")[0]
        row.update(info="真門浩平 / 2024 / 東京創元社", tags=["真门浩平"],
                   comment="  首行\r\n   \r\nSome words & more  \n")
        desc = r.card(row, "book", "5", "Test")["description"]
        self.assertNotIn("<p>", desc)
        self.assertIn("2024 · 书籍 · 读过</small><br>个人评分：★★★★☆ 4/5", desc)
        self.assertNotRegex(desc, "真門浩平|東京創元社")
        self.assertIn("豆瓣评分：暂无<br>首行<br>Some words &amp; more<br>"
                      "<small>#真门浩平</small><br><small>来自", desc)
        row.update(info="", comment="\n", tags=[])
        desc = r.card(row, "book", "5", "Test")["description"]
        self.assertIn("</b><br><small>书籍 · 读过</small><br>个人评分", desc)
        self.assertIn("豆瓣评分：暂无<br><small>来自", desc)

    def test_book_year(self):
        book = example()
        book["subject"].update(pubdate=["2024-3-29"], card_subtitle="作者 / 出版社")
        self.assertEqual(r.normalize({"interests": [book]}, "book")[0]["info"], "2024")
        self.assertEqual(r.book_year("氷川透 / 2000年06月 / 原書房"), "2000")
        self.assertEqual(r.book_year("加藤元 / 青岛出版社"), "")
        self.assertEqual(r.book_year([]), "")

    def test_empty(self):
        root = r.render({"slug": "games", "title": "玩过"}, [])
        self.assertEqual(root.findall("channel/item"), [])
        self.assertTrue(root.findtext("channel/description"))
        with self.assertRaises(ValueError):
            r.normalize({"interests": [], "total": 9}, "game")
