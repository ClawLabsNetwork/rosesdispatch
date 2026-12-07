#!/usr/bin/env python3
"""Fail fast if Winter Caribbean Day 1 is incomplete or locally broken."""

from __future__ import annotations

import re
import struct
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
ARTICLE_NAME = "winter-caribbean-warm-escapes-beyond-resort-bubble.html"
ARTICLE = ROOT / ARTICLE_NAME
EXPECTED_IMAGES = [
    "winter-caribbean-day1-cover-compressed.jpg",
    "winter-caribbean-day1-volcanic-road-compressed.jpg",
    "winter-caribbean-day1-quiet-beach-compressed.jpg",
    "winter-caribbean-day1-island-ferry-compressed.jpg",
]
EXPECTED_ORIGINALS = [name.replace("-compressed.jpg", ".jpg") for name in EXPECTED_IMAGES]
CANONICAL = f"https://rosesdispatch.com/{ARTICLE_NAME}"
MAX_WEB_IMAGE_BYTES = 500_000
MAX_WEB_IMAGE_WIDTH = 1400


class References(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[tuple[str, str]] = []
        self.image_sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value for key, value in attrs if value is not None}
        if tag == "img" and "src" in values:
            self.image_sources.append(values["src"])
            self.refs.append(("src", values["src"]))
        if tag == "script" and "src" in values:
            self.refs.append(("src", values["src"]))
        if tag == "link" and "href" in values:
            self.refs.append(("href", values["href"]))
        if tag == "a" and "href" in values:
            self.refs.append(("href", values["href"]))


def jpeg_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as image:
        if image.read(2) != b"\xff\xd8":
            raise ValueError("not a JPEG")
        while True:
            byte = image.read(1)
            while byte == b"\xff":
                byte = image.read(1)
            if not byte:
                break
            marker = byte[0]
            if marker in {0xD8, 0xD9}:
                continue
            length_bytes = image.read(2)
            if len(length_bytes) != 2:
                break
            length = struct.unpack(">H", length_bytes)[0]
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                data = image.read(length - 2)
                if len(data) < 5:
                    break
                return struct.unpack(">HH", data[1:5])[::-1]
            image.seek(length - 2, 1)
    raise ValueError("JPEG dimensions not found")


def local_target(page: Path, raw_ref: str) -> Path | None:
    ref = unquote(raw_ref.strip())
    parsed = urlsplit(ref)
    if parsed.scheme in {"http", "https", "mailto", "tel", "data", "javascript"} or parsed.netloc:
        return None
    path = parsed.path
    if not path:
        return None
    if path == "/":
        return ROOT / "index.html"
    if path.startswith("/"):
        candidate = ROOT / path.lstrip("/")
    else:
        candidate = page.parent / path
    if path.endswith("/"):
        candidate /= "index.html"
    return candidate.resolve()


def check_page_references(page: Path, failures: list[str]) -> References:
    parser = References()
    parser.feed(page.read_text(encoding="utf-8"))
    for kind, ref in parser.refs:
        target = local_target(page, ref)
        if target is not None and not target.exists():
            failures.append(f"{page.name}: broken local {kind}={ref!r}")
    return parser


def require(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    failures: list[str] = []
    require(ARTICLE.is_file(), f"missing article: {ARTICLE_NAME}", failures)
    if not ARTICLE.is_file():
        print("FAIL\n- " + "\n- ".join(failures))
        return 1

    article_text = ARTICLE.read_text(encoding="utf-8")
    require("<meta name=\"viewport\"" in article_text, "article lacks viewport metadata", failures)
    require("<meta name=\"description\"" in article_text, "article lacks meta description", failures)
    require(f'<link rel="canonical" href="{CANONICAL}">' in article_text, "canonical URL is missing or wrong", failures)
    require("G-K2X5PEWP2V" in article_text, "Google Analytics tag is missing", failures)
    require("25 Days of Winter Caribbean · Day 1 of 25" in article_text, "campaign label is missing or wrong", failures)
    require("@media (max-width:700px)" in article_text, "mobile breakpoint is missing", failures)

    article_refs = check_page_references(ARTICLE, failures)
    day1_refs = [source for source in article_refs.image_sources if source.startswith("winter-caribbean-day1-")]
    require(day1_refs == EXPECTED_IMAGES, f"article image order mismatch: {day1_refs!r}", failures)
    require(len(day1_refs) == 4 and len(set(day1_refs)) == 4, "article must reference exactly four unique Day 1 web images", failures)
    require(not any(name in article_text for name in EXPECTED_ORIGINALS), "article references an original instead of a compressed image", failures)

    for name in EXPECTED_ORIGINALS:
        path = ROOT / name
        require(path.is_file(), f"missing retained original: {name}", failures)

    for name in EXPECTED_IMAGES:
        path = ROOT / name
        require(path.is_file(), f"missing compressed web image: {name}", failures)
        if not path.is_file():
            continue
        require(path.stat().st_size <= MAX_WEB_IMAGE_BYTES, f"web image too large ({path.stat().st_size} bytes): {name}", failures)
        try:
            width, height = jpeg_dimensions(path)
            require(width <= MAX_WEB_IMAGE_WIDTH, f"web image too wide ({width}px): {name}", failures)
            require(width > height, f"web image is not horizontal ({width}x{height}): {name}", failures)
        except ValueError as exc:
            failures.append(f"invalid JPEG {name}: {exc}")

    for page_name in ["index.html", "winter-caribbean.html"]:
        page = ROOT / page_name
        require(page.is_file(), f"missing page: {page_name}", failures)
        if page.is_file():
            text = page.read_text(encoding="utf-8")
            require(f'href="{ARTICLE_NAME}"' in text, f"{page_name} does not link Day 1", failures)
            require("winter-caribbean-day1-cover-compressed.jpg" in text, f"{page_name} does not use the Day 1 cover", failures)
            check_page_references(page, failures)

    sitemap = ROOT / "sitemap.xml"
    require(sitemap.is_file(), "missing sitemap.xml", failures)
    if sitemap.is_file():
        try:
            root = ET.parse(sitemap).getroot()
            locations = [node.text for node in root.findall("{*}url/{*}loc")]
            require(locations.count(CANONICAL) == 1, "sitemap must contain the Day 1 canonical URL exactly once", failures)
        except ET.ParseError as exc:
            failures.append(f"sitemap XML does not parse: {exc}")

    if failures:
        print(f"FAIL: {len(failures)} Day 1 check(s) failed")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("PASS: Winter Caribbean Day 1 is locally complete")
    print(f"- article: {ARTICLE_NAME}")
    print("- metadata, canonical, analytics, campaign label, and mobile breakpoint present")
    print("- four retained originals and four optimized horizontal web images present")
    print("- article, homepage, hub, sitemap, and local references validated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
