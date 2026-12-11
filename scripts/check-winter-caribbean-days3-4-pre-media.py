#!/usr/bin/env python3
"""Validate Winter Caribbean Days 3–4 in pre-media or strict final-media mode."""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://rosesdispatch.com/"

ARTICLES = {
    "dominica-waterfalls-not-beach-chairs.html": {
        "title": "Dominica Is for Waterfalls, Not Beach Chairs",
        "date": "2026-12-09",
        "date_text": "December 9, 2026",
        "label": "Day 3 of 25 · Winter Caribbean",
        "images": [
            "dominica-day3-waterfall-compressed.jpg",
            "dominica-day3-rose-trail-compressed.jpg",
            "dominica-day3-geothermal-pool-compressed.jpg",
            "dominica-day3-black-sand-coast-compressed.jpg",
        ],
    },
    "grenada-beyond-grand-anse.html": {
        "title": "Grenada Beyond Grand Anse",
        "date": "2026-12-10",
        "date_text": "December 10, 2026",
        "label": "Day 4 of 25 · Winter Caribbean",
        "images": [
            "grenada-day4-grand-anse-compressed.jpg",
            "grenada-day4-rose-spice-market-compressed.jpg",
            "grenada-day4-interior-waterfall-compressed.jpg",
            "grenada-day4-fort-george-sunset-compressed.jpg",
        ],
    },
}

EXPECTED_MEDIA: list[str] = []
for article in ARTICLES.values():
    for derivative in article["images"]:
        EXPECTED_MEDIA.extend([derivative.replace("-compressed.jpg", ".jpg"), derivative])
EXPECTED_MEDIA_SET = set(EXPECTED_MEDIA)
EXPECTED_DERIVATIVES = {name for name in EXPECTED_MEDIA if name.endswith("-compressed.jpg")}


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[tuple[str, str]] = []
        self.images: list[dict[str, str]] = []
        self.meta: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.title_text = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value for key, value in attrs if value is not None}
        if tag == "title":
            self._in_title = True
        if tag == "img" and "src" in values:
            self.images.append(values)
            self.refs.append(("src", values["src"]))
        if tag == "script" and "src" in values:
            self.refs.append(("src", values["src"]))
        if tag == "link" and "href" in values:
            self.links.append(values)
            self.refs.append(("href", values["href"]))
        if tag == "a" and "href" in values:
            self.refs.append(("href", values["href"]))
        if tag == "meta":
            self.meta.append(values)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_text += data


def parse_page(path: Path) -> tuple[str, PageParser]:
    text = path.read_text(encoding="utf-8")
    parser = PageParser()
    parser.feed(text)
    return text, parser


def local_target(page: Path, raw_ref: str) -> Path | None:
    parsed = urlsplit(unquote(raw_ref.strip()))
    if parsed.scheme in {"http", "https", "mailto", "tel", "data", "javascript"} or parsed.netloc:
        return None
    if not parsed.path:
        return None
    if parsed.path == "/":
        return ROOT / "index.html"
    target = ROOT / parsed.path.lstrip("/") if parsed.path.startswith("/") else page.parent / parsed.path
    if parsed.path.endswith("/"):
        target /= "index.html"
    return target.resolve()


def require(condition: bool, message: str, failures: list[str], passes: list[str]) -> None:
    if condition:
        passes.append(message)
    else:
        failures.append(message)


def meta_content(parser: PageParser, name: str) -> str:
    for item in parser.meta:
        if item.get("name") == name:
            return item.get("content", "")
    return ""


def check_local_references(
    page: Path,
    parser: PageParser,
    failures: list[str],
    allow_missing_media: bool,
) -> int:
    checked = 0
    for kind, ref in parser.refs:
        target = local_target(page, ref)
        if target is None:
            continue
        checked += 1
        if target.exists():
            continue
        if allow_missing_media and target.name in EXPECTED_DERIVATIVES:
            continue
        failures.append(f"{page.name}: broken local {kind}={ref!r}")
    return checked


def word_count(text: str) -> int:
    body = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", text, flags=re.I | re.S)
    body = re.sub(r"<[^>]+>", " ", body)
    return len(re.findall(r"\b[\w’'-]+\b", body))


