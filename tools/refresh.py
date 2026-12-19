"""Generate two static Douban feeds. Python 3.12, standard library only."""
import html
import json
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import quote, urlencode

OUT = Path("feeds/douban")
CACHE = Path("data")
BASE = "https://mikudate.github.io/douban-rss"
KINDS = {"books": "book", "games": "game"}
SITES = {"books": "https://book.douban.com/", "games": "https://www.douban.com/game/"}
CST = timezone(timedelta(hours=8))
DC = "http://purl.org/dc/elements/1.1/"
ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("dc", DC)
ET.register_namespace("atom", ATOM)
escape = html.escape


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def douban(path):
    time.sleep(2)
    req = urllib.request.Request("https://m.douban.com/rexxar/api/v2/user/" + path,
                                 headers={"Referer": "https://m.douban.com/",
                                          "User-Agent": f"DoubanRSS/1.0 (+{BASE})"})
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.load(response)


def user_id(value):
    value = str(value).strip()
    match = re.fullmatch(r"(?:https?://(?:www|book|m)\.douban\.com/people/)?([\w.-]+)(?:/.*)?", value, re.ASCII)
    if not match or not re.search("[a-zA-Z0-9]", match[1]):
        raise ValueError(f"无效的豆瓣用户 ID：{value!r}")
    return match[1]


def book_year(value):
    # pubdate is usually a list. Old snapshots have a slash-separated subtitle.
    if isinstance(value, list):
        value = next(iter(value), "")
    match = re.search(r"(?:^|\s/\s)([0-9]{4})(?=年|[-./]\d|\s*/\s*|$)", str(value or "").strip())
    return match[1] if match else ""


def game_date(value):
    # Older snapshots ended the combined game subtitle with the release date.
    date = str(value or "").rsplit("/", 1)[-1].strip()
    return date if re.fullmatch(r"\d{4}(?:-\d{1,2}){0,2}", date) else ""


def normalize(payload, kind):
    rows = []
    for entry in payload["interests"]:
        s = entry["subject"]
        if entry["status"] != "done" or s["type"] != kind or entry.get("is_private"):
            continue
        sid = str(s["id"])
        if not sid.isdecimal():
            raise ValueError("无效的条目编号")
        when = datetime.fromisoformat(entry["create_time"])
        if when.tzinfo is None:
            when = when.replace(tzinfo=CST)
        info = s.get("card_subtitle") or ""
        if kind == "game":
            info = game_date(s.get("release_date")) or game_date(info)
        else:
            info = book_year(s.get("pubdate")) or book_year(info)
        rows.append(dict(id=sid, title=s["title"], date=when.isoformat(),
                         cover=s.get("cover_url") or (s.get("pic") or {}).get("normal", ""),
                         info=info,
                         rating=(entry.get("rating") or {}).get("value") or 0,
                         score=(s.get("rating") or {}).get("value") or 0,
                         comment=entry.get("comment") or "", tags=entry.get("tags") or []))
    if not rows and payload.get("total") != 0:
        raise ValueError("豆瓣没有返回有效的公开收藏")
    return rows


def card(row, kind, user, name):
    sid, title = row["id"], row["title"]
    if kind == "book":
        url = f"https://book.douban.com/subject/{sid}/"
        profile = f"https://book.douban.com/people/{user}/collect"
    else:
        url = f"https://www.douban.com/game/{sid}/"
        profile = f"https://www.douban.com/people/{user}/games?action=collect"
    parts = []
    # Use a higher-resolution source for high-DPI readers and the Bangumi display width.
    cover = re.sub(r"/view/subject/[lm]/public/", "/view/subject/s/public/", row["cover"])
    if re.fullmatch(r"https://[\w.-]+\.doubanio\.com/[^ ]+", cover):
        parts.append(f'<a href="{url}"><img src="{escape(cover)}" width="100" '
                     f'align="left" referrerpolicy="no-referrer" alt="{escape(title)}" '
                     'style="margin:0 12px 8px 0;border-radius:4px;"></a>')
    # A single line break also works in readers that strip inline margin styles.
    lines = [f'<b><a href="{url}">{escape(title)}</a></b>']
    if kind == "game":
        info = game_date(row["info"])
    else:
        info = " · ".join(filter(None, [book_year(row["info"]), "书籍", "读过"]))
    if info:
        lines.append(f'<small>{escape(info)}</small>')
    stars = int(row["rating"])
    rating = "★" * stars + "☆" * (5 - stars) + f" {stars}/5" if stars else "未评分"
    score = f'{row["score"]:.1f}/10' if row["score"] else "暂无"
    lines.extend([f"个人评分：{rating}", f"豆瓣评分：{score}"])
    lines.extend(escape(line.strip()) for line in row["comment"].splitlines() if line.strip())
    tags = [t.strip() for t in row["tags"] if t and t.strip()]
    if tags:
        lines.append("<small>" + escape(" ".join("#" + t for t in tags[:8])) + "</small>")
    lines.append(f'<small>来自 <a href="{profile}">{escape(name)}</a> · {row["date"][:10]}'
                 f' · <a href="{url}">查看条目</a></small>')
    parts.append("<br>".join(lines))
    return dict(title=f"[{name}] {title}", url=url, description="".join(parts), date=row["date"])


def transform(cards):
    """Serve only this list to RSSHub on loopback. No filesystem access."""
    payload = json.dumps({"items": cards}, ensure_ascii=False).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/items.json":
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        source = f"http://127.0.0.1:{server.server_port}/items.json"
        rules = urlencode(dict(title="Douban", item="items", itemTitle="title", itemLink="url",
                               itemDesc="description", itemPubDate="date"))
        url = "http://127.0.0.1:1200/rsshub/transform/json/" + quote(source, safe="") + "/" + rules
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(url, timeout=50) as response:
                items = ET.parse(response).findall("./channel/item")
        finally:
            server.shutdown()
    expected = {c["url"] for c in cards}
    if not items or {i.findtext("link") for i in items} != expected:
        raise ValueError(f"RSSHub 条目不完整：{len(items)}/{len(cards)}")
    return items


