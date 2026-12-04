"""How one attempt of a batch cell ended, and whether the batch runner may run that cell again.

A cell is one (label, task, run index) of a batch. ``experiments/evaluate.py`` gives a cell up to three attempts
that reached the provider (``counted``), and six attempts in all. Each attempt gets one class, decided by code
from the run folder (``results/runs/<run_id>/state.json`` and ``trace.jsonl``) and the run's log, never from the
outcome and never from the score row's ``error`` field: for a run that died before any config that field says
only "no config" (scorer.py).

Classes
- ``complete``      scored; the run ended normally (finish, step_cap, audit_pass, repair_cap, no_audit).
- ``budget``        scored; the run stopped at the token cap.
- ``system_error``  scored; the run ended on an error the system itself caused: the model's replies failed
                    validation on every retry (``LLMValidationError``), or the same provider error came back at the
                    same place on a rerun although the provider was working (``repeated_system_failure``).
- ``infra``         scored or not; the model provider failed: transient retries exhausted, a usage or rate limit,
                    the CLI missing or failing, a timeout, the spend cap, an exception raised inside the model call
                    (the last traceback of the log passes through llm.py's backend call) or one of a provider SDK's
                    error types (``PROVIDER_ERROR_TYPES``). Also a validation failure whose rejected replies were the
                    provider's limit messages: llm.py caches such a reply like any other, so the runner takes those
                    entries out of the response cache (``RunEnd.limit_reply_keys``) and the rerun asks the provider
                    again. A run that ended on another error (the client gave up after transient errors, a crash)
                    is read the same way: a limit message among the failing role's replies is no model reply, and
                    its cache entry is taken out too.
- ``crash_system``  no score; the process died on an exception that is not an infrastructure error. That holds
                    whatever the message names: an error that system code raised stays the system's when it quotes
                    429, 503 or a limit ("index 503 is out of bounds", "step limit reached"). Also an
                    infrastructure failure without a score row that came back the same at the same place on a
                    rerun although the provider was working (``repeated_system_failure``).
- ``infra_missing`` no score; no usable run folder (the process died before or without a checkpoint, or was
                    killed), or the run died on an OS, connection or memory error.
- ``unscored``      no score; the run itself ended (normally, at the cap or on a validation failure) and the
                    process died afterwards, while scoring. The saved state is the run's result.

What the runner does with a class
- ``KEPT``: the score row is appended to scores.jsonl; the cell is settled. A system error counts as an incorrect
  run and is never rerun.
- ``RERUN``: no score row; the cell is queued again with the same run index and the response cache on, so the
  rerun replays the calls that were answered and continues the same sample. At most ``MAX_ATTEMPTS`` attempts
  count: an attempt in which the provider answered no model call (it was down throughout, or the rerun only
  replayed its cache) does not use up the cell. ``MAX_TOTAL_ATTEMPTS`` bounds all attempts, so that a failure
  that never reaches the provider still ends.
- ``NEVER_RERUN``: no score row and no rerun. A system crash counts as an incorrect run. An unscored run is
  scored from its saved state (``evaluate.py --score-unscored``), because running it again could draw a
  different sample.

The patterns come from llm.py's own strings (``_LIMIT_WORDS``, the exception names, ``_backend_call``); the tests
build every fixture by making llm.py raise.

The attempt log (``attempts.jsonl``) also holds notes that are not attempts: the lock of the confirmatory data
(``eval/lock.py``) appends ``{"kind": "lock", ...}``. An attempt record never has ``kind``, and every reader of the log
keeps the attempt records only (``is_attempt``, ``attempt_records``): the batch runner, the confirmatory analysis,
the rescoring, and the rules here. ``grid_states`` is where every planned cell stands by these rules: what the batch
runner plans by, and what the lock reads (``SETTLED_STATES``).
"""

from __future__ import annotations

import builtins
import json
import re
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from clinforma.llm import _LIMIT_WORDS, LLMClient, LLMValidationError, SpendCapReached

