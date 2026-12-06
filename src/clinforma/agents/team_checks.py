"""Checks on the multi-agent implementer's config that code runs after the code-set lints (r3; fixed and adaptive
only: the single agent imports nothing from here).

They look at what happens at the trigger's own minute, which the demo run and the auditor's patients rarely touch
(the guide keeps synthetic events off the trigger minute), and at the death record:

- L1 one period, two flags (strict): two windows that start at the trigger itself, end at the same bound, carry a
  ``has`` constraint and have different inclusive flags. One period is one window, with one set of flags taken from
  the request's words. A window whose ``has`` constrains the trigger's own predicate (a period that must hold no
  second trigger) is left out: it must leave the trigger event itself out. Windows from the start of the record are
  never compared.
- L2 history at the trigger minute (advice): a window that ends at the trigger with ``end_inclusive: True`` and a
  ``(None, 0)`` history constraint, while another window starts at the trigger with ``start_inclusive: True``. An
  event at the trigger's minute then counts both as earlier history and as part of the stay (the first-trigger
  pattern of the guide and the authoring kit ends the history window before the trigger). A same-minute convention.
  A constraint on codes of the trigger's own predicate is left out (the trigger event itself is no history).
- L3 death record after discharge (advice): a death-only label in a window that starts at or after the index
  stay's discharge counts a "died" discharge (HOSPITAL_DISCHARGE//DIED) although neither the request nor an answer
  names a discharge disposition. The team convention (prompts/team_conventions.md) is the death record (MEDS_DEATH)
  alone there. A combined outcome (readmission or death) is left alone.

An early-exit check (a window from the trigger with ``start_inclusive: False`` that forbids a discharge or a death)
was considered and dropped: three dev reference configs taken from MEDS-DEV use exactly that construct.

A strict message must be answered: change the config, or keep it with words of the request or of a user's answer
(``ImplementerOut.kept``), which code finds (``grounding.quote_found``). Advice is shown once.
"""

from __future__ import annotations

import re
from datetime import timedelta

import yaml

from clinforma.agents import codesets

DIED = "HOSPITAL_DISCHARGE//DIED"
DISCHARGE = "HOSPITAL_DISCHARGE//"
DEATH_CODES = frozenset({DIED, "MEDS_DEATH"})


def _config(config_yaml: str) -> dict:
    try:
        cfg = yaml.safe_load(config_yaml) or {}
    except yaml.YAMLError:
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _windows(cfg: dict) -> dict[str, dict]:
    w = cfg.get("windows")
    return {str(k): v for k, v in w.items() if isinstance(v, dict)} if isinstance(w, dict) else {}


def bound(windows: dict[str, dict], name: str, side: str, seen: frozenset = frozenset()):
    """A window bound as ``(anchor, offset, steps)``: anchor ``trigger`` or ``null``, the offset from it, and the
    event-bound steps after it (a predicate name, ``-name`` for a backward bound); None when it cannot be followed
    back."""
    from aces.config import WindowConfig
    from aces.utils import parse_timedelta

    w = windows.get(name)
    if w is None or (name, side) in seen or side not in ("start", "end"):
        return None
    expr = w.get(side)
    if expr is None:
        return ("null", timedelta(0), ())
    try:
        p = WindowConfig._parse_boundary(str(expr))
    except Exception:
        return None
    ref, here = p["referenced"], seen | {(name, side)}
    if ref == "trigger":
        base = ("trigger", timedelta(0), ())
    elif ref in ("start", "end"):
        base = bound(windows, name, ref, here)
    elif "." in ref:
        other, other_side = ref.split(".", 1)
        base = bound(windows, other, other_side, here)
    else:
        return None
    if base is None:
        return None
    anchor, off, steps = base
    if p["event_bound"]:
        return anchor, off, steps + (p["event_bound"],)
    if p["offset"]:
        try:
            delta = parse_timedelta(p["offset"])
        except Exception:
            return None
        return (anchor, off, steps + (str(delta),)) if steps else (anchor, off + delta, steps)
    return base


def _at_trigger(b) -> bool:
    return b is not None and b[0] == "trigger" and b[1] == timedelta(0) and not b[2]


def _show(b) -> str:
    anchor, off, steps = b
    s = anchor if not off else f"{anchor} {'+' if off >= timedelta(0) else '-'} {abs(off)}"
    return s + "".join(f" -> {x}" for x in steps)


def _forbidden(w: dict) -> list[str]:
    """Predicates a window's ``has`` forbids: ``(None, 0)``."""
    out = []
    for pred, c in (w.get("has") or {}).items():
        parts = [x.strip() for x in str(c).strip("()").split(",")]
        if len(parts) == 2 and parts[0] in ("None", "null", "") and parts[1] == "0":
            out.append(str(pred))
    return out


