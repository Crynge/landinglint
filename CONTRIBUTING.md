# Contributing

Thanks for looking. This is a small, dependency-free tool and it wants to
stay that way.

- **Stdlib only, Python 3.11+.** No runtime dependencies, no bundled API
  keys, no telemetry, no network calls in the core lint.
- **A new rule needs three things:** an entry in `RULES` in
  `src/landinglint/rules.py`, a fix written for a marketer rather than a
  spec ("phones render a shrunken desktop page", not "viewport absent"),
  and a test that shows it firing *and* not firing.
- **Honest scope.** If a check needs a browser, layout or executed
  JavaScript to be true, it does not belong here — or it must say plainly
  that it is a hint. False confidence is worse than a missing rule.
- **No invented benchmarks.** Thresholds are judgement calls; say so, and
  make them easy to argue with in an issue.

Run the tests before opening a PR:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m landinglint audit examples/flawed-landing-page.html
```

Real-world false positives are the most useful bug report there is. Please
strip client names, tag IDs and copy you do not have the right to share —
a reduced HTML snippet that still triggers the rule is perfect.