CLASSES = ("complete", "budget", "system_error", "infra", "crash_system", "infra_missing", "unscored")
KEPT = ("complete", "budget", "system_error")
RERUN = ("infra", "infra_missing")
NEVER_RERUN = ("crash_system", "unscored")
MAX_ATTEMPTS = 3            # one first attempt and at most two reruns per cell, among the attempts that count
MAX_TOTAL_ATTEMPTS = 6      # every attempt of a cell, counted or not (the keyboard's interrupts apart)
SETTLED_STATES = ("scored", "crash_system", "exhausted")    # cells that no command will run or score again
NOTE_KEY = "kind"           # a record of the attempt log that has this key is a note (the lock), not an attempt
ERROR_CHARS = 500           # how much of a run's error text an attempt record keeps
_REPLY_CHARS = 400          # a provider's limit message is short; a model's reply about the task is not
_KEEP_REPLIES = 6           # replies kept per role while reading a trace (validation retries are fewer)


# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------

def _standalone(codes: Iterable[str]) -> str:
    """Status codes as whole tokens: not inside an ICD code (``9CM//429``), a count (``15290``) or a quoted key."""
    return r"(?<![\w./'\"-])(?:" + "|".join(codes) + r")(?![\w/'\"-])"


# llm.py's limit words, without "timeout" (unavailable, but not a limit message), plus the phrase the claude CLI
# really prints at a usage limit, "You've hit your limit", which none of llm.py's words matches.
_LIMIT_PHRASES = tuple(w for w in _LIMIT_WORDS if not w.isdigit() and w != "timeout") + (
    "hit your limit", "too many requests")
_LIMIT_CODES = tuple(w for w in _LIMIT_WORDS if w.isdigit())
_LIMIT = re.compile("|".join(re.escape(p) for p in _LIMIT_PHRASES) + "|" + _standalone(_LIMIT_CODES), re.I)

# Anything that says the provider, or the way to it, was not available: limits, timeouts, the network, the login,
# the bill, the CLI itself. Used only to keep a failure in class ``infra`` (see ``same_failure``), so it is broad.
_UNAVAILABLE = re.compile(
    _LIMIT.pattern + "|" + "|".join(re.escape(w) for w in _LIMIT_WORDS if not w.isdigit())
    + r"|timed out|deadline|unavailable|try again|temporar|quota|capacity"
    + r"|connect|network|socket|\bdns\b|\bssl\b|\btls\b|certificate|proxy|fetch failed"
    + r"|econnreset|econnrefused|etimedout|enotfound|eai_again|ehostunreach|enetunreach|epipe"
    + r"|internal server error|bad gateway"
    + r"|log ?in\b|logged in|api key|credential|authenticat|authori[sz]|\bauth\b|oauth|forbidden|permission"
    + r"|\baccess\b|account|credit|billing|payment|subscription|expired"
    + r"|cli not found|claude cli exit"
    + "|" + _standalone(("401", "403", "408", "500", "502", "503", "504", r"52\d")), re.I)


def limit_wording(text: str | None) -> bool:
    """True when ``text`` reads like a provider limit message: a usage or rate limit, overload, HTTP 429 / 529 / 503."""
    return bool(text) and _LIMIT.search(text) is not None


def unavailable_wording(text: str | None) -> bool:
    """True when ``text`` says the provider could not be reached or would not serve: a limit, a timeout, the
    network, the login, the bill, or the CLI itself. A request the provider rejected for its content is not that."""
    return bool(text) and _UNAVAILABLE.search(text) is not None


_VOLATILE = [
    (re.compile(r"\breq_[a-z0-9]+"), "<id>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"), "<id>"),
    (re.compile(r"\b[0-9a-f]{16,}\b"), "<id>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:z|[+-]\d{2}:?\d{2})?"), "<time>"),
    (re.compile(r"\s+"), " "),
]


def normalize_error(text: str | None) -> str:
    """An error text without what differs between two occurrences of one failure: request ids, times, spacing."""
    out = (text or "").lower()
    for pattern, repl in _VOLATILE:
        out = pattern.sub(repl, out)
    return out.strip()