def one_period_two_flags(config_yaml: str) -> list[str]:
    """L1."""
    cfg = _config(config_yaml)
    windows = _windows(cfg)
    trigger = str(cfg.get("trigger", ""))
    spans: dict[tuple, list[tuple[str, tuple]]] = {}
    for name, w in windows.items():
        has = {str(k) for k in (w.get("has") or {})}
        if not has or trigger in has:
            continue
        s, e = bound(windows, name, "start"), bound(windows, name, "end")
        if not _at_trigger(s) or e is None:
            continue
        flags = (w.get("start_inclusive"), w.get("end_inclusive"))
        spans.setdefault((s, e), []).append((name, flags))
    out = []
    for (s, e), ws in spans.items():
        if len({f for _, f in ws}) > 1:
            names = ", ".join(f"`{n}` (start_inclusive {f[0]}, end_inclusive {f[1]})" for n, f in ws)
            out.append(f"windows {names} cover the same period ({_show(s)} to {_show(e)}) with different inclusive "
                       "flags, so an event at either end counts for one window and not for the other. Use one set of "
                       "flags for the period, taken from the request's words, or say in `kept` which words of the "
                       "request or of an answer make them differ")
    return out


def history_at_trigger(config_yaml: str) -> list[str]:
    """L2."""
    cfg = _config(config_yaml)
    windows = _windows(cfg)
    stay_from_trigger = [n for n, w in windows.items()
                         if _at_trigger(bound(windows, n, "start")) and w.get("start_inclusive") is True]
    if not stay_from_trigger:
        return []
    groups = codesets.group_matches(config_yaml)
    trigger_codes = groups.get(str(cfg.get("trigger", "")), set())
    out = []
    for name, w in windows.items():
        if w.get("end_inclusive") is not True or bound(windows, name, "start") != ("null", timedelta(0), ()):
            continue
        if not _at_trigger(bound(windows, name, "end")):
            continue
        # an event that is the trigger itself (a discharge-triggered config's died discharge) is no history, and
        # neither is a death: "alive at the trigger" counts the trigger's minute (r3 review: L2's advice moved the
        # in-hospital deaths recorded at the discharge minute into a post-discharge death label)
        history = [p for p in _forbidden(w) if "birth" not in p.lower() and not (groups.get(p, set()) & trigger_codes)
                   and not (groups.get(p) and groups[p] <= DEATH_CODES)]
        if history:
            out.append(f"window `{name}` looks for earlier {', '.join(f'`{p}`' for p in history)} up to and "
                       f"including the trigger's minute, while `{stay_from_trigger[0]}` counts that minute as part "
                       "of the stay: an event at the trigger's own minute then counts as both. The first-trigger "
                       "pattern ends the history window before the trigger (end_inclusive False), unless the "
                       "request's words include the trigger's minute")
    return out


def _after_discharge(cfg: dict, windows: dict[str, dict], name: str, groups: dict[str, set]) -> bool:
    """True when window ``name`` starts at or after the index stay's discharge: after a discharge step, or at or
    after a trigger that is a discharge."""
    b = bound(windows, name, "start")
    if b is None:
        return False
    anchor, off, steps = b

    def is_discharge(pred: str) -> bool:
        return any(c.startswith(DISCHARGE) for c in groups.get(pred, ()))

    if any(not s.startswith("-") and is_discharge(s) for s in steps):
        return True
    return anchor == "trigger" and off >= timedelta(0) and is_discharge(str(cfg.get("trigger", "")))


def died_discharge_label(config_yaml: str, words: list[str]) -> list[str]:
    """L3: ``words`` are the request and the user's answers."""
    if names_disposition(words):
        return []
    cfg = _config(config_yaml)
    windows = _windows(cfg)
    groups = codesets.group_matches(config_yaml)
    # a death-only label: its codes are death records; a combined outcome (readmission or death) is left alone
    preds = sorted({str(w["label"]) for n, w in windows.items()
                    if w.get("label") and DIED in groups.get(str(w["label"]), ())
                    and groups[str(w["label"])] <= DEATH_CODES
                    and _after_discharge(cfg, windows, n, groups)})
    if not preds:
        return []
    return [f"the label {', '.join(f'`{p}`' for p in preds)} counts {DIED} in a window after the index stay's "
            "discharge, but neither the request nor an answer names a discharge disposition: by the team convention "
            "a death after the stay is the death record (MEDS_DEATH) alone"]


DISPOSITION = re.compile(
    r"disposition|discharge (status|location|type)|hospital_discharge//died|"
    r"discharged? (as |with (a |the )?(status |disposition )?)?(dead|died|expired|deceased)|"
    r"(died|dead|expired|deceased) (at|on|as) (the |a )?discharge")


# a disposition named only to set it aside ("not the discharge disposition", "regardless of discharge location")
NEGATED_DISPOSITION = re.compile(
    r"\b(not|regardless of|irrespective of|rather than|instead of|ignoring|ignore)\s+(by\s+|from\s+|on\s+)?"
    r"(the\s+|a\s+|any\s+|its\s+)?(discharge\s+)?(disposition|location|status|type)s?\b")


