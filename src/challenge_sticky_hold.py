"""
challenge_sticky_hold – a tiny state‑machine core for handling
human‑verification challenges with a “sticky hold” policy.

Pure logic (no I/O) lives at the top of the file; I/O helpers are
clearly separated below the ``# --- I/O ---`` marker.
"""

from __future__ import annotations
import json
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any

# ----------------------------------------------------------------------
# Pure functions – deterministic, side‑effect free
# ----------------------------------------------------------------------


def transition(state: str, event: str) -> str:
    """
    Return the next state given *state* and *event*.

    Valid states: idle, running, sticky_hold,
    human_takeover, class_d

    Valid events:
        - challenge_detected
        - human_took_over
        - human_cleared
        - site_repeat_challenge
        - reset

    Rules (as per specification):
        idle/running + challenge_detected  -> sticky_hold
        sticky_hold + human_took_over    -> human_takeover
        human_takeover + human_cleared   -> idle
        any non‑class_d + site_repeat_challenge -> class_d
        class_d + reset                  -> idle

    Any other combination raises ``ValueError``.
    """
    # Mapping: state -> {event: next_state}
    _TRANSITIONS: Dict[str, Dict[str, str]] = {
        "idle": {"challenge_detected": "sticky_hold"},
        "running": {"challenge_detected": "sticky_hold"},
        "sticky_hold": {"human_took_over": "human_takeover"},
        "human_takeover": {"human_cleared": "idle"},
        "class_d": {"reset": "idle"},
    }

    # The “any non‑class_d + site_repeat_challenge -> class_d” rule
    if state != "class_d" and event == "site_repeat_challenge":
        return "class_d"

    # Normal lookup
    try:
        return _TRANSITIONS[state][event]
    except KeyError:
        raise ValueError(f"Invalid transition: ({state!r}, {event!r})") from None


def retry_allowed(state: str) -> bool:
    """
    Return ``True`` if the automation may retry in *state*.
    Only ``idle`` and ``running`` permit retries.
    """
    return state in {"idle", "running"}


def should_escalate_to_class_d(prior_hits_for_site: int) -> bool:
    """
    The policy escalates to *class_d* when the site has been hit
    at least once before.
    """
    return prior_hits_for_site >= 1


def sticky_record(site: str, challenge_kind: str, ts_iso: str) -> Dict[str, Any]:
    """
    Create a sticky‑hold record dictionary.
    """
    return {
        "site": site,
        "challenge_kind": challenge_kind,
        "first_seen": ts_iso,
        "hits": 1,
        "state": "sticky_hold",
    }


# ----------------------------------------------------------------------
# I/O helpers – isolated from the pure core
# ----------------------------------------------------------------------
# --- I/O ---

_STATE_FILE_DEFAULT = Path("challenge_state.json")


def load_state(path: Path = _STATE_FILE_DEFAULT) -> Dict[str, Any]:
    """
    Load the persisted state dictionary from *path*.
    If the file does not exist, return a fresh default state.
    """
    if not path.is_file():
        return {"state": "idle", "site_hits": {}, "sticky_records": []}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state_dict: Dict[str, Any], path: Path = _STATE_FILE_DEFAULT) -> None:
    """
    Persist *state_dict* as JSON to *path*.
    """
    with path.open("w", encoding="utf-8") as f:
        json.dump(state_dict, f, indent=2, sort_keys=True)


def _now_iso() -> str:
    """Return the current UTC time as an ISO‑8601 string."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def record_challenge(
    state_path: Path,
    site: str,
    kind: str,
) -> None:
    """
    Record a new challenge for *site* of type *kind*.

    The function:
        1. Loads the persisted state.
        2. Determines whether this is a repeat hit.
        3. Applies the appropriate transition.
        4. Updates hit counters and sticky records.
        5. Persists the updated state.
    """
    state = load_state(state_path)

    prior_hits = state["site_hits"].get(site, 0)
    repeat = should_escalate_to_class_d(prior_hits)

    # Choose the event based on repeat‑challenge policy
    event = "site_repeat_challenge" if repeat else "challenge_detected"
    try:
        new_state = transition(state["state"], event)
    except ValueError:
        # A fresh challenge on a *different* site while already holding:
        # stay in sticky_hold and just append the record — never crash
        # the recorder, never silently retry.
        if event == "challenge_detected" and state["state"] in (
            "sticky_hold",
            "human_takeover",
        ):
            new_state = "sticky_hold"
        else:
            raise

    # Update counters
    state["site_hits"][site] = prior_hits + 1
    state["state"] = new_state

    # If we entered sticky_hold, create a record
    if new_state == "sticky_hold":
        rec = sticky_record(site, kind, _now_iso())
        state.setdefault("sticky_records", []).append(rec)

    save_state(state, state_path)


def clear_state(state_path: Path) -> None:
    """Reset the persisted state to the default."""
    save_state({"state": "idle", "site_hits": {}, "sticky_records": []}, state_path)


def status(state_path: Path) -> Dict[str, Any]:
    """Return the current persisted state (read‑only)."""
    return load_state(state_path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="challenge-sticky-hold")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # record subcommand
    rec = sub.add_parser("record", help="Record a new challenge")
    rec.add_argument("site", help="Site identifier")
    rec.add_argument("kind", help="Challenge kind (e.g. captcha)")
    rec.add_argument(
        "--state-file",
        type=Path,
        default=_STATE_FILE_DEFAULT,
        help="Path to the JSON state file",
    )

    # status subcommand
    st = sub.add_parser("status", help="Show current state")
    st.add_argument(
        "--state-file",
        type=Path,
        default=_STATE_FILE_DEFAULT,
        help="Path to the JSON state file",
    )

    # clear subcommand
    cl = sub.add_parser("clear", help="Reset the state")
    cl.add_argument(
        "--state-file",
        type=Path,
        default=_STATE_FILE_DEFAULT,
        help="Path to the JSON state file",
    )

    args = parser.parse_args(argv)

    if args.cmd == "record":
        record_challenge(args.state_file, args.site, args.kind)
        print(f"Recorded challenge for {args.site!r} (kind={args.kind})")
    elif args.cmd == "status":
        st = status(args.state_file)
        print(json.dumps(st, indent=2, sort_keys=True))
    elif args.cmd == "clear":
        clear_state(args.state_file)
        print("State cleared.")
    else:  # pragma: no cover
        parser.error("unknown command")


if __name__ == "__main__":
    main()
