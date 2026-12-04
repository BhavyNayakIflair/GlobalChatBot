"""Same-domain website crawler with sitemap & robots.txt support routed strictly through safe_http."""

import logging
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.safe_http import UnsafeURLError, safe_request

logger = logging.getLogger(__name__)

CRAWLER_USER_AGENT = "GlobalChatbotBot/1.0"


@dataclass
class CrawledPage:
    url: str
    title: str
    text: str


class _LinkExtractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.links.append(urljoin(self.base_url, value.strip()))


def _normalize_url(url: str) -> str:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if (scheme == "http" and netloc.endswith(":80")) or (scheme == "https" and netloc.endswith(":443")):
        netloc = netloc.rsplit(":", 1)[0]
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def _same_domain(url_a: str, url_b: str) -> bool:
    a = urlsplit(_normalize_url(url_a))
    b = urlsplit(_normalize_url(url_b))
    return a.scheme in ("http", "https") and a.netloc == b.netloc


def _load_robots(origin_url: str) -> tuple[RobotFileParser, list[str]]:
    parts = urlsplit(origin_url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    rp = RobotFileParser()
    sitemaps: list[str] = []
    try:
        res = safe_request(
            "GET",
            robots_url,
            timeout=8,
            headers={"User-Agent": CRAWLER_USER_AGENT},
            follow_get_redirects=True,
        )
        lines = res.text.splitlines()
        rp.parse(lines)
        for line in lines:
            if line.lower().startswith("sitemap:"):
                sm_url = line.split(":", 1)[1].strip()
                if sm_url:
                    sitemaps.append(sm_url)
    except (httpx.HTTPError, UnsafeURLError):
        # No robots.txt or unreadable -> allow crawl within same-domain/depth caps
        rp.parse([])
    return rp, sitemaps


def _extract_sitemap_urls(sitemap_url: str, root_url: str, max_urls: int, *, depth: int = 0) -> list[str]:
    if not _same_domain(sitemap_url, root_url):
        return []
    try:
        res = safe_request(
            "GET",
            sitemap_url,
            timeout=10,
            headers={"User-Agent": CRAWLER_USER_AGENT},
            follow_get_redirects=True,
        )
        root = ET.fromstring(res.text)
    except (httpx.HTTPError, UnsafeURLError, ET.ParseError):
        return []

    urls: list[str] = []
    # Strip XML namespace if present
    tag_name = root.tag.rsplit("}", 1)[-1].lower()
    if tag_name == "sitemapindex" and depth == 0:
        for loc in root.findall(".//{*}loc"):
            if loc.text and len(urls) < max_urls:
                urls.extend(_extract_sitemap_urls(loc.text.strip(), root_url, max_urls - len(urls), depth=1))
    else:
        for loc in root.findall(".//{*}loc"):
            if loc.text:
                candidate = _normalize_url(loc.text.strip())
                if _same_domain(candidate, root_url) and candidate not in urls:
                    urls.append(candidate)
                    if len(urls) >= max_urls:
                        break
    return urls


def crawl_website(
    start_url: str,
    *,
    max_pages: int = 10,
    max_depth: int = 2,
    use_sitemap: bool = True,
) -> list[CrawledPage]:
    """Crawl a website starting at `start_url` with same-domain, robots.txt, sitemap, depth, and page limits."""
    from app.ai.knowledge import html_to_text

    normalized_start = _normalize_url(start_url)
    rp, robot_sitemaps = _load_robots(normalized_start)

    queue: deque[tuple[str, int]] = deque([(normalized_start, 0)])
    seen: set[str] = set()

    if use_sitemap:
        parts = urlsplit(normalized_start)
        default_sitemap = f"{parts.scheme}://{parts.netloc}/sitemap.xml"
        sitemap_candidates = robot_sitemaps or [default_sitemap]
        for sm in sitemap_candidates[:2]:
            for sm_url in _extract_sitemap_urls(sm, normalized_start, max_pages):
                if sm_url != normalized_start:
                    queue.append((sm_url, 1))

    pages: list[CrawledPage] = []
    while queue and len(pages) < max_pages:
        current_url, depth = queue.popleft()
        if current_url in seen:
            continue
        seen.add(current_url)

        if not _same_domain(current_url, normalized_start):
            continue
        if not rp.can_fetch(CRAWLER_USER_AGENT, current_url):
            logger.info("Skipping URL disallowed by robots.txt: %s", current_url)
            continue

        try:
            res = safe_request(
                "GET",
                current_url,
                timeout=15,
                headers={"User-Agent": CRAWLER_USER_AGENT},
                follow_get_redirects=True,
            )
        except (httpx.HTTPError, UnsafeURLError) as exc:
            logger.debug("Crawl skipped %s: %s", current_url, exc)
            continue

        content_type = res.headers.get("content-type", "").lower()
        if "html" in content_type or not content_type:
            title, text = html_to_text(res.text)
            if depth < max_depth:
                extractor = _LinkExtractor(current_url)
                try:
                    extractor.feed(res.text)
                except Exception:
                    pass
                for link in extractor.links:
                    norm_link = _normalize_url(link)
                    if norm_link not in seen and _same_domain(norm_link, normalized_start):
                        queue.append((norm_link, depth + 1))
        elif content_type.startswith("text/"):
            title, text = "", res.text
        else:
            continue

        if text.strip():
            pages.append(CrawledPage(url=current_url, title=title or current_url, text=text))

    return pages
