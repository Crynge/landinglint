# landinglint — a free landing page audit and CRO lint for your HTML

**Landing page audit, conversion rate optimisation (CRO) checks and page-speed hints in one command — on the HTML file you already have. No account, no API key, no SaaS seat, no telemetry.**

Lighthouse will tell you your Largest Contentful Paint. It will not tell you that your paid landing page has seven different calls to action, a nine-field form, a headline that says "Welcome to our website", no conversion tag, and a full site nav leaking the clicks you just bought. landinglint checks the marketing half of the page *and* the technical half, scores five categories, and gives every finding a fix in plain English — then exits non-zero in CI if a deploy makes the page worse.

Built by a performance marketer who kept finding the same fifteen mistakes on pages with real ad spend behind them.

## Who it's for

- **Performance / PPC marketers** doing a pre-launch check before budget hits a page, or auditing a client's landing page without asking for logins.
- **CRO and growth folks** who want a repeatable first pass before the interesting work — hypotheses, tests, copy.
- **Developers and agencies** who want landing page quality in CI: `--min-score 80` fails the build when someone ships a page with no viewport and three render-blocking scripts.
- **AI agents**: a bundled Agent Skill lives in [`skills/landinglint/`](skills/landinglint/SKILL.md), and `--format json` is the whole report.

## Quick start

Requires Python 3.11+. No dependencies, nothing to sign up for.

```bash
git clone https://github.com/Crynge/landinglint.git
cd landinglint
pip install -e .          # or skip it: PYTHONPATH=src python3 -m landinglint ...
landinglint audit examples/flawed-landing-page.html
```

Then your own page:

```bash
landinglint audit dist/offer.html                       # local / build output, offline
landinglint audit https://example.com/offer             # or fetch a URL once
landinglint audit dist/*.html --min-score 80            # CI gate
landinglint audit offer.html --format markdown -o audit.md
landinglint audit offer.html --json | jq '.results[0].findings[].rule'
```

## What the output looks like

Real output from the synthetic page in [`examples/flawed-landing-page.html`](examples/flawed-landing-page.html) (fictional brand, deliberately flawed; the six high-severity findings of 28):

```text
landinglint audit
=================
Page: examples/flawed-landing-page.html
Score: 44/100   Findings: 28 (6 high, 12 medium, 10 low)
  conversion 15   performance 56   metadata 52   trust and tracking 60   accessibility 61
Words: 65  CTAs: 7 (7 distinct)  Forms: 1 (9 fields)  Images: 4  Scripts: 3  Links: 16
Tracking: none found
Known weight (lower bound): 2.3 KB (HTML 2.3 KB + 0 local asset(s); remote assets not downloaded)

1. [HIGH] competing_ctas [conversion] — 7 different CTA labels on one page.
   Fix: Pick one primary conversion for this page and repeat that same label; demote the rest to plain text links or cut them. Repeating one CTA is good — inventing seven is a menu, not a funnel.
   evidence: book a demo; buy now; click here; contact sales; download the ebook; sign up; submit

2. [HIGH] form_friction [conversion] — Form 1 asks for 9 visible fields up front.
   Fix: Ask only what you need to start the conversation (often name + email); collect the rest after the first yes, or split it into steps.
   evidence: first_name, last_name, email, phone, company, job_title, budget, website, message

3. [HIGH] vague_headline [conversion] — Headline greets the visitor instead of stating the offer.
   Fix: Replace it with the outcome plus who it is for, in the words the ad used.
   evidence: Welcome to our website

4. [HIGH] render_blocking_scripts [performance] — 3 script(s) in <head> without defer/async.
   Fix: Add defer (or async for independent tags), or move them to the end of <body>. Each one pauses first paint while it downloads and runs.
   evidence: https://cdn1.example.net/jquery.js; https://widgets.example.net/chat.js; https://slider.example.net/slider.js

5. [HIGH] missing_viewport [metadata] — No viewport meta tag.
   Fix: Add <meta name="viewport" content="width=device-width, initial-scale=1"> — without it phones render a shrunken desktop page, and most paid clicks are phones.

6. [HIGH] missing_analytics [trust and tracking] — No GA4, GTM, Meta, LinkedIn, TikTok or Microsoft tag found in the HTML.
   Fix: If this page takes paid traffic, you are buying clicks you cannot measure. Install the tag (or confirm it is injected server-side / by a consent tool this static check cannot see) and test a conversion end to end.
…22 more findings: leaky nav, two H1s, vague CTAs, undimensioned images,
six asset domains, no meta description or Open Graph, no privacy link on a
page collecting form data, unlabelled fields, missing alt text, and more.
```

