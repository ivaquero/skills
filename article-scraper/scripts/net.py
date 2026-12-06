#!/usr/bin/env python3
"""net —— 探测可达性、取文本、取图片，直连不通时自动改走图片代理。

只用标准库，所以换机器不用装任何东西。这里不含任何站点以外的常量，
URL 一律由调用方给出；唯一的内置地址是图片代理模板。

三个能力刻意分开，因为它们的失败方式不同：

    probe()        一次请求，只回答「通不通」，不重试——探测的意义就是尽快暴露封锁
    fetch_text()   取 HTML / JSON，带重试与编码回退
    fetch_image()  取二进制，先直连、再代理，两条路都用魔数确认拿到的真是图片
"""

import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from render import _atomic_write

#: 默认 UA。真实浏览器指纹，站点按它决定返回什么；需要时用 --ua 覆盖。
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

TIMEOUT = 30
PROBE_TIMEOUT = 15
RETRIES = 2

#: 图片代理模板。直连 pbs.twimg.com 一类域名常被网络策略挡住，而搜索引擎的
#: 缩略图服务往往可达，于是把它当成第二条下载通道。
IMAGE_PROXY = "https://www.bing.com/th?u={url}&w=1600&qlt=92"

#: 小于这个字节数的一律当错误页。真实配图极少小于 1 KB。
MIN_IMAGE_BYTES = 1024

_MAGIC = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"GIF8", ".gif"),
    (b"BM", ".bmp"),
)


@dataclass(frozen=True)
class ProbeResult:
    """一次探测的结论。`status` 是给人看的短句，不是状态码。"""

    url: str
    status: str

    @property
    def ok(self):
        return self.status.startswith("ok")

    def __str__(self):
        return f"{self.status:<34} {self.url}"


@dataclass(frozen=True)
class ImageResult:
    """一次图片下载的结论。`route` 说明是哪条通道拿到的。"""

    path: Path | None
    route: str
    detail: str = ""

    @property
    def ok(self):
        return self.path is not None


def _validate_url(url):
    """只放行公网 http/https，挡住 file:// 与本机/内网/云元数据地址。"""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"}:
        raise SystemExit("只支持 http/https")
    host = (parts.hostname or "").lower()
    if not host:
        raise SystemExit(f"URL 里没有主机名：{url}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        raise SystemExit(f"拒绝内网/本机地址：{host}")
    if host == "localhost" or host.endswith(".localhost"):
        raise SystemExit(f"拒绝本机域名：{host}")
    return url


def _request(url, ua):
    _validate_url(url)
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": ua,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )


def probe(url, ua=DEFAULT_UA, timeout=PROBE_TIMEOUT):
    """只问通不通。网络异常折成一行文字；非法 URL 直接 SystemExit。"""
    _validate_url(url)
    try:
        with urllib.request.urlopen(_request(url, ua), timeout=timeout) as resp:
            return ProbeResult(url, f"ok {resp.status}")
    except urllib.error.HTTPError as exc:
        return ProbeResult(url, f"http {exc.code}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return ProbeResult(url, f"unreachable ({getattr(exc, 'reason', exc)})")


def fetch_text(url, ua=DEFAULT_UA, timeout=TIMEOUT, retries=RETRIES):
    """取文本。失败重试，编码按响应头回退到 UTF-8，再回退到 replace。"""
    _validate_url(url)
    last = OSError(f"取不到 {url}")
    for _ in range(retries + 1):
        try:
            with urllib.request.urlopen(_request(url, ua), timeout=timeout) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
            try:
                return raw.decode(charset, errors="replace")
            except LookupError:
                return raw.decode("utf-8", errors="replace")
        except (urllib.error.URLError, OSError) as exc:
            last = exc
    raise last


def fetch_json(url, ua=DEFAULT_UA, timeout=TIMEOUT, retries=RETRIES):
    """取 JSON。文本里常有 BOM 或前后空白，先剥掉再解析。"""
    return json.loads(fetch_text(url, ua=ua, timeout=timeout, retries=retries).strip())


def _image_suffix(data):
    """魔数判定。返回后缀；不像图片时返回 None。"""
    if len(data) < MIN_IMAGE_BYTES:
        return None
    for magic, suffix in _MAGIC:
        if data.startswith(magic):
            return suffix
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def fetch_image(src, dest_dir, stem, ua=DEFAULT_UA, timeout=TIMEOUT, *, force=False):
    """下载一张图。直连优先，失败改走代理；两条路都要过魔数校验。

    落盘文件名是 `<stem><真实后缀>`，后缀取自字节而不是 URL——代理会把 png
    转成 jpeg，照 URL 命名就会得到一个扩展名撒谎的文件。
    """
    _validate_url(src)
    candidates = (
        ("direct", src),
        ("proxy", IMAGE_PROXY.format(url=urllib.parse.quote(src, safe=""))),
    )
    detail = ""
    for route, url in candidates:
        try:
            with urllib.request.urlopen(_request(url, ua), timeout=timeout) as resp:
                data = resp.read()
        except (urllib.error.URLError, OSError) as exc:
            detail = f"{route}: {getattr(exc, 'reason', exc)}"
            continue
        suffix = _image_suffix(data)
        if suffix is None:
            detail = f"{route}: 返回的不是图片（{len(data)} 字节）"
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = Path(dest_dir) / f"{stem}{suffix}"
        _atomic_write(path, data, force=force)
        return ImageResult(path, route)
    return ImageResult(None, "failed", detail)
