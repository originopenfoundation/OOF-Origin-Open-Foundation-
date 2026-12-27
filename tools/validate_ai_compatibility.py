#!/usr/bin/env python3
"""Validate OOF AI discovery metadata without changing website content."""

from __future__ import annotations

import argparse
import json
import html
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from PIL import Image

import build_ai_compatibility as discovery


ROOT = Path(__file__).resolve().parents[1]
START = "<!-- OOF AI DISCOVERY START -->"
END = "<!-- OOF AI DISCOVERY END -->"
BLOCK_RE = re.compile(re.escape(START) + r".*?" + re.escape(END) + r"\s*", re.S)
BASE_URL = "https://originopenfoundation.org/"
SOCIAL_IMAGE_MINIMUM = (1200, 630)
LOCALIZED_LANGUAGES = {
    "de": "de-DE",
    "zh-cn": "zh-CN",
    "zh-hk": "zh-HK",
    "ja": "ja-JP",
    "es": "es-ES",
    "pt": "pt-PT",
    "fr": "fr-FR",
    "hi": "hi-IN",
    "ko": "ko-KR",
    "ru": "ru-RU",
    "it": "it-IT",
    "ar": "ar",
}


def text_content(source: str) -> str:
    source = BLOCK_RE.sub("", source)
    source = re.sub(r"<head\b.*?</head>", " ", source, flags=re.I | re.S)
    source = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", source, flags=re.I | re.S)
    source = re.sub(r"<[^>]+>", " ", source)
    return re.sub(r"\s+", " ", html.unescape(source)).strip()


def public_pages() -> list[Path]:
    pages = []
    candidates = sorted(ROOT.rglob("*.html"), key=lambda item: item.relative_to(ROOT).as_posix().casefold())
    for path in candidates:
        relative_parts = path.relative_to(ROOT).parts
        if ".git" in path.parts or relative_parts[:2] == ("ai-incidents", "assessment-report") or (
            relative_parts
            and relative_parts[0] in {"exports", ".tmp", "tmp", "node_modules", "test-results", "analytics-admin"}
        ):
            continue
        if "</head>" in path.read_text(encoding="utf-8").lower():
            pages.append(path)
    return pages


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def alias_target(page_relative: str) -> str | None:
    return discovery.alias_target(page_relative)


def expected_language(page_relative: str) -> str:
    return LOCALIZED_LANGUAGES.get(page_relative.split("/", 1)[0].casefold(), "en")


def meta_values(block: str, attribute: str, name: str) -> list[str]:
    return re.findall(
        rf'<meta\s+{attribute}=["\']{re.escape(name)}["\']\s+content=["\']([^"\']*)["\']',
        block,
        re.I,
    )