# ---------------------------------------------------------------------------
# The run folder
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RunEnd:
    """How one run ended, read from its folder. Counts are None when the folder has no trace."""
    status: str | None = None                   # state.status: running | done | failed (None: no readable state)
    stopped: str | None = None                  # state.stopped: finish, audit_pass, budget, error, crash, spend_cap, ...
    error: str | None = None                    # state.error
    role: str | None = None                     # where it ended: the role a validation error names, else the role
    #                                             of the last model call that returned (a failed call leaves no record)
    calls: int | None = None                    # model calls that returned a reply
    calls_cached: int | None = None             # ... served from the response cache
    calls_cached_cross_run: int | None = None   # ... whose cache entry another, earlier process wrote
    calls_fresh: int | None = None              # ... that the provider answered in this run with a model reply:
    #                                             not served from the cache, and not one of ``limit_reply_keys``
    retries: int | None = None                  # transient provider errors that llm.py retried
    limit_replies: bool = False                 # provider limit messages were among the failing role's replies: the
    #                                             last ones of a validation failure, any kept one of another error
    limit_reply_keys: tuple[str, ...] = ()      # the trace's cache keys (prefixes) of those limit messages


_VALIDATION = re.compile(rf"^{LLMValidationError.__name__}: (?P<role>.+?): no valid reply after (?P<n>\d+) attempts",
                         re.S)


def _read_state(run_dir: Path) -> dict | None:
    try:
        state = json.loads((run_dir / "state.json").read_text())
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def _read_trace(run_dir: Path) -> list[dict] | None:
    """The trace records; a line cut short by a killed process is skipped."""
    path = run_dir / "trace.jsonl"
    if not path.is_file():
        return None
    out = []
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out


def read_run_end(run_dir: str | Path | None) -> RunEnd | None:
    """What state.json and trace.jsonl say about how the run ended; None when there is no such folder.

    A cached call counts as replayed from another process when its cache key appears in this trace for the first
    time: this process never asked the provider for it. A cached call whose key the trace already holds repeats
    one of the run's own calls (a within-run replay, part of the systems' behaviour).
    """
    if run_dir is None or not Path(run_dir).is_dir():
        return None
    run_dir = Path(run_dir)
    state = _read_state(run_dir) or {}
    error = state.get("error")
    trace = _read_trace(run_dir)
    if trace is None:
        return RunEnd(status=state.get("status"), stopped=state.get("stopped"), error=error)
    calls = cached = cross = retries = 0
    seen: set = set()
    last_role = None
    replies: dict[str, deque] = defaultdict(lambda: deque(maxlen=_KEEP_REPLIES))    # (output, cached, cache key)
    for rec in trace:
        kind = rec.get("kind")
        if kind == "llm_retry":
            retries += 1
        elif kind == "llm_call":
            calls += 1
            key = rec.get("cache_key")
            if rec.get("cached"):
                cached += 1
                cross += key is None or key not in seen
            seen.add(key)
            last_role = rec.get("role")
            replies[last_role].append((rec.get("output"), bool(rec.get("cached")), key))
    role, limits = last_role, []
    m = _VALIDATION.match(error or "")
    if m:
        role = m.group("role")
        final = list(replies.get(role, ()))[-int(m.group("n")):]
        limits = [reply for reply in final if _limit_message(reply[0])]
    elif error:     # another error ended the run (the client gave up after transient errors, a crash): a limit
        #             message among the failing role's replies is no model reply either, and must not be replayed
        limits = [reply for reply in replies.get(role, ()) if _limit_message(reply[0])]
    fresh = calls - cached - sum(not was_cached for _, was_cached, _ in limits)
    keys = tuple(sorted({key for _, _, key in limits if isinstance(key, str) and key}))
    return RunEnd(status=state.get("status"), stopped=state.get("stopped"), error=error, role=role, calls=calls,
                  calls_cached=cached, calls_cached_cross_run=cross, calls_fresh=fresh, retries=retries,
                  limit_replies=bool(limits), limit_reply_keys=keys)


