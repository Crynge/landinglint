"""The checks, and the scoring they feed.

Scoring is intentionally boring and auditable: every category starts at 100,
each finding deducts a fixed amount by severity (high 18, medium 9, low 4),
floored at 0, and the overall score is the weighted mean of the categories.
There is no hidden model and no benchmark claim — a score is only a way to
watch the same page improve, or to gate a deploy in CI.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

from .page import Page

CATEGORY_WEIGHTS = {
    "conversion": 30,
    "performance": 25,
    "metadata": 20,
    "trust_and_tracking": 15,
    "accessibility": 10,
}
DEDUCTIONS = {"high": 18, "medium": 9, "low": 4}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}

# rule id -> (category, what it looks for)
RULES: dict[str, tuple[str, str]] = {
    "missing_h1": ("conversion", "No <h1> headline"),
    "multiple_h1": ("conversion", "More than one <h1>"),
    "headline_length": ("conversion", "Headline very short or very long"),
    "vague_headline": ("conversion", "Headline like 'Welcome' that states no offer"),
    "missing_cta": ("conversion", "No detectable call to action"),
    "vague_cta": ("conversion", "CTA copy like 'Submit' or 'Click here'"),
    "competing_ctas": ("conversion", "Many different primary CTAs on one page"),
    "cta_too_long": ("conversion", "CTA label too long to scan"),
    "leaky_navigation": ("conversion", "Large nav / link count pulling paid clicks away"),
    "thin_content": ("conversion", "Very little visible copy"),
    "form_friction": ("conversion", "Form asks for many fields up front"),
    "form_no_submit": ("conversion", "Form with no submit control"),
    "required_phone": ("conversion", "Phone number required before any value is given"),
    "missing_title": ("metadata", "No <title>"),
    "title_length": ("metadata", "Title likely truncated or too thin"),
    "missing_meta_description": ("metadata", "No meta description"),
    "meta_description_length": ("metadata", "Meta description outside a useful length"),
    "missing_open_graph": ("metadata", "Missing og:title / og:description / og:image"),
    "missing_canonical": ("metadata", "No canonical URL"),
    "missing_viewport": ("metadata", "No viewport meta (mobile rendering)"),
    "missing_charset": ("metadata", "No charset declaration"),
    "noindex": ("metadata", "Page is noindex (sometimes deliberate for paid)"),
    "render_blocking_scripts": ("performance", "Head scripts without defer/async/module"),
    "too_many_stylesheets": ("performance", "Many separate stylesheets"),
    "too_many_scripts": ("performance", "Many external scripts"),
    "third_party_domains": ("performance", "Assets spread over many third-party domains"),
    "inline_css_weight": ("performance", "Heavy inline CSS"),
    "inline_js_weight": ("performance", "Heavy inline JavaScript"),
    "html_weight": ("performance", "Heavy HTML document"),
    "page_weight": ("performance", "Heavy known local page weight (lower bound)"),
    "image_dimensions": ("performance", "Images without width/height (layout shift)"),
    "image_lazy_loading": ("performance", "Many images, none lazy-loaded"),
    "missing_analytics": ("trust_and_tracking", "No GA4/GTM/Meta/LinkedIn/TikTok tag found"),
    "multiple_analytics_ids": ("trust_and_tracking", "More than one GA4 measurement ID"),
    "missing_social_proof": ("trust_and_tracking", "No reviews, ratings, testimonials or customer proof"),
    "missing_privacy_link": ("trust_and_tracking", "No privacy link, especially with a form"),
    "missing_contact": ("trust_and_tracking", "No email, phone or contact route"),
    "missing_risk_reversal": ("trust_and_tracking", "No guarantee, refund, trial or cancel-anytime cue"),
    "missing_lang": ("accessibility", "No lang attribute on <html>"),
    "image_alt": ("accessibility", "Images with no alt attribute"),
    "form_labels": ("accessibility", "Form fields with no label or aria-label"),
    "generic_link_text": ("accessibility", "Links reading 'click here' / 'here' / 'more'"),
    "empty_controls": ("accessibility", "Buttons or links with no accessible text"),
    "heading_order": ("accessibility", "Heading levels skip (e.g. h1 straight to h4)"),
}

VAGUE_CTAS = {"submit", "click here", "learn more", "read more", "more",
              "go", "ok", "here", "continue", "next", "send"}
ACTION_RE = re.compile(
    r"^(get|start|buy|book|try|download|claim|join|sign\s*up|subscribe|"
    r"request|schedule|shop|order|apply|contact|see|check|calculate|"
    r"create|register|reserve|talk|speak|watch|grab|unlock|activate|"
    r"add to (cart|basket)|checkout|donate|enrol|enroll)\b", re.I)
TRACKING_PATTERNS = {
    "Google Tag Manager": re.compile(r"\bGTM-[A-Z0-9]{4,}\b"),
    "GA4": re.compile(r"\bG-[A-Z0-9]{6,}\b|gtag\s*\("),
    "Meta Pixel": re.compile(r"connect\.facebook\.net|fbq\s*\("),
    "LinkedIn Insight": re.compile(r"snap\.licdn\.com|_linkedin_partner_id"),
    "TikTok Pixel": re.compile(r"analytics\.tiktok\.com|ttq\.load"),
    "Microsoft UET": re.compile(r"bat\.bing\.com|uetq"),
}
SOCIAL_PROOF_RE = re.compile(
    r"testimonial|review|rating|rated|\bstars?\b|trusted by|customers|"
    r"clients|companies (use|trust)|case stud|★|\b\d[\d,]*\+?\s+"
    r"(users|customers|businesses|teams|students)", re.I)
RISK_REVERSAL_RE = re.compile(
    r"money[- ]back|guarantee|refund|free trial|no credit card|"
    r"cancel any ?time|no commitment|risk[- ]free|no obligation", re.I)


@dataclass
class Finding:
    rule: str
    category: str
    severity: str
    message: str
    fix: str
    evidence: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _f(rule: str, severity: str, message: str, fix: str,
       evidence: str = "") -> Finding:
    return Finding(rule, RULES[rule][0], severity, message, fix, evidence)


def detected_tracking(page: Page) -> list[str]:
    return [name for name, pattern in TRACKING_PATTERNS.items()
            if pattern.search(page.html)]


def ctas(page: Page) -> list[str]:
    """CTA labels: buttons, submit inputs, and button-styled / action links.

    Static detection has false negatives (a JS-rendered button is invisible),
    which the README states plainly rather than papering over.
    """
    found: list[str] = []
    for button in page.buttons:
        if button["text"]:
            found.append(button["text"])
    all_fields = [f for form in page.forms for f in form["fields"]]
    for field in all_fields + page.orphan_inputs:
        if (field.get("type") or "").lower() in {"submit", "button", "image"}:
            found.append(field.get("value") or field.get("alt") or "Submit")
    for anchor in page.anchors:
        text = anchor["text"]
        if not text:
            continue
        marker = f"{anchor['attrs'].get('class','')} {anchor['attrs'].get('id','')}".lower()
        styled = bool(re.search(r"\b(btn|button|cta)\b|btn[-_]|[-_]btn|cta[-_]", marker))
        if styled or ACTION_RE.match(text) or text.lower() in VAGUE_CTAS:
            found.append(text)
    return found


def _visible_fields(form: dict) -> list[dict]:
    return [f for f in form["fields"]
            if (f.get("type") or "text").lower()
            not in {"hidden", "submit", "button", "image", "reset"}]


def _kb(n: int) -> str:
    return f"{n / 1024:.1f} KB"


def check_conversion(page: Page) -> list[Finding]:
    out: list[Finding] = []
    h1s = page.h1s
    if not h1s:
        out.append(_f("missing_h1", "high",
                      "No <h1> headline in the HTML.",
                      "Add one H1 that repeats the promise in the ad or link "
                      "that sent the click — message match is the cheapest "
                      "conversion fix there is."))
    else:
        if len(h1s) > 1:
            out.append(_f("multiple_h1", "medium",
                          f"{len(h1s)} <h1> headlines compete for the same job.",
                          "Keep the offer as the single H1; demote the rest "
                          "to H2 so visitors (and crawlers) get one promise.",
                          " | ".join(h1s[:4])))
        headline = h1s[0]
        words = len(headline.split())
        if words < 3 or words > 20 or len(headline) > 120:
            out.append(_f("headline_length", "medium",
                          f"Headline is {words} words / {len(headline)} characters.",
                          "Aim for a scannable promise (roughly 4-14 words); "
                          "move qualifiers into a subheadline.", headline))
        if re.match(r"^(welcome|hello|hi\b|home|homepage|untitled)", headline, re.I):
            out.append(_f("vague_headline", "high",
                          "Headline greets the visitor instead of stating the offer.",
                          "Replace it with the outcome plus who it is for, in "
                          "the words the ad used.", headline))

    labels = ctas(page)
    distinct = sorted({re.sub(r"\s+", " ", c).strip().lower() for c in labels if c})
    if not labels:
        out.append(_f("missing_cta", "high",
                      "No button, submit control or action link found in the HTML.",
                      "Add one obvious primary CTA near the headline. If it "
                      "is rendered by JavaScript, consider shipping it in the "
                      "HTML — crawlers, slow phones and this linter all miss it."))
    else:
        vague = sorted({c for c in distinct if c in VAGUE_CTAS})
        if vague:
            out.append(_f("vague_cta", "medium",
                          f"Vague CTA copy: {', '.join(repr(v) for v in vague)}.",
                          "Say what happens next and what they get — 'Get my "
                          "free audit' beats 'Submit' because it prices the click."))
        if len(distinct) > 4:
            out.append(_f("competing_ctas",
                          "high" if len(distinct) > 6 else "medium",
                          f"{len(distinct)} different CTA labels on one page.",
                          "Pick one primary conversion for this page and repeat "
                          "that same label; demote the rest to plain text links "
                          "or cut them. Repeating one CTA is good — inventing "
                          "seven is a menu, not a funnel.",
                          "; ".join(distinct[:8])))
        long_labels = [c for c in distinct if len(c.split()) > 8]
        if long_labels:
            out.append(_f("cta_too_long", "low",
                          "A CTA label runs past eight words.",
                          "Shorten the button; put reassurance ('no card "
                          "required') in small print under it.", long_labels[0]))

    nav_links = [a for a in page.anchors if a["in_nav"]]
    if len(nav_links) > 7 or len(page.anchors) > 35:
        out.append(_f("leaky_navigation", "medium",
                      f"{len(page.anchors)} links on the page"
                      + (f", {len(nav_links)} in the nav" if nav_links else "") + ".",
                      "Paid landing pages usually earn more with the site nav "
                      "stripped: every link is an exit you already paid for. "
                      "Keep legal/contact links in the footer."))
    if page.word_count < 60:
        out.append(_f("thin_content", "medium",
                      f"Only about {page.word_count} visible words in the HTML.",
                      "Either the copy is too thin to answer 'why you, why "
                      "now, what happens next', or it is JS-rendered and "
                      "invisible to crawlers and slow connections."))

    for i, form in enumerate(page.forms, 1):
        fields = _visible_fields(form)
        if len(fields) > 5:
            out.append(_f("form_friction",
                          "high" if len(fields) > 8 else "medium",
                          f"Form {i} asks for {len(fields)} visible fields up front.",
                          "Ask only what you need to start the conversation "
                          "(often name + email); collect the rest after the "
                          "first yes, or split it into steps.",
                          ", ".join(f.get("name") or f.get("type") or f["_tag"]
                                    for f in fields[:10])))
        has_submit = any((f.get("type") or "").lower() in {"submit", "image"}
                         for f in form["fields"]) or any(
            (b["attrs"].get("type") or "submit").lower() == "submit"
            for b in form["buttons"])
        if fields and not has_submit:
            out.append(_f("form_no_submit", "medium",
                          f"Form {i} has fields but no submit control in the HTML.",
                          "Ship a real <button type=\"submit\"> so the form "
                          "works without JavaScript and announces itself properly."))
        if any((f.get("type") or "").lower() == "tel" and "required" in f
               for f in fields):
            out.append(_f("required_phone", "low",
                          f"Form {i} requires a phone number.",
                          "Make phone optional unless sales genuinely cannot "
                          "work the lead without it — it is the field people "
                          "most often abandon or fake."))
    return out


def check_metadata(page: Page) -> list[Finding]:
    out: list[Finding] = []
    if not page.title:
        out.append(_f("missing_title", "high", "No <title>.",
                      "Add a title with the offer and brand; it is the "
                      "headline in search results, tabs and shares."))
    elif len(page.title) < 15 or len(page.title) > 60:
        out.append(_f("title_length", "low",
                      f"Title is {len(page.title)} characters.",
                      "Roughly 30-60 characters survives most search "
                      "results without truncation or looking empty.", page.title))
    description = page.metas.get("description", "")
    if not description:
        out.append(_f("missing_meta_description", "medium",
                      "No meta description.",
                      "Write the search-result pitch yourself instead of "
                      "letting the engine stitch one from the nav."))
    elif len(description) < 70 or len(description) > 160:
        out.append(_f("meta_description_length", "low",
                      f"Meta description is {len(description)} characters.",
                      "Around 70-160 characters usually displays in full.",
                      description[:120]))
    missing_og = [k for k in ("og:title", "og:description", "og:image")
                  if not page.metas.get(k)]
    if missing_og:
        out.append(_f("missing_open_graph", "medium" if len(missing_og) == 3 else "low",
                      f"Missing {', '.join(missing_og)}.",
                      "Open Graph tags decide how the page looks when it is "
                      "shared in LinkedIn, WhatsApp, Slack and ads previews."))
    if not page.canonical:
        out.append(_f("missing_canonical", "low", "No canonical URL.",
                      "Add rel=\"canonical\" so tracking-parameter variants "
                      "(?utm_source=...) consolidate to one URL."))
    if not page.metas.get("viewport"):
        out.append(_f("missing_viewport", "high", "No viewport meta tag.",
                      "Add <meta name=\"viewport\" content=\"width=device-width, "
                      "initial-scale=1\"> — without it phones render a "
                      "shrunken desktop page, and most paid clicks are phones."))
    if not page.metas.get("charset"):
        out.append(_f("missing_charset", "low", "No charset declaration.",
                      "Declare <meta charset=\"utf-8\"> early in <head>."))
    if "noindex" in page.metas.get("robots", "").lower():
        out.append(_f("noindex", "low", "Page carries robots noindex.",
                      "Fine — often correct — for a paid-only page. Flagged "
                      "so it is a decision, not an accident inherited from staging."))
    return out


def check_performance(page: Page) -> list[Finding]:
    out: list[Finding] = []
    blocking = []
    for script in page.scripts:
        a = script["attrs"]
        if not (script["in_head"] and a.get("src")):
            continue
        if "defer" in a or "async" in a:
            continue
        if (a.get("type") or "").lower() in {"module", "application/ld+json",
                                             "application/json"}:
            continue
        blocking.append(a["src"])
    if blocking:
        out.append(_f("render_blocking_scripts",
                      "high" if len(blocking) > 2 else "medium",
                      f"{len(blocking)} script(s) in <head> without defer/async.",
                      "Add defer (or async for independent tags), or move "
                      "them to the end of <body>. Each one pauses first paint "
                      "while it downloads and runs.", "; ".join(blocking[:5])))
    if len(page.stylesheets) > 3:
        out.append(_f("too_many_stylesheets", "low",
                      f"{len(page.stylesheets)} separate stylesheets.",
                      "Bundle or inline the critical CSS; stylesheets block rendering."))
    external = [s for s in page.scripts if s["attrs"].get("src")]
    if len(external) > 10:
        out.append(_f("too_many_scripts", "high" if len(external) > 20 else "medium",
                      f"{len(external)} external scripts.",
                      "Audit the tag manager: every script is download, parse "
                      "and a third party that can slow you down. Remove what "
                      "nobody reads reports from."))
    domains = sorted({urlparse(u).netloc for u in page.resource_urls()
                      if urlparse(u).netloc})
    if len(domains) > 5:
        out.append(_f("third_party_domains", "medium",
                      f"Assets load from {len(domains)} different domains.",
                      "Each domain costs DNS + TLS before the first byte. "
                      "Self-host fonts, drop unused tags, preconnect to what stays.",
                      ", ".join(domains[:8])))
    inline_css = sum(len(s.encode()) for s in page.styles)
    if inline_css > 20_000:
        out.append(_f("inline_css_weight", "high" if inline_css > 100_000 else "medium",
                      f"{_kb(inline_css)} of inline CSS.",
                      "Inline only critical above-the-fold CSS; cache the rest "
                      "as a file instead of re-sending it with every page."))
    inline_js = sum(len(s["inline"].encode()) for s in page.scripts)
    if inline_js > 20_000:
        out.append(_f("inline_js_weight", "high" if inline_js > 100_000 else "medium",
                      f"{_kb(inline_js)} of inline JavaScript.",
                      "Move it to a cached, deferred file unless it must run "
                      "before first paint."))
    if page.html_bytes > 200_000:
        out.append(_f("html_weight", "high" if page.html_bytes > 500_000 else "medium",
                      f"HTML document is {_kb(page.html_bytes)}.",
                      "Usually inlined data, base64 images or a page builder's "
                      "markup. The browser can paint nothing until this arrives."))
    asset_bytes, asset_files = page.known_asset_bytes()
    known = page.html_bytes + asset_bytes
    if asset_files and known > 1_500_000:
        out.append(_f("page_weight", "high" if known > 3_000_000 else "medium",
                      f"Known local weight is {_kb(known)} "
                      f"(HTML + {asset_files} local asset(s); remote assets not counted).",
                      "Compress/resize images first — they are almost always "
                      "the weight — then fonts, then scripts."))
    undimensioned = [i for i in page.images
                     if not (i.get("width") and i.get("height"))]
    if undimensioned:
        out.append(_f("image_dimensions", "medium",
                      f"{len(undimensioned)} of {len(page.images)} image(s) "
                      "have no width/height.",
                      "Set width and height (or aspect-ratio) so the layout "
                      "does not jump as images load — that jump is CLS, and "
                      "it moves the CTA out from under thumbs.",
                      "; ".join(i.get("src", "?") for i in undimensioned[:5])))
    if len(page.images) > 3 and not any(
            (i.get("loading") or "").lower() == "lazy" for i in page.images):
        out.append(_f("image_lazy_loading", "low",
                      f"{len(page.images)} images, none loading=\"lazy\".",
                      "Lazy-load below-the-fold images; keep the hero eager."))
    return out


def check_trust_and_tracking(page: Page) -> list[Finding]:
    out: list[Finding] = []
    tracking = detected_tracking(page)
    if not tracking:
        out.append(_f("missing_analytics", "high",
                      "No GA4, GTM, Meta, LinkedIn, TikTok or Microsoft tag found in the HTML.",
                      "If this page takes paid traffic, you are buying clicks "
                      "you cannot measure. Install the tag (or confirm it is "
                      "injected server-side / by a consent tool this static "
                      "check cannot see) and test a conversion end to end."))
    ga4_ids = sorted(set(re.findall(r"\bG-[A-Z0-9]{6,}\b", page.html)))
    if len(ga4_ids) > 1:
        out.append(_f("multiple_analytics_ids", "medium",
                      f"{len(ga4_ids)} different GA4 measurement IDs on one page.",
                      "Usually an old property nobody removed, double-counting "
                      "or splitting data. Keep the one reporting uses.",
                      ", ".join(ga4_ids)))
    if not SOCIAL_PROOF_RE.search(page.text):
        out.append(_f("missing_social_proof", "medium",
                      "No reviews, ratings, testimonials or customer numbers in the copy.",
                      "Add proof near the CTA: a named testimonial, a rating "
                      "with its source, or a real customer count. Only real "
                      "ones — invented proof is a legal problem, not a tactic."))
    hrefs = " ".join(a["attrs"].get("href", "") + " " + a["text"]
                     for a in page.anchors).lower()
    if "privacy" not in hrefs:
        out.append(_f("missing_privacy_link", "medium" if page.forms else "low",
                      "No privacy link" + (" on a page that collects form data." if page.forms else "."),
                      "Link the privacy policy in the footer, and say in one "
                      "line under the form what the data is used for."))
    if not (re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", page.html)
            or "mailto:" in page.html.lower() or "tel:" in page.html.lower()
            or "contact" in hrefs):
        out.append(_f("missing_contact", "low",
                      "No email, phone or contact route found.",
                      "A reachable human is a trust signal, especially for "
                      "high-ticket or first-time brands."))
    if not RISK_REVERSAL_RE.search(page.text):
        out.append(_f("missing_risk_reversal", "low",
                      "No guarantee, refund, free-trial or cancel-anytime cue.",
                      "If you genuinely offer one, say so beside the CTA — it "
                      "answers the objection at the moment of the click."))
    return out


def check_accessibility(page: Page) -> list[Finding]:
    out: list[Finding] = []
    if not page.lang:
        out.append(_f("missing_lang", "low", "No lang attribute on <html>.",
                      "Add lang=\"en\" (or the real language) so screen "
                      "readers pronounce the page correctly."))
    no_alt = [i for i in page.images if "alt" not in i]
    if no_alt:
        out.append(_f("image_alt", "medium",
                      f"{len(no_alt)} of {len(page.images)} image(s) have no alt attribute.",
                      "Describe informative images; give decorative ones "
                      "alt=\"\" so they are skipped on purpose, not by omission.",
                      "; ".join(i.get("src", "?") for i in no_alt[:5])))
    unlabelled = []
    fields = [f for form in page.forms for f in _visible_fields(form)]
    for f in fields:
        if (f.get("type") or "").lower() in {"checkbox", "radio"} and f.get("id") in page.labels_for:
            continue
        if f.get("id") and f["id"] in page.labels_for:
            continue
        if f.get("aria-label") or f.get("aria-labelledby") or f.get("title"):
            continue
        unlabelled.append(f)
    if unlabelled:
        out.append(_f("form_labels", "medium",
                      f"{len(unlabelled)} form field(s) have no <label> or aria-label.",
                      "A placeholder is not a label — it vanishes as soon as "
                      "someone types, and screen readers may never announce it.",
                      ", ".join(f.get("name") or f.get("placeholder") or f["_tag"]
                                for f in unlabelled[:8])))
    generic = [a["text"] for a in page.anchors
               if a["text"].lower() in {"click here", "here", "more", "link", "this"}]
    if generic:
        out.append(_f("generic_link_text", "low",
                      f"{len(generic)} link(s) read like 'click here'.",
                      "Name the destination; link text is read out of context "
                      "by screen readers and skimmed by everyone else."))
    empty = ([b for b in page.buttons
              if not b["text"] and not b["attrs"].get("aria-label")]
             + [a for a in page.anchors
                if not a["text"] and not a["attrs"].get("aria-label")
                and a["attrs"].get("href")])
    if empty:
        out.append(_f("empty_controls", "medium",
                      f"{len(empty)} button(s)/link(s) have no accessible text.",
                      "Give icon-only controls an aria-label."))
    levels = [level for level, _ in page.headings]
    skips = [f"h{a}->h{b}" for a, b in zip(levels, levels[1:]) if b > a + 1]
    if skips:
        out.append(_f("heading_order", "low",
                      f"Heading levels skip: {', '.join(sorted(set(skips)))}.",
                      "Keep headings nested (h1, h2, h3); style with CSS, "
                      "not by picking a level for its font size."))
    return out


CHECKS = (check_conversion, check_metadata, check_performance,
          check_trust_and_tracking, check_accessibility)


def audit(page: Page, disabled: set[str] | None = None) -> dict:
    disabled = disabled or set()
    findings = [f for check in CHECKS for f in check(page)
                if f.rule not in disabled]
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity],
                                 list(CATEGORY_WEIGHTS).index(f.category), f.rule))
    scores = {}
    for category in CATEGORY_WEIGHTS:
        deduction = sum(DEDUCTIONS[f.severity] for f in findings
                        if f.category == category)
        scores[category] = max(0, 100 - deduction)
    overall = round(sum(scores[c] * w for c, w in CATEGORY_WEIGHTS.items())
                    / sum(CATEGORY_WEIGHTS.values()))
    asset_bytes, asset_files = page.known_asset_bytes()
    labels = ctas(page)
    return {
        "source": page.source,
        "score": overall,
        "category_scores": scores,
        "category_weights": CATEGORY_WEIGHTS,
        "findings": [f.to_dict() for f in findings],
        "stats": {
            "title": page.title,
            "h1": page.h1s,
            "visible_words": page.word_count,
            "ctas_found": len(labels),
            "distinct_cta_labels": sorted({c.lower() for c in labels}),
            "forms": len(page.forms),
            "form_fields": sum(len(_visible_fields(f)) for f in page.forms),
            "images": len(page.images),
            "external_scripts": sum(1 for s in page.scripts if s["attrs"].get("src")),
            "stylesheets": len(page.stylesheets),
            "links": len(page.anchors),
            "tracking_detected": detected_tracking(page),
            "html_bytes": page.html_bytes,
            "known_local_asset_bytes": asset_bytes,
            "known_local_assets": asset_files,
            "known_weight_bytes_lower_bound": page.html_bytes + asset_bytes,
        },
        "notes": [
            "Static HTML analysis: no JavaScript was executed and no browser "
            "rendered the page, so JS-injected content, real load times and "
            "above-the-fold layout are out of scope.",
            "Known weight counts the HTML plus referenced local files only; "
            "remote assets are not downloaded.",
        ],
    }