def names_disposition(words: list[str]) -> bool:
    """True when a text names the discharge disposition ('discharge disposition', 'discharged dead', 'died at
    discharge', 'discharge status'); 'death within 30 days of discharge' does not, and neither does a disposition
    named only to set it aside ('not the discharge disposition')."""
    return any(DISPOSITION.search(NEGATED_DISPOSITION.sub(" ", (text or "").lower())) for text in words)


def strict_problems(config_yaml: str) -> list[str]:
    """L1."""
    return one_period_two_flags(config_yaml)


def advice_problems(config_yaml: str, words: list[str], outcome_answered: bool = False) -> list[str]:
    """L2 and L3; L3 is off when the user answered which records count (``outcome.event``)."""
    return history_at_trigger(config_yaml) + ([] if outcome_answered else died_discharge_label(config_yaml, words))


# ---------------------------------------------------------------------------
# L5 (r5, adaptive graph only): code settles one flag (``workflow.settle_stay_end``)
# ---------------------------------------------------------------------------

STAY_KINDS = (("HOSPITAL_ADMISSION//", "HOSPITAL_DISCHARGE//"), ("ICU_ADMISSION//", "ICU_DISCHARGE//"))


def stay_end_windows(config_yaml: str) -> list[str]:
    """L5: windows that run a fixed time from the trigger, include the trigger's own minute
    (``start_inclusive: True``), carry no label or index, and forbid only the end of the trigger's own kind of stay:
    its discharge (at least one predicate) or a death record. A discharge at the trigger's own minute can only end
    the previous stay (the next one starts in that minute, as in a transfer), so counting that minute leaves the new
    stay out. MEDS-DEV writes such windows start-exclusive (44 of its 45 from-trigger windows that forbid only a
    discharge or a death), as do the dev references. A window that also forbids another event, or that shares its
    period with another window carrying a ``has`` (L1's case), is left alone."""
    cfg = _config(config_yaml)
    windows = _windows(cfg)
    groups = codesets.group_matches(config_yaml)
    trigger = groups.get(str(cfg.get("trigger", "")), set())
    ends = tuple(end for start, end in STAY_KINDS if any(c.startswith(start) for c in trigger))
    if not ends:
        return []
    periods: dict[tuple, int] = {}
    for name, w in windows.items():
        if w.get("has"):
            key = (bound(windows, name, "start"), bound(windows, name, "end"))
            periods[key] = periods.get(key, 0) + 1
    out = []
    for name, w in windows.items():
        if w.get("start_inclusive") is not True or w.get("label") is not None or w.get("index_timestamp") is not None:
            continue
        s, e = bound(windows, name, "start"), bound(windows, name, "end")
        if not _at_trigger(s) or e is None or e[0] != "trigger" or e[2] or e[1] <= timedelta(0):
            continue
        has, forbidden = w.get("has") or {}, _forbidden(w)
        if not has or len(forbidden) != len(has) or periods.get((s, e), 0) > 1:
            continue
        sets = [groups.get(p) or set() for p in forbidden]
        if not all(sets) or not all(c.startswith(ends) or c.startswith("MEDS_DEATH") for cs in sets for c in cs):
            continue
        if any(c.startswith(ends) for cs in sets for c in cs):
            out.append(name)
    return out


_WINDOW_NAME = re.compile(r"""(?P<name>[^:#'"\s][^:#]*?|'[^']*'|"[^"]*")\s*:\s*(#.*)?$""")
_START_TRUE = re.compile(r"^(?P<head>\s*start_inclusive\s*:\s*)(?:true|True|TRUE)(?P<tail>\s*(?:#.*)?)$")


def open_start(config_yaml: str, names: list[str]) -> str:
    """The config with ``start_inclusive: False`` on the named windows. Only those lines change where the windows
    are written as blocks (comments and the rest of the text stay as they are); otherwise the config is written
    again from its parsed form. Either way the result parses to the config with just those flags changed."""
    want = set(names)
    expect = _config(config_yaml)
    for n in want:
        expect["windows"][n]["start_inclusive"] = False
    lines = config_yaml.splitlines(keepends=True)
    done, in_windows, child, current = set(), False, None, None
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        if not body.strip() or body.lstrip().startswith("#"):
            continue
        indent = len(body) - len(body.lstrip(" "))
        if indent == 0:
            in_windows, child, current = body.startswith("windows:"), None, None
            continue
        if not in_windows:
            continue
        child = indent if child is None else child
        if indent == child:
            m = _WINDOW_NAME.fullmatch(body.strip())
            current = m.group("name").strip("'\"") if m else None
        elif indent > child and current in want and (m := _START_TRUE.match(body)):
            lines[i] = m.group("head") + "False" + m.group("tail") + line[len(body):]
            done.add(current)
    text = "".join(lines)
    if done == want and _config(text) == expect:
        return text
    return yaml.safe_dump(expect, sort_keys=False)