def main() -> int:
    argument_parser = argparse.ArgumentParser(
        description="Validate Winter Caribbean Days 3–4 integration and media readiness."
    )
    argument_parser.add_argument(
        "--pre-media",
        action="store_true",
        help="allow all planned media to be absent while copy and integration are reviewed",
    )
    args = argument_parser.parse_args()

    failures: list[str] = []
    passes: list[str] = []
    page_data: dict[str, tuple[str, PageParser]] = {}

    missing_media = [name for name in EXPECTED_MEDIA if not (ROOT / name).exists()]
    present_media = [name for name in EXPECTED_MEDIA if (ROOT / name).exists()]
    require(len(EXPECTED_MEDIA) == 16 and len(EXPECTED_MEDIA_SET) == 16,
            "media manifest has exactly 8 original/derivative pairs (16 unique paths)", failures, passes)
    if args.pre_media:
        require(len(missing_media) == 16 and not present_media,
                "pre-media state has all 16 planned media files intentionally absent", failures, passes)
    else:
        require(not missing_media and len(present_media) == 16,
                "final state has all 8 originals and 8 compressed derivatives", failures, passes)
        for name in present_media:
            try:
                with Image.open(ROOT / name) as image:
                    image.verify()
                if name.endswith("-compressed.jpg"):
                    with Image.open(ROOT / name) as image:
                        require(image.size == (1400, 788),
                                f"{name}: derivative is exactly 1400×788", failures, passes)
            except (OSError, SyntaxError) as exc:
                failures.append(f"{name}: unreadable image: {exc}")

    for filename, expected in ARTICLES.items():
        path = ROOT / filename
        require(path.is_file(), f"{filename}: article file exists", failures, passes)
        if not path.is_file():
            continue
        text, parser = parse_page(path)
        page_data[filename] = (text, parser)
        canonical = SITE + filename
        description = meta_content(parser, "description")
        canonical_count = sum(1 for link in parser.links if link.get("rel") == "canonical" and link.get("href") == canonical)
        article_images = [item.get("src", "") for item in parser.images if item.get("src", "") in EXPECTED_DERIVATIVES]
        originals = [name.replace("-compressed.jpg", ".jpg") for name in expected["images"]]

        require(parser.title_text.strip() == f'{expected["title"]} — Rose\'s Travel Dispatch',
                f"{filename}: exact HTML title", failures, passes)
        require(70 <= len(description) <= 160,
                f"{filename}: meta description length is 70–160 characters ({len(description)})", failures, passes)
        require(canonical_count == 1,
                f"{filename}: canonical URL appears exactly once", failures, passes)
        require('meta name="robots" content="index, follow"' in text,
                f"{filename}: index/follow metadata present", failures, passes)
        require("G-K2X5PEWP2V" in text,
                f"{filename}: analytics marker present", failures, passes)
        require(text.count("AI image disclosure:") == 1 and "AI-generated editorial illustrations" in text,
                f"{filename}: explicit AI-image disclosure appears once", failures, passes)
        require(text.count(expected["label"]) == 1,
                f"{filename}: exact campaign label appears once", failures, passes)
        require(expected["date_text"] in text and "Research accessed December 10, 2026" in text,
                f"{filename}: article date and access date are correct", failures, passes)
        require(article_images == expected["images"],
                f"{filename}: exactly four compressed article images appear in requested order", failures, passes)
        require(len(article_images) == 4 and len(set(article_images)) == 4 and len(parser.images) == 4,
                f"{filename}: exactly four unique article images and no extras", failures, passes)
        require(all(image.get("src", "").endswith("-compressed.jpg") for image in parser.images),
                f"{filename}: production HTML references only compressed article assets", failures, passes)
        rose_images = [image for image in parser.images if "Rose," in image.get("alt", "")]
        require(len(rose_images) == 1 and rose_images[0].get("src") in {
                    "dominica-day3-rose-trail-compressed.jpg",
                    "grenada-day4-rose-spice-market-compressed.jpg",
                },
                f"{filename}: exactly one approved Rose scene", failures, passes)
        require(not any(original in text for original in originals),
                f"{filename}: no original image is referenced by HTML", failures, passes)
        require(all(image.get("width") == "1400" and image.get("height") == "788" for image in parser.images if image.get("src", "") in EXPECTED_DERIVATIVES),
                f"{filename}: all planned images declare 1400×788 16:9 dimensions", failures, passes)
        require("figure img" in text and "height:auto" in text,
                f"{filename}: responsive image height override present", failures, passes)
        require(".gov" not in text.lower(),
                f"{filename}: no .gov source or URL appears", failures, passes)
        checked = check_local_references(path, parser, failures, args.pre_media)
        reference_note = "; planned derivatives are allowed absent" if args.pre_media else ""
        passes.append(f"{filename}: checked {checked} local references{reference_note}")
        passes.append(f"{filename}: prose/visible-text count {word_count(text)} words")

    home = ROOT / "index.html"
    hub = ROOT / "winter-caribbean.html"
    for page in [home, hub]:
        require(page.is_file(), f"{page.name}: integration page exists", failures, passes)
        if not page.is_file():
            continue
        text, parser = parse_page(page)
        for filename, expected in ARTICLES.items():
            cover = expected["images"][0]
            require(text.count(f'href="{filename}"') == 1,
                    f"{page.name}: links {filename} exactly once", failures, passes)
            require(text.count(cover) == 1,
                    f"{page.name}: uses {cover} exactly once", failures, passes)
        checked = check_local_references(page, parser, failures, args.pre_media)
        reference_note = "; planned derivatives are allowed absent" if args.pre_media else ""
        passes.append(f"{page.name}: checked {checked} local references{reference_note}")

    day2 = (ROOT / "st-lucia-beyond-the-pitons.html").read_text(encoding="utf-8")
    day3 = page_data.get("dominica-waterfalls-not-beach-chairs.html", ("", PageParser()))[0]
    day4 = page_data.get("grenada-beyond-grand-anse.html", ("", PageParser()))[0]
    require(day2.count('href="dominica-waterfalls-not-beach-chairs.html"') == 1,
            "adjacent nav: Day 2 links forward to Day 3 exactly once", failures, passes)
    require(day3.count('href="st-lucia-beyond-the-pitons.html"') == 1 and day3.count('href="grenada-beyond-grand-anse.html"') == 1,
            "adjacent nav: Day 3 has one Day 2 previous and one Day 4 next link", failures, passes)
    require(day4.count('href="dominica-waterfalls-not-beach-chairs.html"') == 1,
            "adjacent nav: Day 4 links back to Day 3 exactly once", failures, passes)
    require("day-5" not in day4.lower() and "day5" not in day4.lower() and "anguilla-quiet-island-33-beaches.html" not in day4,
            "adjacent nav: Day 4 contains no Day 5 URL or placeholder", failures, passes)

    sitemap = ROOT / "sitemap.xml"
    require(sitemap.is_file(), "sitemap.xml exists", failures, passes)
    if sitemap.is_file():
        try:
            root = ET.parse(sitemap).getroot()
            records: dict[str, list[str]] = {}
            for node in root.findall("{*}url"):
                loc = node.findtext("{*}loc", default="")
                records.setdefault(loc, []).append(node.findtext("{*}lastmod", default=""))
            for filename, expected in ARTICLES.items():
                canonical = SITE + filename
                require(records.get(canonical) == [expected["date"]],
                        f"sitemap: {filename} appears once with lastmod {expected['date']}", failures, passes)
            require(records.get(SITE) == ["2026-12-10"],
                    "sitemap: homepage lastmod is 2026-12-10", failures, passes)
            require(records.get(SITE + "winter-caribbean.html") == ["2026-12-10"],
                    "sitemap: hub lastmod is 2026-12-10", failures, passes)
        except ET.ParseError as exc:
            failures.append(f"sitemap XML does not parse: {exc}")

    mode = "pre-media" if args.pre_media else "final-media"
    print(f"Winter Caribbean Days 3–4 {mode} validation")
    for item in passes:
        print(f"PASS: {item}")
    for name in missing_media:
        print(f"EXPECTED-MISSING: {name}")
    if args.pre_media and present_media:
        for name in present_media:
            print(f"UNEXPECTED-PRESENT: {name}")
    if failures:
        print(f"FAIL: {len(failures)} check(s) failed")
        for failure in failures:
            print(f"- {failure}")
        return 1
    if args.pre_media:
        print(f"PASS: all checks complete; {len(missing_media)} absent media files are expected at this production-prep stage")
    else:
        print("PASS: all checks complete; copy, integration, originals, derivatives, and local references are ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