def _limit_message(output: object) -> bool:
    """True when a reply in the trace is a provider's limit message and not a model's reply about the task: text
    that was not JSON, short, with limit wording."""
    return isinstance(output, str) and len(output) <= _REPLY_CHARS and limit_wording(output)


def attempt_facts(end: RunEnd | None) -> dict:
    """The fields of an attempt record that come from the run folder (``attempts.jsonl``)."""
    end = end or RunEnd()
    return {"stopped": end.stopped, "error": end.error[:ERROR_CHARS] if end.error else None, "end_role": end.role,
            "calls": end.calls, "calls_cached": end.calls_cached,
            "calls_cached_cross_run": end.calls_cached_cross_run, "calls_fresh": end.calls_fresh,
            "retries": end.retries, "limit_replies": end.limit_replies}


_RUN_STAMP = "%Y%m%d-%H%M%S"


def _run_folder_pattern(system: str, task_id: str, run_index: int) -> re.Pattern:
    """Run folder names of one cell, as ``orchestrator.new_run_id`` builds them."""
    return re.compile(rf"^(\d{{8}}-\d{{6}})-{re.escape(system)}-{re.escape(task_id)}-r{run_index}-[0-9a-f]{{4}}$")


def run_folders(runs: str | Path, system: str, task_id: str, run_index: int) -> set[str]:
    """Names of the run folders that exist for one system, task and run index."""
    runs = Path(runs)
    if not runs.is_dir():
        return set()
    pattern = _run_folder_pattern(system, task_id, run_index)
    return {p.name for p in runs.iterdir() if pattern.match(p.name) and p.is_dir()}


def find_run_dir(runs: str | Path, system: str, task_id: str, run_index: int, started: datetime, ended: datetime,
                 known: Iterable[str] = ()) -> Path | None:
    """The run folder that a process made for this cell between ``started`` and ``ended``.

    A run that dies before it is scored does not report its run id, so the folder is found by name and time.
    ``known`` holds the folders that existed before the process started. When two unscored candidates remain
    (another label of the same system ran the same task at the same time), the answer is None: no guessing.
    """
    pattern = _run_folder_pattern(system, task_id, run_index)
    first, known, found = started.replace(microsecond=0), set(known), []
    for name in sorted(run_folders(runs, system, task_id, run_index) - known):
        try:
            stamp = datetime.strptime(pattern.match(name).group(1), _RUN_STAMP)
        except ValueError:
            continue
        if first <= stamp <= ended:
            found.append(Path(runs) / name)
    if len(found) > 1:      # a run that wrote score.json was scored by its own process: it is not the one we look for
        found = [p for p in found if not (p / "score.json").exists()]
    return found[0] if len(found) == 1 else None


# ---------------------------------------------------------------------------
# Classes
# ---------------------------------------------------------------------------

def _family(base: type) -> set[str]:
    return {name for name, obj in vars(builtins).items() if isinstance(obj, type) and issubclass(obj, base)}


# OS, connection and memory errors: the built-in OSError family (which holds the connection, pipe, timeout,
# file and permission errors), MemoryError, and by name the errors of the transports under a run (ssl, sockets,
# httpx, anyio streams, the MCP connection).
_ENV_TYPES = _family(OSError) | {"MemoryError"}
_ENV_NAME = re.compile(r"Timeout|TimedOut|Connect|Network|Transport|Protocol|Proxy|SSL|Socket|Pipe|ClosedResource"
                       r"|BrokenResource|BusyResource|EndOfStream|IncompleteRead|ReadError|WriteError|McpError"
                       r"|Cancelled")
