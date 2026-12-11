"""Static HTML parsing with the standard library only.

This deliberately does not execute JavaScript or lay the page out.  It records
what is present in the HTML that a server (or a build step) actually ships,
which is exactly the surface a pre-deploy lint can reason about honestly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
CAPTURE_TAGS = {"title", "h1", "h2", "h3", "h4", "h5", "h6", "a", "button",
                "label", "script", "style", "textarea"}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Page:
    source: str
    html: str
    base_path: Path | None = None
    lang: str = ""
    title: str = ""
    headings: list[tuple[int, str]] = field(default_factory=list)
    metas: dict[str, str] = field(default_factory=dict)
    meta_tags: list[dict[str, str]] = field(default_factory=list)
    links: list[dict[str, str]] = field(default_factory=list)       # <link>
    anchors: list[dict] = field(default_factory=list)               # <a>
    buttons: list[dict] = field(default_factory=list)
    scripts: list[dict] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)                 # inline CSS
    images: list[dict[str, str]] = field(default_factory=list)
    forms: list[dict] = field(default_factory=list)
    orphan_inputs: list[dict[str, str]] = field(default_factory=list)
    labels_for: set[str] = field(default_factory=set)
    text_parts: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return _clean(" ".join(self.text_parts))

    @property
    def word_count(self) -> int:
        return len(self.text.split()) if self.text else 0

    @property
    def h1s(self) -> list[str]:
        return [t for level, t in self.headings if level == 1 and t]

    @property
    def html_bytes(self) -> int:
        return len(self.html.encode("utf-8", errors="ignore"))

    @property
    def stylesheets(self) -> list[dict[str, str]]:
        return [l for l in self.links
                if "stylesheet" in (l.get("rel") or "").lower()]

    @property
    def canonical(self) -> str:
        for link in self.links:
            if (link.get("rel") or "").lower() == "canonical":
                return link.get("href") or ""
        return ""

    def resource_urls(self) -> list[str]:
        urls = [s["attrs"].get("src", "") for s in self.scripts]
        urls += [l.get("href", "") for l in self.stylesheets]
        urls += [i.get("src", "") for i in self.images]
        return [u for u in urls if u and not u.startswith("data:")]

    def known_asset_bytes(self) -> tuple[int, int]:
        """(bytes, files) for referenced assets that exist on local disk.

        Remote assets are never downloaded just to weigh them, so this is a
        lower bound, and the report says so.
        """
        if self.base_path is None:
            return 0, 0
        total = files = 0
        seen: set[Path] = set()
        for url in self.resource_urls():
            parsed = urlparse(url)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            candidate = (self.base_path.parent / unquote(parsed.path)).resolve()
            if candidate in seen or not candidate.is_file():
                continue
            seen.add(candidate)
            total += candidate.stat().st_size
            files += 1
        return total, files


class _Parser(HTMLParser):
    def __init__(self, page: Page) -> None:
        super().__init__(convert_charrefs=True)
        self.page = page
        self.stack: list[str] = []
        self.captures: list[dict] = []
        self.form_stack: list[dict] = []

    # -- helpers ---------------------------------------------------------
    def _attrs(self, attrs) -> dict[str, str]:
        return {(k or "").lower(): (v if v is not None else "")
                for k, v in attrs}

    def _add_input(self, attrs: dict[str, str], tag: str) -> None:
        field_attrs = dict(attrs)
        field_attrs["_tag"] = tag
        if self.form_stack:
            self.form_stack[-1]["fields"].append(field_attrs)
        else:
            self.page.orphan_inputs.append(field_attrs)

    # -- HTMLParser hooks ------------------------------------------------
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = self._attrs(attrs)
        page = self.page
        if tag == "html":
            page.lang = a.get("lang", "")
        elif tag == "meta":
            page.meta_tags.append(a)
            key = (a.get("name") or a.get("property") or "").lower()
            if key:
                page.metas.setdefault(key, a.get("content", ""))
            if a.get("charset"):
                page.metas.setdefault("charset", a["charset"])
        elif tag == "link":
            page.links.append(a)
        elif tag == "img":
            page.images.append(a)
        elif tag == "input":
            self._add_input(a, tag)
        elif tag in {"select", "textarea"}:
            self._add_input(a, tag)
        elif tag == "form":
            form = {"attrs": a, "fields": [], "buttons": []}
            page.forms.append(form)
            self.form_stack.append(form)
        elif tag == "label" and a.get("for"):
            page.labels_for.add(a["for"])

        if tag in CAPTURE_TAGS:
            self.captures.append({
                "tag": tag, "attrs": a, "parts": [],
                "in_head": "head" in self.stack,
                "in_nav": "nav" in self.stack,
                "form": self.form_stack[-1] if self.form_stack else None,
            })
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_data(self, data):
        for capture in self.captures:
            capture["parts"].append(data)
        if not {"script", "style", "title"} & set(self.stack) and data.strip():
            self.page.text_parts.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        # Pop through the matching open tag; real-world HTML is rarely tidy.
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass
        if tag == "form" and self.form_stack:
            self.form_stack.pop()
        for i in range(len(self.captures) - 1, -1, -1):
            if self.captures[i]["tag"] == tag:
                self._finish(self.captures.pop(i))
                break

    def _finish(self, c: dict) -> None:
        page, tag = self.page, c["tag"]
        raw = "".join(c["parts"])
        text = _clean(raw)
        if tag == "title":
            page.title = page.title or text
        elif len(tag) == 2 and tag[0] == "h" and tag[1].isdigit():
            page.headings.append((int(tag[1]), text))
        elif tag == "a":
            page.anchors.append({"attrs": c["attrs"], "text": text,
                                 "in_nav": c["in_nav"]})
        elif tag == "button":
            button = {"attrs": c["attrs"], "text": text}
            page.buttons.append(button)
            if c["form"] is not None:
                c["form"]["buttons"].append(button)
        elif tag == "script":
            page.scripts.append({"attrs": c["attrs"], "inline": raw,
                                 "in_head": c["in_head"]})
        elif tag == "style":
            page.styles.append(raw)

    def close(self):
        super().close()
        while self.captures:          # unclosed tags still carry information
            self._finish(self.captures.pop(0))


def parse_html(html: str, source: str = "<string>",
               base_path: Path | None = None) -> Page:
    page = Page(source=source, html=html, base_path=base_path)
    parser = _Parser(page)
    parser.feed(html)
    parser.close()
    return page
