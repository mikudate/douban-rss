"""Shared 320px RSS cover renderer for Bangumi and Douban."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image, ImageOps

WIDTH = 320
MAX_BYTES = 12 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def sources(url):
    """Only fetch known image hosts. Prefer a source wider than 320px."""
    if re.fullmatch(r"https://img\d*\.doubanio\.com/[\w./%-]+", url):
        ref = "https://www.douban.com/" if "/lpic/" in url else "https://book.douban.com/"
        if re.search(r"/view/subject/[sml]/public/", url):
            return [(re.sub(r"/subject/[sml]/", f"/subject/{size}/", url), ref)
                    for size in ("m", "l", "s")]
        return [(url, ref)]
    if re.fullmatch(r"https://lain\.bgm\.tv/[\w./%-]+", url):
        return [(u, "https://bgm.tv/") for u in dict.fromkeys(
            (url, url.replace("/r/400/pic/", "/pic/")))]
    return []


def download(url, ref):
    req = Request(url, headers={"Referer": ref, "Accept": "image/*",
                                "User-Agent": "Mozilla/5.0 (compatible; CollectionRSS/1.0)"})
    with build_opener(NoRedirect).open(req, timeout=10) as res:
        data = res.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Cover exceeds 12 MiB")
    return data


def resize(data):
    with Image.open(BytesIO(data), formats=["JPEG", "WEBP", "PNG", "GIF"]) as original:
        if original.width * original.height > 24_000_000:
            raise ValueError("Oversized cover")
        image = ImageOps.exif_transpose(original)
        height = max(1, round(image.height * WIDTH / image.width))
        if height > 4096:
            raise ValueError("Invalid cover ratio")
        image = image.convert("RGBA").resize((WIDTH, height), Image.Resampling.LANCZOS)
        rgb = Image.new("RGB", image.size, "white")
        rgb.paste(image, mask=image.getchannel("A"))
        result = BytesIO()
        rgb.save(result, format="JPEG", quality=90, optimize=True)
        return result.getvalue(), height


def prepare(urls, root: Path, base: str):
    directory = root / "covers" / str(WIDTH)
    directory.mkdir(parents=True, exist_ok=True)

    def one(url):
        candidates = sources(url)
        if not candidates:
            return None
        name = sha256(candidates[0][0].encode()).hexdigest()[:24] + ".jpg"
        path = directory / name
        public = f"{base.rstrip('/')}/covers/{WIDTH}/{name}"
        if path.is_file():
            try:
                with Image.open(path) as cached:
                    if cached.width == WIDTH and cached.format == "JPEG":
                        return public, cached.height
            except OSError:
                pass
        for src, ref in candidates:
            try:
                data, height = resize(download(src, ref))
            except Exception as exc:
                error = str(exc).splitlines()[:1]
                continue
            path.write_bytes(data)
            return public, height
        print(f"::warning::Cover unavailable, using original URL {url} {error}")
        return None

    unique = list(dict.fromkeys(u for u in urls if u))
    # Different Douban size variants can map to the same file.
    canonical = {u: (sources(u) or [(u, "")])[0][0] for u in unique}
    keys = list(dict.fromkeys(canonical.values()))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip(keys, pool.map(one, keys)))
    print(f"Covers ready at {WIDTH}px: {sum(bool(v) for v in results.values())}/{len(keys)}")
    return {u: results[key] for u, key in canonical.items() if results[key]}


def cover_html(url, link, title, covers=None):
    if not url or not sources(url):
        return ""
    src, height = (covers or {}).get(url, (url, None))
    size = f'width="{WIDTH}"' + (f' height="{height}"' if height else "")
    return (f'<div style="text-align:center;margin:0 0 12px;"><a href="{escape(link)}">'
            f'<img src="{escape(src)}" alt="{escape(title)}" {size} '
            f'style="display:block;width:{WIDTH}px;max-width:100%;height:auto;margin:0 auto;'
            'border-radius:4px;"></a></div>')