And the companion [`examples/good-landing-page.html`](examples/good-landing-page.html), written to pass:

```text
landinglint audit
=================
Page: examples/good-landing-page.html
Score: 100/100   Findings: 0 (0 high, 0 medium, 0 low)
  conversion 100   performance 100   metadata 100   trust and tracking 100   accessibility 100
Words: 189  CTAs: 2 (1 distinct)  Forms: 1 (2 fields)  Images: 2  Scripts: 1  Links: 6
Tracking: Google Tag Manager
Known weight (lower bound): 3.1 KB (HTML 3.1 KB + 0 local asset(s); remote assets not downloaded)

No findings. That means the static HTML is clean — it does not mean the page converts. Test the offer.
Static HTML only: no JavaScript executed, no browser, no real load time. Pair with Lighthouse/WebPageTest for timings and with a real test for conversion.
```

That 100 is not a claim that the page would convert — it is a demo page built to satisfy a checklist, and the tool says so in its own output. The score is for watching *the same page* improve, and for gating deploys.

## The checks

44 rules across five weighted categories. `landinglint checks` prints them all.

| Category | Weight | What it looks at |
|---|---:|---|
| **Conversion** | 30% | One H1, headline length, "Welcome"-style headlines, CTA presence, vague CTA copy (*Submit*, *Click here*), **competing CTAs** (distinct labels — repeating one CTA is good, inventing seven is a menu), over-long buttons, leaky navigation, thin copy, form friction (field count, missing submit, required phone) |
| **Performance** | 25% | Render-blocking head scripts (defer/async/module exempt), stylesheet and script counts, third-party domains, inline CSS/JS weight, HTML weight, known local page weight, image width/height (layout shift), lazy loading |
| **Metadata** | 20% | Title and meta description presence and length, Open Graph, canonical, viewport, charset, `noindex` (flagged *low*, because it is often correct for paid-only pages) |
| **Trust & tracking** | 15% | GA4 / GTM / Meta Pixel / LinkedIn / TikTok / Microsoft UET tags, duplicate GA4 IDs, social proof, privacy link, contact route, risk reversal (guarantee, trial, cancel anytime) |
| **Accessibility** | 10% | `lang`, image alt text (decorative `alt=""` passes), form labels (a placeholder is not a label), generic link text, empty controls, heading order |

### How the score works

Boring on purpose: each category starts at 100, a high finding deducts 18, medium 9, low 4, floored at 0, and the overall score is the weighted mean. No hidden model, no benchmark database, no "AI score". Thresholds (more than five form fields, more than four distinct CTAs, 20 KB of inline CSS) are judgement calls from practice — argue with them in an issue, or `--disable` the rule.

## Free, and bring your own key

**landinglint is free forever, MIT licensed, and the whole lint runs with no API key, no paid service, no account and no telemetry.** On a local HTML file it makes no network calls at all.

There is one optional extra: `--explain` turns the findings into a prioritised CRO fix plan with headline and CTA rewrite drafts. It uses **your** key or **your** machine — nothing is bundled, and the tool never asks for a key to do its actual job.

```bash
# Your own key, any OpenAI-compatible endpoint
export LANDINGLINT_LLM_API_KEY="your-key-here"     # OPENAI_API_KEY also works
export LANDINGLINT_LLM_MODEL="gpt-4o-mini"          # optional
export LANDINGLINT_LLM_BASE_URL="https://api.openai.com/v1"   # optional, point it anywhere compatible
landinglint audit offer.html --explain

# Or fully local, no key at all
landinglint audit offer.html --explain --ollama            # http://localhost:11434
landinglint audit offer.html --explain --ollama http://localhost:11434
```

- **No key?** The full audit runs exactly the same and the explanation is skipped with one line. It is never an error and it never nags.
- **What gets sent**, if you opt in: the findings and stats JSON — rule ids, scores, your headline and CTA labels as evidence. **Not your page HTML.** With Ollama, nothing leaves the machine.
- **Keys stay local.** They are read from your environment, sent only as the auth header to the endpoint you configured, and never logged, printed or written to a report. A failed AI request never fails the lint or changes its exit code.
- The model is told to work only from the findings and not to invent traffic, conversion rates or testimonials. Treat its rewrites as drafts to test.

