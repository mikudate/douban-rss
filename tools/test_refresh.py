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

    def test_small_covers(self):
        for kind, path in (("book", "view/subject/l/public"), ("game", "lpic")):
            row = r.normalize({"interests": [example(kind)]}, kind)[0]
            row["cover"] = f"https://img3.doubanio.com/{path}/s42.jpg"
            desc = r.card(row, kind, "1", "甲")["description"]
            self.assertIn('src="https://img3.doubanio.com/mpic/s42.jpg"', desc)
            self.assertIn('width="72"', desc)
            self.assertIn("height:auto", desc)

    def test_empty(self):
        root = r.render({"slug": "games", "title": "玩过"}, [])
        self.assertEqual(root.findall("channel/item"), [])
        self.assertTrue(root.findtext("channel/description"))
        with self.assertRaises(ValueError):
            r.normalize({"interests": [], "total": 9}, "game")
