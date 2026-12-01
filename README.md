# challenge-sticky-hold

A small shell for one browser-automation policy: **when a site shows a
human-verification challenge, stop — do not retry.** Record a sticky
hold, hand the session to a human, and if the *same* site challenges
again, escalate it to class D (closed to all automation) pending human
review.

This is a **shell only**: structure, config shape, pure state-machine
functions, and design notes. It is not a complete automation framework,
and it never attempts to bypass a challenge.

## Where the idea comes from

This shell is distilled from real browser-automation work in late
November 2026, when a minimal-CDP executor was settled as the working
form for automated browsing. The settled rule from that work was:
challenge hit means sticky hold — no retry, go to human takeover — and
one repeat on the same site means proposing the site for class D. The
reason is practical, not moral: retrying a challenge burns the session
and the site's trust, while a sticky record keeps the failure visible
and the next run honest about which sites are still automatable.

The differentiating point of this shell is the policy combination,
not the state machine itself: human-handoff state machines are common,
but "hit once → sticky hold with no retry; hit the same site again →
class D" as a single enforced rule is the part distilled from that
real work.

## Design notes

- **States:** `idle`, `running`, `sticky_hold`, `human_takeover`,
  `class_d`. `class_d` is terminal except for `reset` (human-only).
- **Transitions (pure, in `transition()`):** `idle`/`running` +
  `challenge_detected` → `sticky_hold`; `sticky_hold` +
  `human_took_over` → `human_takeover`; `human_takeover` +
  `human_cleared` → `idle`; any non-`class_d` state +
  `site_repeat_challenge` → `class_d`; `class_d` + `reset` → `idle`.
  Anything else raises `ValueError` — invalid transitions are loud,
  not silent.
- **No retry, by construction.** `retry_allowed()` is `True` only in
  `idle` and `running`. Once a challenge is recorded, the answer is
  `False` until a human clears it.
- **Escalation rule.** `should_escalate_to_class_d(prior_hits)` is
  `True` when the site has been hit at least once before — one repeat
  is enough.
- **Pure functions vs I/O.** The state machine and the escalation rule
  are pure; JSON state-file load/save and the CLI live below the
  `# --- I/O ---` marker. A second challenge on a *different* site
  while already holding stays in `sticky_hold` and appends a record
  instead of crashing the recorder.
- **No real data.** Only `example-site.test` appears as a site name.
  Real site identifiers belong in the untracked state file, never in
  the repo.

## Usage

```bash
cp config.example.yaml config.yaml   # edit the policy switches
python3 src/challenge_sticky_hold.py record example-site.test captcha --state-file /tmp/hold.json
python3 src/challenge_sticky_hold.py status --state-file /tmp/hold.json
python3 src/challenge_sticky_hold.py clear --state-file /tmp/hold.json
```

Recording the same site twice escalates it to `class_d`; `status`
shows the current state, per-site hit counts, and sticky records.

## Tests

Tests cover only the pure functions — the transition table is the part
that must not be wrong:

```bash
python3 -m unittest discover -s test -t .
```

9 tests: first-contact and running challenges → `sticky_hold`,
retry rules, repeat → `class_d`, `class_d` terminal except `reset`,
the human flow, the escalation predicate, and the record shape.

## License

MIT — see `LICENSE`.