def render(feed, sources):
    slug, title = feed["slug"], feed["title"]
    kind = KINDS[slug]
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = title
    ET.SubElement(channel, "link").text = SITES[slug]
    counts = []
    merged = {}
    for user, uid, name, rows in sources:
        counts.append(f"{name}（{len(rows)} 条）")
        if not rows:
            continue
        cards = [card(row, kind, user, name) for row in rows]
        index = {c["url"]: row for c, row in zip(cards, rows)}
        for item in transform(cards):
            url = item.findtext("link")
            row = index[url]
            guid = f"douban/{kind}/{uid}/{row['id']}"
            clean = ET.Element("item")
            for field in ("title", "link", "description"):
                value = item.findtext(field)
                if not value:
                    raise ValueError(f"RSSHub 缺少 {field}")
                ET.SubElement(clean, field).text = value
            ET.SubElement(clean, "guid", isPermaLink="false").text = guid
            ET.SubElement(clean, f"{{{DC}}}creator").text = name
            dt = datetime.fromisoformat(row["date"]).astimezone(timezone.utc)
            ET.SubElement(clean, "pubDate").text = format_datetime(dt, usegmt=True)
            merged[guid] = clean
        print(f"{slug} / {user}: RSSHub OK ({len(cards)})")
    ET.SubElement(channel, "description").text = "豆瓣用户收藏：" + ("、".join(counts) or "暂未添加用户")
    ET.SubElement(channel, "language").text = "zh-CN"
    ET.SubElement(channel, "category").text = "豆瓣"
    ET.SubElement(channel, "generator").text = "RSSHub + douban-rss"
    image = ET.SubElement(channel, "image")
    ET.SubElement(image, "url").text = BASE + "/icon.png"
    ET.SubElement(image, "title").text = title
    ET.SubElement(image, "link").text = channel.findtext("link")
    ET.SubElement(image, "width").text = "100"
    ET.SubElement(image, "height").text = "100"
    ET.SubElement(channel, f"{{{ATOM}}}icon").text = BASE + "/icon.png"
    ET.SubElement(channel, f"{{{ATOM}}}logo").text = BASE + "/icon.png"
    ET.SubElement(channel, f"{{{ATOM}}}link", href=f"{BASE}/douban/{slug}.xml",
                  rel="self", type="application/rss+xml")
    ET.SubElement(channel, f"{{{ATOM}}}link", rel="icon", type="image/png", href=BASE + "/icon.png")
    channel.extend(sorted(merged.values(), key=lambda i: parsedate_to_datetime(i.findtext("pubDate")), reverse=True))
    return root


def write_xml(root, path):
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def main():
    feeds = read("douban-feeds.json")["feeds"]
    if sorted(f["slug"] for f in feeds) != sorted(KINDS):
        raise ValueError("请保留 books 和 games 两栏")
    profiles = read("profiles.json")
    CACHE.mkdir(exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    opml = ET.Element("opml", version="2.0")
    ET.SubElement(ET.SubElement(opml, "head"), "title").text = "豆瓣友邻"
    body = ET.SubElement(opml, "body")
    folder = ET.SubElement(body, "outline", text="豆瓣", title="豆瓣")
    active = {}
    updated = errors = 0
    for feed in feeds:
        slug, title = feed["slug"], feed["title"]
        kind = KINDS[slug]
        sources, used = [], set()
        for value in feed["users"]:
            user = user_id(value)
            try:
                if user not in profiles:
                    p = douban(user)
                    profiles[user] = [str(p["id"]), p["name"]]
                uid, name = profiles[user]
                if not re.fullmatch("[0-9]+", uid):
                    raise ValueError("无效的豆瓣数字 ID")
                if uid in used:
                    continue
                used.add(uid)
                active[user] = profiles[user]
                path = CACHE / f"{slug}-{uid}.json"
                try:
                    rows = normalize(douban(f"{uid}/interests?type={kind}&status=done&count=30"), kind)
                    if not rows and path.exists() and read(path):
                        raise ValueError("收藏突然清空，保留旧数据")
                    save(path, rows)
                    updated += 1
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    if not path.exists():
                        raise
                    print(f"::warning::{slug}/{user} 暂用上次数据：{exc}")
                    errors += 1
                    rows = read(path)
                sources.append((user, uid, name, rows))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors += 1
                print(f"::warning::{slug}/{user} 获取失败：{exc}")
        if feed["users"] and not sources:
            raise RuntimeError(f"{slug} 全部获取失败，停止发布")
        write_xml(render(feed, sources), OUT / f"{slug}.xml")
        ET.SubElement(folder, "outline", type="rss", text=title, title=title,
                      xmlUrl=f"{BASE}/douban/{slug}.xml", htmlUrl=SITES[slug])
    write_xml(opml, OUT / "douban.opml")
    save("profiles.json", active)
    keep = {f"{f['slug']}-{active[user_id(v)][0]}.json" for f in feeds for v in f["users"] if user_id(v) in active}
    for path in CACHE.glob("*.json"):
        if re.fullmatch(r"(books|games)-[0-9]+\.json", path.name) and path.name not in keep:
            path.unlink()
    if errors and not updated:
        raise RuntimeError("全部数据源请求失败，保留已发布版本")


if __name__ == "__main__":
    main()