_ENV_MESSAGE = re.compile(r"can't start new thread|cannot allocate memory|out of memory|too many open files", re.I)
_ERROR_TYPE = re.compile(r"^\s*(?:[A-Za-z_]\w*\.)*([A-Za-z_]\w*)\s*(?::|$)")
# The errors that a provider's SDK raises for a reply it could not give: google.genai's APIError family and its
# unknown-response error, and httpx's status error. Told by name, so that a crash whose log is gone still counts as
# the provider's. Any other crash is the provider's only when it was raised inside the model call.
PROVIDER_ERROR_TYPES = frozenset({"APIError", "ClientError", "ServerError", "UnknownApiResponseError",
                                  "HTTPStatusError"})
_BACKEND_FRAME = re.compile(rf'llm\.py", line \d+, in (?:\w+\.)*{LLMClient._backend_call.__name__}\b')
_TRACEBACK = "Traceback (most recent call last):"


def _error_type(error: str) -> str:
    """The exception's name at the start of ``error`` (``"KeyError: 'x'"`` -> ``KeyError``); "" when there is none."""
    m = _ERROR_TYPE.match(error)
    return m.group(1) if m else ""


def _environment_error(error: str) -> bool:
    """True for an OS, connection or memory error, told by the exception's name at the start of ``error``."""
    name = _error_type(error)
    return name in _ENV_TYPES or bool(_ENV_NAME.search(name)) or bool(_ENV_MESSAGE.search(error))


def _provider_error(error: str) -> bool:
    """True when the exception at the start of ``error`` is one that a provider's SDK raises (``PROVIDER_ERROR_TYPES``).
    The message is not looked at: an error of the system may name 429, 503 or a limit as well."""
    return _error_type(error) in PROVIDER_ERROR_TYPES


def _raised_in_model_call(log_text: str) -> bool:
    """True when the last traceback of the log passes through llm.py's backend call: the provider side raised."""
    return bool(_BACKEND_FRAME.search(log_text.rsplit(_TRACEBACK, 1)[-1])) if _TRACEBACK in log_text else False


def _ending(row: Mapping | None, end: RunEnd | None, log_text: str) -> str:
    """How the run itself ended, whether or not it was scored afterwards."""
    known = end is not None and end.status is not None
    stopped = end.stopped if known else (row or {}).get("stopped")
    error = (end.error if known else (row or {}).get("run_error")) or ""
    if stopped == "spend_cap" or SpendCapReached.__name__ in log_text:
        return "spend_cap"
    if row is None and (not known or end.status == "running"):
        return "none"                       # no checkpoint to read, or the process was killed mid-run
    if stopped == "budget":
        return "budget"
    if stopped == "error":                  # an LLMError; only a validation failure is the system's own
        if error.startswith(LLMValidationError.__name__ + ":") and not (known and end.limit_replies):
            return "validation"
        return "provider"
    if stopped == "crash":                  # not an LLMError: the provider's only when it came from the model call
        if _environment_error(error):
            return "environment"
        return "provider" if _raised_in_model_call(log_text) or _provider_error(error) else "crash"
    return "normal"


_SCORED = {"normal": "complete", "budget": "budget", "validation": "system_error", "provider": "infra",
           "spend_cap": "infra", "environment": "infra", "crash": "system_error"}
_NOT_SCORED = {"normal": "unscored", "budget": "unscored", "validation": "unscored", "provider": "infra",
               "spend_cap": "infra", "environment": "infra_missing", "crash": "crash_system",
               "none": "infra_missing"}


def classify(row: Mapping | None, end: RunEnd | None, log_text: str = "") -> str:
    """``classify_attempt`` for a caller that has already read the run folder."""
    ending = _ending(row, end, log_text or "")
    return (_SCORED if row is not None else _NOT_SCORED)[ending]


def classify_attempt(row: Mapping | None, run_dir: str | Path | None, log_text: str = "") -> str:
    """The class of one attempt (see the module docstring).

    ``row`` is the score the run wrote, or None when it wrote none. ``run_dir`` is its run folder, or None when
    it is unknown. ``log_text`` is what the process printed. A scored run whose folder is gone is classified from
    the row's ``stopped`` (and ``run_error`` when the row has it); if that cannot tell a validation failure from an
    outage, the attempt is ``infra`` and the rerun settles it.
    """
    return classify(row, read_run_end(run_dir), log_text)


