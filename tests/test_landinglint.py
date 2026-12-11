import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from landinglint.cli import main
from landinglint.page import parse_html
from landinglint.rules import RULES, audit, ctas, detected_tracking

ROOT = Path(__file__).resolve().parents[1]
GOOD = ROOT / "examples" / "good-landing-page.html"
FLAWED = ROOT / "examples" / "flawed-landing-page.html"

BASE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>A Reasonable Landing Page Title Here</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="https://example.com/x">
<meta property="og:title" content="t"><meta property="og:description" content="d">
<meta property="og:image" content="https://example.com/i.png">
<script defer src="https://www.googletagmanager.com/gtm.js?id=GTM-EXAMPLE"></script>
</head><body>{body}
<footer><a href="/privacy">Privacy</a> <a href="mailto:a@example.com">a@example.com</a></footer>
</body></html>"""
DESC = ("A description long enough to be useful in a search result and short "
        "enough not to be truncated by the engine.")
COPY = ("<p>" + " ".join(["clear"] * 80) +
        " Trusted by 500 customers, 4.8 star reviews, free trial, "
        "no credit card required.</p>")


def page(body, desc=DESC):
    return parse_html(BASE.format(body=body, desc=desc), source="test.html")


def rules_of(result):
    return {f["rule"] for f in result["findings"]}


def clean_body(extra=""):
    return (f"<h1>Cut your reporting time in half</h1>{COPY}"
            f'<a class="btn" href="#f">Start my free trial</a>{extra}')


class ConversionTests(unittest.TestCase):
    def test_missing_h1_and_cta(self):
        r = audit(page(COPY))
        self.assertIn("missing_h1", rules_of(r))
        self.assertIn("missing_cta", rules_of(r))

    def test_multiple_h1_and_vague_headline(self):
        r = audit(page(clean_body().replace(
            "Cut your reporting time in half",
            "Welcome to our site") + "<h1>Another promise entirely here</h1>"))
        self.assertTrue({"multiple_h1", "vague_headline"} <= rules_of(r))

    def test_long_headline(self):
        headline = " ".join(["word"] * 25)
        r = audit(page(f"<h1>{headline}</h1>{COPY}<button>Get started now</button>"))
        self.assertIn("headline_length", rules_of(r))

    def test_repeated_same_cta_is_not_competing(self):
        body = clean_body('<a class="btn" href="#f">Start my free trial</a>' * 4)
        r = audit(page(body))
        self.assertNotIn("competing_ctas", rules_of(r))
        self.assertEqual(r["stats"]["distinct_cta_labels"], ["start my free trial"])

    def test_competing_and_vague_ctas(self):
        links = "".join(f'<a class="btn" href="/{i}">{t}</a>' for i, t in enumerate(
            ["Buy now", "Book a demo", "Download ebook", "Sign up",
             "Contact sales", "Claim offer", "Submit"]))
        r = audit(page(clean_body(links)))
        self.assertTrue({"competing_ctas", "vague_cta"} <= rules_of(r))
        finding = next(f for f in r["findings"] if f["rule"] == "competing_ctas")
        self.assertEqual(finding["severity"], "high")

    def test_form_friction_labels_and_required_phone(self):
        fields = "".join(f'<input name="f{i}" placeholder="F{i}">' for i in range(8))
        form = (f'<form>{fields}<input name="phone" type="tel" required>'
                '<input type="submit" value="Submit"></form>')
        r = audit(page(clean_body(form)))
        self.assertTrue({"form_friction", "form_labels", "required_phone"}
                        <= rules_of(r))

    def test_labelled_short_form_is_clean(self):
        form = ('<form><label for="e">Email</label>'
                '<input id="e" name="email" type="email">'
                '<button type="submit">Start my free trial</button></form>')
        r = audit(page(clean_body(form)))
        self.assertFalse({"form_friction", "form_labels", "form_no_submit"}
                         & rules_of(r))

    def test_form_without_submit_and_leaky_nav(self):
        nav = "<nav>" + "".join(f'<a href="/{i}">Section {i}</a>'
                                for i in range(9)) + "</nav>"
        r = audit(page(nav + clean_body('<form><input name="email" aria-label="Email"></form>')))
        self.assertTrue({"form_no_submit", "leaky_navigation"} <= rules_of(r))

    def test_thin_content(self):
        r = audit(page('<h1>A clear promise for buyers</h1><a class="btn" href="#">Buy now</a>'))
        self.assertIn("thin_content", rules_of(r))


class MetadataPerformanceTests(unittest.TestCase):
    def test_bare_page_metadata(self):
        r = audit(parse_html("<html><body><h1>Hi there friend</h1></body></html>"))
        self.assertTrue({"missing_title", "missing_meta_description",
                         "missing_open_graph", "missing_canonical",
                         "missing_viewport", "missing_charset", "missing_lang"}
                        <= rules_of(r))

    def test_noindex_flagged_as_low_not_fatal(self):
        html = BASE.format(body=clean_body(), desc=DESC).replace(
            "</head>", '<meta name="robots" content="noindex,follow"></head>')
        f = next(f for f in audit(parse_html(html))["findings"]
                 if f["rule"] == "noindex")
        self.assertEqual(f["severity"], "low")
        self.assertIn("paid", f["fix"])

    def test_render_blocking_exempts_defer_async_and_module(self):
        html = BASE.format(body=clean_body(), desc=DESC).replace("</head>", """
            <script src="/a.js"></script><script defer src="/b.js"></script>
            <script async src="/c.js"></script>
            <script type="module" src="/d.js"></script>
            <script type="application/ld+json">{}</script></head>""")
        f = next(f for f in audit(parse_html(html))["findings"]
                 if f["rule"] == "render_blocking_scripts")
        self.assertIn("/a.js", f["evidence"])
        self.assertNotIn("/b.js", f["evidence"])
        self.assertNotIn("/d.js", f["evidence"])

    def test_inline_weight_and_images(self):
        body = clean_body("<style>" + "a{color:red}" * 3000 + "</style>"
                          + '<img src="/x.png">' * 4)
        r = audit(page(body))
        self.assertTrue({"inline_css_weight", "image_dimensions", "image_alt",
                         "image_lazy_loading"} <= rules_of(r))

    def test_decorative_alt_is_not_a_finding(self):
        r = audit(page(clean_body(
            '<img src="/x.png" alt="" width="10" height="10">')))
        self.assertFalse({"image_alt", "image_dimensions"} & rules_of(r))

    def test_known_local_weight_counts_existing_assets_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "big.png").write_bytes(b"x" * 1_600_000)
            html = BASE.format(body=clean_body(
                '<img src="big.png" alt="x" width="1" height="1">'
                '<img src="https://cdn.example.net/remote.png" alt="y" width="1" height="1">'),
                desc=DESC)
            (root / "p.html").write_text(html)
            r = audit(parse_html(html, base_path=root / "p.html"))
        self.assertEqual(r["stats"]["known_local_assets"], 1)
        self.assertIn("page_weight", rules_of(r))


class TrustTrackingTests(unittest.TestCase):
    def test_tracking_patterns(self):
        p = parse_html("""<script src="https://www.googletagmanager.com/gtm.js?id=GTM-ABC123"></script>
            <script>fbq('init','1'); gtag('config','G-ABC12345');</script>
            <script src="https://snap.licdn.com/li.lms-analytics/insight.min.js"></script>""")
        self.assertEqual(set(detected_tracking(p)),
                         {"Google Tag Manager", "GA4", "Meta Pixel",
                          "LinkedIn Insight"})

    def test_missing_analytics_and_duplicate_ga4(self):
        self.assertIn("missing_analytics",
                      rules_of(audit(parse_html("<h1>Hello there buyer</h1>"))))
        html = BASE.format(body=clean_body(
            "<script>gtag('config','G-AAAAAA11');"
            "gtag('config','G-BBBBBB22');</script>"), desc=DESC)
        self.assertIn("multiple_analytics_ids", rules_of(audit(parse_html(html))))

    def test_trust_signals(self):
        r = audit(parse_html(
            "<html><body><h1>Buy our expensive thing now</h1>"
            "<p>" + " ".join(["words"] * 80) + "</p>"
            '<form><input name="e" aria-label="e"><button>Buy now</button></form>'
            "</body></html>"))
        self.assertTrue({"missing_social_proof", "missing_privacy_link",
                         "missing_contact", "missing_risk_reversal"} <= rules_of(r))


class ScoringAndCliTests(unittest.TestCase):
    def test_examples_score_apart(self):
        good = audit(parse_html(GOOD.read_text(), base_path=GOOD))
        flawed = audit(parse_html(FLAWED.read_text(), base_path=FLAWED))
        self.assertGreaterEqual(good["score"], 90)
        self.assertLess(flawed["score"], good["score"] - 30)
        self.assertTrue({"competing_ctas", "form_friction", "missing_viewport",
                         "missing_analytics", "render_blocking_scripts"}
                        <= rules_of(flawed))

    def test_scoring_is_deterministic_and_bounded(self):
        p = parse_html(FLAWED.read_text())
        self.assertEqual(audit(p), audit(p))
        empty = audit(parse_html(""))
        self.assertTrue(0 <= empty["score"] <= 100)
        self.assertTrue(all(0 <= v <= 100
                            for v in empty["category_scores"].values()))

    def test_disable_rule(self):
        p = parse_html(FLAWED.read_text())
        r = audit(p, disabled={"missing_viewport", "missing_analytics"})
        self.assertFalse({"missing_viewport", "missing_analytics"} & rules_of(r))
        self.assertGreater(r["score"], audit(p)["score"])

    def test_every_finding_has_a_fix_and_known_rule(self):
        for f in audit(parse_html(FLAWED.read_text()))["findings"]:
            self.assertIn(f["rule"], RULES)
            self.assertTrue(f["fix"].strip())
            self.assertIn(f["severity"], {"high", "medium", "low"})

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cli_json_and_min_score_gate(self):
        code, out, _ = self._run(["audit", str(FLAWED), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["tool"], "landinglint")
        self.assertLess(data["results"][0]["score"], 80)
        self.assertEqual(self._run(["audit", str(FLAWED), "--min-score", "80"])[0], 1)
        self.assertEqual(self._run(["audit", str(GOOD), "--min-score", "80"])[0], 0)

    def test_cli_fail_on_markdown_checks_and_errors(self):
        self.assertEqual(self._run(["audit", str(FLAWED), "--fail-on", "high"])[0], 1)
        code, out, _ = self._run(["audit", str(GOOD), "--format", "markdown"])
        self.assertEqual(code, 0)
        self.assertIn("| Category | Score | Weight |", out)
        self.assertIn("missing_viewport", self._run(["checks"])[1])
        self.assertEqual(self._run(["audit", "/no/such/page.html"])[0], 2)
        self.assertEqual(self._run(["audit", str(GOOD), "--disable", "nope"])[0], 2)
        self.assertEqual(self._run(["audit", str(GOOD), "--min-score", "101"])[0], 2)

    def test_cli_multiple_files_gate_uses_worst_page(self):
        code, out, _ = self._run(
            ["audit", str(GOOD), str(FLAWED), "--json", "--min-score", "80"])
        self.assertEqual(code, 1)
        self.assertEqual(len(json.loads(out)["results"]), 2)

    def test_cta_detection_ignores_plain_nav_links(self):
        p = page('<nav><a href="/about">About</a><a href="/blog">Blog</a></nav>'
                 '<h1>A clear promise for buyers</h1>')
        self.assertEqual(ctas(p), [])

    def test_malformed_html_does_not_crash(self):
        r = audit(parse_html("<html><body><h1>Unclosed headline here<p>text"
                             "<form><input name=e><button>Go now please"))
        self.assertIsInstance(r["score"], int)




class OptionalAiTests(unittest.TestCase):
    """No real network, no real keys: placeholders and fake transports only."""

    def setUp(self):
        self.results = [audit(parse_html(FLAWED.read_text()))]

    def test_no_key_skips_cleanly(self):
        from landinglint.llm import explain
        text, note = explain(self.results, env={},
                             transport=lambda *a: self.fail("network touched"))
        self.assertIsNone(text)
        self.assertIn("skipped", note)
        self.assertIn("needs none", note)

    def test_cli_no_key_full_lint_exit_zero(self):
        import os
        from unittest.mock import patch
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {}, clear=True), \
                redirect_stdout(out), redirect_stderr(err):
            code = main(["audit", str(FLAWED), "--explain"])
        self.assertEqual(code, 0)
        self.assertIn("Score:", out.getvalue())
        self.assertIn("AI explanation skipped", out.getvalue())

    def test_byok_openai_compatible_fake_transport(self):
        from landinglint.llm import explain
        seen = {}

        def fake(url, headers, payload, timeout):
            seen.update(url=url, headers=headers, payload=payload)
            return {"choices": [{"message": {"content": "1. Fix the viewport."}}]}

        text, note = explain(
            self.results,
            env={"LANDINGLINT_LLM_API_KEY": "placeholder-not-a-real-key",
                 "LANDINGLINT_LLM_BASE_URL": "https://llm.example.com/v1",
                 "LANDINGLINT_LLM_MODEL": "example-model"},
            transport=fake)
        self.assertEqual(text, "1. Fix the viewport.")
        self.assertEqual(seen["url"], "https://llm.example.com/v1/chat/completions")
        self.assertEqual(seen["payload"]["model"], "example-model")
        self.assertEqual(seen["headers"]["Authorization"],
                         "Bearer placeholder-not-a-real-key")
        # Findings go out; the page HTML does not.
        sent = json.dumps(seen["payload"])
        self.assertIn("missing_viewport", sent)
        self.assertNotIn("<!DOCTYPE html>", sent)
        self.assertNotIn("placeholder-not-a-real-key", note)

    def test_openai_api_key_fallback(self):
        from landinglint.llm import explain
        text, _ = explain(
            self.results, env={"OPENAI_API_KEY": "placeholder"},
            transport=lambda u, h, p, t: {
                "choices": [{"message": {"content": "plan"}}]})
        self.assertEqual(text, "plan")

    def test_local_ollama_fake_transport(self):
        from landinglint.llm import explain
        seen = {}

        def fake(url, headers, payload, timeout):
            seen.update(url=url, headers=headers, payload=payload)
            return {"message": {"content": "Local plan."}}

        text, note = explain(self.results, env={},
                             ollama_url="http://localhost:11434", transport=fake)
        self.assertEqual(text, "Local plan.")
        self.assertEqual(seen["url"], "http://localhost:11434/api/chat")
        self.assertEqual(seen["headers"], {})          # no key leaves the machine
        self.assertIn("Ollama", note)

    def test_ai_failure_never_fails_the_lint(self):
        from landinglint.llm import explain

        def boom(*args):
            raise OSError("connection refused")

        text, note = explain(self.results,
                             env={"LANDINGLINT_LLM_API_KEY": "placeholder"},
                             transport=boom)
        self.assertIsNone(text)
        self.assertIn("complete without it", note)
        self.assertNotIn("placeholder", note)


if __name__ == "__main__":
    unittest.main()