def validate_social_image(url: str, page_relative: str, errors: list[str]) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.casefold() != "originopenfoundation.org":
        errors.append(f"{page_relative}: social image must use an absolute OriginOpen HTTPS URL")
        return
    image_path = ROOT / unquote(parsed.path.lstrip("/"))
    if not image_path.is_file():
        errors.append(f"{page_relative}: social image is missing from the public site")
        return
    if image_path.suffix.casefold() not in {".png", ".jpg", ".jpeg"}:
        errors.append(f"{page_relative}: social image must be PNG or JPEG")
        return
    if image_path.stat().st_size > 5 * 1024 * 1024:
        errors.append(f"{page_relative}: social image exceeds 5 MB")
        return
    with Image.open(image_path) as image:
        if image.format not in {"PNG", "JPEG"}:
            errors.append(f"{page_relative}: social image MIME does not match a supported raster format")
        if image.width < SOCIAL_IMAGE_MINIMUM[0] or image.height < SOCIAL_IMAGE_MINIMUM[1]:
            errors.append(f"{page_relative}: social image is smaller than 1200x630")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--allow-visible-changes",
        action="store_true",
        help="Validate an intentional uncommitted content update; CI remains strict by default.",
    )
    args = parser.parse_args()
    errors: list[str] = []
    pages = public_pages()
    canonicals: set[str] = set()
    descriptions: set[str] = set()
    titles: set[str] = set()

    for path in pages:
        source = path.read_text(encoding="utf-8")
        page_relative = relative(path)
        target_relative = alias_target(page_relative)
        if target_relative is None:
            title_matches = re.findall(r"<title\b[^>]*>(.*?)</title>", source, re.I | re.S)
            if len(title_matches) != 1:
                errors.append(f"{relative(path)}: expected one document title, found {len(title_matches)}")
            else:
                title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", title_matches[0]))).strip()
                if not title:
                    errors.append(f"{relative(path)}: empty document title")
                elif title.casefold() in titles:
                    errors.append(f"{relative(path)}: duplicate document title")
                titles.add(title.casefold())
            language = expected_language(page_relative)
            if not re.search(rf'<html\b[^>]*\blang=["\']{re.escape(language)}["\']', source, re.I):
                errors.append(f"{relative(path)}: missing expected document language {language}")
            if not re.search(r'<meta\s+name=["\']viewport["\']', source, re.I):
                errors.append(f"{relative(path)}: missing viewport metadata")
        blocks = re.findall(re.escape(START) + r"(.*?)" + re.escape(END), source, re.S)
        if len(blocks) != 1:
            errors.append(f"{relative(path)}: expected one AI metadata block, found {len(blocks)}")
            continue
        block = blocks[0]
        description_matches = re.findall(r'<meta name="description" content="([^"]+)"', source, re.I)
        if len(description_matches) != 1:
            errors.append(f"{relative(path)}: expected one meta description, found {len(description_matches)}")
        else:
            description = html.unescape(description_matches[0]).strip()
            if not description:
                errors.append(f"{relative(path)}: empty meta description")
            elif target_relative is None and description.casefold() in descriptions:
                errors.append(f"{relative(path)}: duplicate meta description")
            if target_relative is None:
                descriptions.add(description.casefold())
        social_fields = (("property", "og:title"), ("property", "og:description"), ("property", "og:url"), ("property", "og:image"), ("property", "og:image:alt"), ("name", "twitter:card"), ("name", "twitter:title"), ("name", "twitter:description"), ("name", "twitter:image"), ("name", "twitter:image:alt"))
        social_values: dict[str, str] = {}
        for attribute, name in social_fields:
            values = meta_values(block, attribute, name)
            if len(values) != 1:
                errors.append(f"{relative(path)}: expected one social metadata value for {name}, found {len(values)}")
            elif not values[0].strip():
                errors.append(f"{relative(path)}: empty social metadata value for {name}")
            else:
                social_values[name] = html.unescape(values[0]).strip()
        if social_values.get("twitter:card") != "summary_large_image":
            errors.append(f"{relative(path)}: Twitter card must be summary_large_image")
        if social_values.get("og:image") and social_values.get("twitter:image") and social_values["og:image"] != social_values["twitter:image"]:
            errors.append(f"{relative(path)}: Open Graph and Twitter image URLs differ")
        if social_values.get("og:image"):
            validate_social_image(social_values["og:image"], relative(path), errors)
        canonical_tags = re.findall(r"""<link\b(?=[^>]*\brel\s*=\s*['"]canonical['"])[^>]*>""", source.partition("</head>")[0], re.I)
        if len(canonical_tags) != 1:
            errors.append(f"{relative(path)}: expected one canonical link, found {len(canonical_tags)}")
        canonical_match = re.search(r'<link rel="canonical" href="([^"]+)"', block)
        if not canonical_match:
            errors.append(f"{relative(path)}: missing canonical URL")
        else:
            canonical = canonical_match.group(1)
            canonical_relative = target_relative or page_relative
            if canonical_relative == "index.html":
                expected_canonical = BASE_URL
            elif canonical_relative.endswith("/index.html"):
                expected_canonical = BASE_URL + quote(unquote(canonical_relative.removesuffix("index.html")), safe="/-._~()")
            else:
                expected_canonical = BASE_URL + quote(unquote(canonical_relative), safe="/-._~()")
            if canonical != expected_canonical:
                errors.append(f"{relative(path)}: canonical URL does not match its file path")
            if target_relative is None and canonical in canonicals:
                errors.append(f"{relative(path)}: duplicate canonical URL {canonical}")
            if target_relative is None:
                canonicals.add(canonical)
        if target_relative is not None:
            if 'content="noindex, follow"' not in block:
                errors.append(f"{relative(path)}: alias is missing noindex, follow")
            json_match = None
        else:
            json_match = re.search(r'<script type="application/ld\+json">(.*?)</script>', block, re.S)
        if target_relative is None and not json_match:
            errors.append(f"{relative(path)}: missing JSON-LD")
        elif json_match:
            try:
                data = json.loads(json_match.group(1))
                if data.get("url") != canonical_match.group(1) if canonical_match else False:
                    errors.append(f"{relative(path)}: JSON-LD URL differs from canonical")
                title_match = re.search(r"<title>(.*?)</title>", source, re.I | re.S)
                if title_match:
                    expected_name = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", title_match.group(1)))).strip()
                    if data.get("name") != expected_name:
                        errors.append(f"{relative(path)}: JSON-LD name differs from the page title")
                if not data.get("name") or not data.get("inLanguage"):
                    errors.append(f"{relative(path)}: incomplete JSON-LD identity")
                version_match = re.search(
                    r"<(?:b|strong)>\s*Version\s*:\s*</(?:b|strong)>\s*(.*?)(?=<br\s*/?>|</p>|</a>|</div>)",
                    source,
                    re.I | re.S,
                )
                if version_match:
                    expected_version = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", version_match.group(1)))).strip()
                    if expected_version and data.get("version") != expected_version:
                        errors.append(f"{relative(path)}: JSON-LD version differs from the explicit page version")
                breadcrumb = data.get("breadcrumb", {})
                if breadcrumb.get("@type") != "BreadcrumbList" or len(breadcrumb.get("itemListElement", [])) < 2:
                    errors.append(f"{relative(path)}: missing machine-readable breadcrumb")
            except json.JSONDecodeError as exc:
                errors.append(f"{relative(path)}: invalid JSON-LD: {exc}")

        if relative(path) == "index.html":
            scripts = re.findall(r'<script type="application/ld\+json">(.*?)</script>', block, re.S)
            entities = []
            for script in scripts:
                try:
                    entities.extend(json.loads(script).get("@graph", []))
                except json.JSONDecodeError:
                    pass
            entity_types = {item.get("@type") for item in entities}
            if not {"Organization", "WebSite"}.issubset(entity_types):
                errors.append("index.html: missing Organization or WebSite structured data")

        headings = re.findall(r"<h[1-6]\b([^>]*)>", source, re.I)
        for heading in headings:
            if "data-oof-section-id" not in heading or not re.search(r'\bid=["\'][^"\']+["\']', heading, re.I):
                errors.append(f"{relative(path)}: heading without a stable section ID")
                break
        if "<main" not in source.casefold() or "<article" not in source.casefold():
            errors.append(f"{relative(path)}: missing main/article semantic structure")
        if headings and not all("aria-level" in heading and "role=" in heading for heading in headings):
            errors.append(f"{relative(path)}: heading hierarchy is not machine-readable")

        try:
            baseline = subprocess.check_output(
                ["git", "show", f"HEAD:{relative(path)}"], cwd=ROOT, stderr=subprocess.DEVNULL
            ).decode("utf-8")
        except subprocess.CalledProcessError:
            baseline = None
        if baseline is not None and text_content(source) != text_content(baseline) and not args.allow_visible_changes:
            errors.append(f"{relative(path)}: visible page text changed")

    graph = json.loads((ROOT / "data" / "oof-site-knowledge-graph.json").read_text(encoding="utf-8"))
    graph_pages = [item for item in graph.get("@graph", []) if str(item.get("@id", "")).endswith("#webpage")]
    canonical_pages = [path for path in pages if alias_target(relative(path)) is None]
    knowledge_pages = [path for path in canonical_pages if expected_language(relative(path)) == "en"]
    knowledge_urls = set()
    for path in knowledge_pages:
        page_relative = relative(path)
        if page_relative == "index.html":
            knowledge_urls.add(BASE_URL)
        elif page_relative.endswith("/index.html"):
            knowledge_urls.add(BASE_URL + quote(unquote(page_relative.removesuffix("index.html")), safe="/-._~()"))
        else:
            knowledge_urls.add(BASE_URL + quote(unquote(page_relative), safe="/-._~()"))
    if len(graph_pages) != len(knowledge_pages):
        errors.append(f"Knowledge graph has {len(graph_pages)} pages; expected {len(knowledge_pages)}")
    graph_urls = {item.get("url") for item in graph_pages}
    if graph_urls != knowledge_urls:
        errors.append("Knowledge graph and canonical English page sets differ")

    def linked_file_exists(url: str) -> bool:
        parsed_path = unquote(urlparse(url or "").path.lstrip("/"))
        if not parsed_path:
            parsed_path = "index.html"
        elif str(urlparse(url or "").path).endswith("/"):
            parsed_path = f"{parsed_path.rstrip('/')}/index.html"
        return (ROOT / parsed_path).is_file()

    for item in graph_pages:
        for link in item.get("relatedLink", []):
            if not linked_file_exists(link):
                errors.append(f'Knowledge graph link target is missing: {item.get("url")} -> {link}')

    typed = json.loads((ROOT / "data" / "oof-typed-relationships.json").read_text(encoding="utf-8"))
    allowed_types = set(typed.get("relationshipTypes", []))
    if not allowed_types or not typed.get("relationships"):
        errors.append("Typed relationship graph is empty")
    for relation in typed.get("relationships", []):
        if relation.get("type") not in allowed_types:
            errors.append(f"Unknown typed relationship: {relation}")
        for field in ("source", "target"):
            if not linked_file_exists(relation.get(field, "")):
                errors.append(f"Typed relationship has missing {field}: {relation}")

    sitemap_root = ET.parse(ROOT / "sitemap.xml").getroot()
    namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    sitemap_urls = {element.text for element in sitemap_root.findall("sm:url/sm:loc", namespace)}
    if sitemap_urls != canonicals:
        errors.append("Sitemap and canonical page sets differ")

    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    if f"Sitemap: {BASE_URL}sitemap.xml" not in robots or "Allow: /" not in robots or "OAI-SearchBot" not in robots:
        errors.append("robots.txt does not expose the sitemap and full crawl access")

    llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
    for required in (
        "sitemap.xml",
        "oof-site-knowledge-graph.json",
        "oof-typed-relationships.json",
        "oof-url-registry.json",
        "oof-url-alias-registry.json",
        "oof-version-registry.json",
        "data/knowledge/manifest.json",
        "data/knowledge/objects-core.json",
        "data/knowledge/representations.json",
        "data/knowledge/relationships.json",
        "search-index.json",
        "llms-full.txt",
    ):
        if required not in llms:
            errors.append(f"llms.txt is missing {required}")

    search_entries = json.loads((ROOT / "search-index.json").read_text(encoding="utf-8"))
    search_urls = {entry.get("url") for entry in search_entries}
    missing_search = {relative(path) for path in canonical_pages} - search_urls
    if missing_search:
        errors.append(f"Search index is missing {len(missing_search)} public pages")

    if errors:
        print("AI compatibility validation failed:")
        for error in errors[:100]:
            print(f"- {error}")
        if len(errors) > 100:
            print(f"- ... and {len(errors) - 100} more")
        return 1

    print(
        f"AI compatibility validation passed: {len(canonical_pages)} canonical pages and "
        f"{len(pages) - len(canonical_pages)} preserved aliases, unique titles/descriptions, valid JSON-LD, "
        "complete sitemap, typed knowledge graph, stable section IDs, breadcrumbs, LLM indexes, search coverage, "
        "and unchanged visible page text."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