# ---------------------------------------------------------------------------
# Reruns
# ---------------------------------------------------------------------------

def _cell(rec: Mapping) -> tuple:
    return (rec.get("label"), rec.get("task_id"), rec.get("run_index", 0))


def _left_saved_state(rec: Mapping) -> bool:
    """True when an attempt's run saved how it ended (``stopped``), whether or not it was scored. A killed run, or
    one that never started, saved nothing to compare; nor does a run stopped by the keyboard or by the spend cap say
    anything about its own request."""
    return rec.get("stopped") not in (None, "spend_cap") and not rec.get("interrupted")


def same_failure(previous: Mapping | None, current: Mapping) -> bool:
    """True when two attempt records show one failure twice: both infrastructure failures (``RERUN``) that left a
    saved state, scored or not, ended at the same role with the same message, and neither the message nor the
    replies say that the provider was unavailable.

    A crash never has a score row (the orchestrator saves the state, then raises again), so a saved state is what
    is asked for (analysis plan §9: infrastructure failures that left a saved state).

    The role is that of the last model call that returned (``end_role``; plan §9: "the last model call that returned
    had the same role in both"). An attempt in which no model call returned has no such role, so it is never the same
    failure as another: two provider errors at a cell's first call say nothing about the cell's request.

    The condition on the provider matters. While a usage limit or an outage lasts, every rerun fails at the same call
    with the same words; that says nothing about the system and must stay a rerun, not become a failure. A limit
    message that came back as a reply leaves a validation error whose words do not mention a limit, so the
    record's ``limit_replies`` is looked at too.
    """
    if not previous or previous.get("class") not in RERUN or current.get("class") not in RERUN:
        return False
    if not (_left_saved_state(previous) and _left_saved_state(current)):
        return False
    if previous.get("limit_replies") or current.get("limit_replies"):
        return False
    a, b = normalize_error(previous.get("error")), normalize_error(current.get("error"))
    if not a or a != b or unavailable_wording(a):
        return False
    role = previous.get("end_role")
    return role is not None and role == current.get("end_role")


def _ended(rec: Mapping) -> datetime | None:
    try:
        return datetime.fromisoformat(rec["started"]) + timedelta(seconds=float(rec.get("seconds") or 0.0))
    except (KeyError, TypeError, ValueError):
        return None


def provider_answered_since(attempts: Iterable[Mapping], moment: datetime, cell: tuple) -> bool:
    """True when an attempt of another cell that started after ``moment`` got a fresh (uncached) model reply."""
    for rec in attempt_records(attempts):
        if _cell(rec) == tuple(cell):
            continue
        try:
            began = datetime.fromisoformat(rec["started"])
        except (KeyError, TypeError, ValueError):
            continue
        if began > moment and fresh_replies(rec) > 0:
            return True
    return False


def repeated_system_failure(attempts: Iterable[Mapping], current: Mapping) -> bool:
    """True when ``current`` repeats the failure of the same cell's previous attempt and the provider is known to
    have worked in between. Such an attempt is a failure of the system: the error belongs to this cell's request
    (for example a prompt the provider rejects every time), and it is not rerun again. With a score row it is a
    ``system_error``; without one (a crash) it is ``crash_system``.

    ``attempts`` are the batch's earlier attempt records in file order. Without another cell's fresh reply after
    the previous attempt ended, nothing separates a failure of the system from an outage that is still on, and
    the attempt stays ``infra``.
    """
    attempts = attempt_records(attempts)
    mine = [r for r in attempts if _cell(r) == _cell(current)]
    previous = mine[-1] if mine else None
    if not same_failure(previous, current):
        return False
    moment = _ended(previous)
    return moment is not None and provider_answered_since(attempts, moment, _cell(current))