## CLI reference

```text
landinglint audit TARGET [TARGET ...] [options]
landinglint checks
```

| Option | What it does |
|---|---|
| `TARGET` | One or more local HTML files, or `http(s)` URLs fetched once (no JavaScript executed) |
| `--format text\|json\|markdown` | Output format (default `text`) |
| `--json` | Shorthand for `--format json` |
| `-o, --output FILE` | Write the report to a file |
| `--min-score N` | Exit 1 if any page scores below N — the CI gate |
| `--fail-on high\|medium\|low` | Exit 1 if any finding is at least this severe |
| `--disable rule,rule` | Skip rules your team has consciously opted out of (ids from `landinglint checks`) |
| `--explain` | Optional AI fix plan with your own key or local Ollama (see above) |
| `--ollama [URL]` | Use a local Ollama for `--explain` |
| `--timeout SECONDS` | URL fetch timeout (default 15) |

Exit codes: `0` clean or gate passed · `1` gate failed · `2` unreadable input or bad options.

Environment for the optional AI layer: `LANDINGLINT_LLM_API_KEY` (fallback `OPENAI_API_KEY`), `LANDINGLINT_LLM_BASE_URL`, `LANDINGLINT_LLM_MODEL`, `LANDINGLINT_OLLAMA_URL`.

In CI, that is one line after your build:

```yaml
- run: PYTHONPATH=src python3 -m landinglint audit dist/offer.html --min-score 80 --disable noindex
```

## Honest limits

- **Static analysis, not a browser.** No JavaScript is executed and nothing is rendered, so JS-injected CTAs, forms, tags and copy are invisible; there is no real load time, no LCP/CLS measurement, no above-the-fold layout and no screenshot. Pair it with Lighthouse or WebPageTest for timings — this tool covers what they do not check, and vice versa.
- **Detection is heuristic.** CTAs are found from buttons, submit controls, button-styled links and action copy; social proof and risk reversal are copy patterns. A clever page can fool it in both directions, which is why every finding shows its evidence.
- **Tracking may be legitimately absent from the HTML** — consent tools and server-side tagging inject tags later. "No tag found" means *go and verify a conversion end to end*, not *you have no tracking*.
- **Page weight is a lower bound.** It counts the HTML plus referenced files that exist locally; remote assets are never downloaded just to weigh them.
- **A score is not a conversion rate.** Nothing here predicts revenue, and no rule substitutes for talking to customers or running a test. It catches the unforced errors so your test budget goes on the offer.

## FAQ

**Is this a Lighthouse replacement?**
No, and it does not want to be. Lighthouse measures a rendered page; landinglint reads the HTML you ship and checks the marketing decisions in it. Run both.

**Why HTML files instead of only URLs?**
Because pre-launch is when fixes are cheap. Local files work offline, in CI, on staging builds and on client pages you should not be uploading anywhere. URLs work too, fetched once.

**My page is React/Next/Vue. Useful?**
Audit the built or server-rendered HTML. If the shipped HTML is an empty `<div id="root">`, landinglint will say the copy is thin and the CTA is missing — which is also roughly what a crawler and a slow phone see first. That may be an acceptable trade-off; it should be a known one.

**The form is nine fields because sales insists.**
Then `--disable form_friction` and write down why. Or split it into steps and keep the first step short. The rule exists to make it a decision.

**Do I need an AI key?**
No. Every check, score, report and CI gate is free and key-free. `--explain` is an optional summary layer on your own key or a local model.

**Can I use it on client work?**
Yes — MIT, no account, nothing leaves your machine unless you opt into `--explain` with a hosted model (and even then it is findings, not HTML).

**Why is `noindex` only low severity?**
Because paid-only landing pages are often noindexed on purpose. Flagging it as a catastrophe would train people to ignore the tool.

## Roadmap

- Config file (`landinglint.toml`) for thresholds, disabled rules and per-page minimum scores
- Ad-to-page message match: pass the ad headline/keyword and check the H1 actually repeats the promise
- Diff mode for CI — report only findings a pull request introduced
- More tag patterns (consent managers, call tracking, heatmaps) and a "tags nobody reads" script inventory
- Structured data checks (FAQ/Product/Review schema) where they belong on a landing page
- Optional rendered-HTML input guidance for teams already running a headless browser, without making one a dependency

Issues with real false positives are the most valuable contribution there is — see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT © 2026 Sameer Alam. Free to use, fork and ship in client work.
