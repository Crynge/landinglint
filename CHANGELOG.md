# Changelog

## 0.1.0 — 2026-12-11

- First release. Static HTML landing page lint: conversion (headline, CTA
  clarity and competition, form friction, leaky navigation), metadata
  (title, description, Open Graph, canonical, viewport, noindex),
  performance hints (render-blocking scripts, inline weight, third-party
  domains, image dimensions, known local page weight), trust and tracking
  (GA4/GTM/Meta/LinkedIn/TikTok/Microsoft tags, social proof, privacy,
  risk reversal) and accessibility (alt text, labels, heading order).
- Category scores with fixed, documented deductions; text, JSON and
  Markdown output; `--min-score` / `--fail-on` CI gates; `--disable` for
  rules a team has consciously opted out of; local files or a one-off URL fetch.
- Optional `--explain` AI fix plan using the user's own key or a local
  Ollama. The core is free, offline and key-free.