def fresh_replies(rec: Mapping) -> int:
    """How many model calls of an attempt record the provider answered with a model reply during that attempt:
    not replayed from the response cache, and not a limit message (``calls_fresh``; a record without that field
    has ``calls`` and ``calls_cached``). 0 when the record has no counts (no trace was found)."""
    fresh, calls = rec.get("calls_fresh"), rec.get("calls")
    if not isinstance(fresh, int):
        fresh = calls - (rec.get("calls_cached") or 0) if isinstance(calls, int) else 0
    return max(fresh, 0)


def counted(rec: Mapping) -> bool:
    """True when an attempt uses up one of its cell's ``MAX_ATTEMPTS``: the keyboard did not end it and the
    provider answered at least one of its model calls.

    An attempt made while the provider is down gets no reply, and a rerun during an outage only replays its
    cache. Neither says anything about the cell, so neither is held against it (analysis plan §9). What the
    runner decided when it recorded the attempt (``counted`` in the record) stands.
    """
    if isinstance(rec.get("counted"), bool):
        return rec["counted"]
    return not rec.get("interrupted") and fresh_replies(rec) > 0


def attempts_left(attempts: Iterable[Mapping]) -> int:
    """How many more attempts a cell may get, given its attempts that the keyboard did not interrupt."""
    attempts = list(attempts)
    return max(min(MAX_ATTEMPTS - sum(counted(a) for a in attempts), MAX_TOTAL_ATTEMPTS - len(attempts)), 0)


def cell_state(scored: bool, attempts: list[Mapping]) -> str:
    """Where a cell stands: ``scored``, ``new``, ``rerun``, ``crash_system``, ``unscored`` or ``exhausted``.

    ``attempts`` are the cell's attempts that the keyboard did not interrupt. ``scored``: it has a score row.
    ``new``: never attempted. ``rerun``: its last attempt may be run again. ``crash_system`` / ``unscored``: its
    last attempt has that class and is never rerun. ``exhausted``: none of its attempts was kept and it has none
    left (``attempts_left``): an unresolved infrastructure failure.
    """
    if scored:
        return "scored"
    if not attempts:
        return "new"
    last = attempts[-1].get("class")
    if last in NEVER_RERUN:
        return last
    return "rerun" if attempts_left(attempts) else "exhausted"


# ---------------------------------------------------------------------------
# The attempt log as a whole
# ---------------------------------------------------------------------------

def is_attempt(rec: object) -> bool:
    """True for an attempt record: a JSON object without ``kind``. A record with ``kind`` is a note in the log (the
    lock of the confirmatory data, ``eval/lock.py``) and is no attempt of any cell."""
    return isinstance(rec, Mapping) and NOTE_KEY not in rec


def attempt_records(records: Iterable[object]) -> list[dict]:
    """The attempt records among the records of an attempt log, in order (``is_attempt``)."""
    return [r for r in records if is_attempt(r)]


def record_cell(rec: Mapping) -> tuple:
    """The cell of a score row or an attempt record: (label, task, run index). Rows from before labels existed fall
    back to the system."""
    return (rec.get("label") or rec.get("system"), rec.get("task_id"), rec.get("run_index", 0))


def grid_states(cells: Iterable[tuple], scored: Iterable[tuple], attempts: Iterable[object]) -> dict[tuple, str]:
    """Where every cell of a grid stands: ``cell_state`` of its attempts that the keyboard did not interrupt, and
    ``rerun`` for a cell whose only attempts the keyboard ended (they are not held against it).

    ``scored`` are the cells with a score row; ``attempts`` the batch's attempt log (notes are skipped). This is the
    rule the batch runner plans by (``experiments/evaluate.py``, ``plan_jobs``) and the rule the lock reads; the
    settled states are ``SETTLED_STATES``.
    """
    scored = set(scored)
    by_cell: dict[tuple, list[dict]] = defaultdict(list)
    for rec in attempt_records(attempts):
        by_cell[record_cell(rec)].append(rec)
    out = {}
    for c in cells:
        mine = by_cell.get(c, [])
        state = cell_state(c in scored, [r for r in mine if not r.get("interrupted")])
        out[c] = "rerun" if state == "new" and mine else state
    return out
