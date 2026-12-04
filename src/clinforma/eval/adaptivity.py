"""When the adaptive graph helps: a descriptive analysis of one batch (the proposal's research question).

The proposal asks whether selectively involving the relevant specialty agents makes the translation more correct
and more efficient, and names three adaptive aspects: which specialists participate, what information they
exchange, and when audit feedback requires further consultation.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

import yaml

from clinforma.eval.check_task import TaskFolder
from clinforma.spec import default_owner, is_valid_key, parse_key

# ---------------------------------------------------------------------------
# Which specialists a task needs (section a)
# ---------------------------------------------------------------------------

FAMILY_MARKS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("critical_care", ("ICU_ADMISSION", "ICU_DISCHARGE", "PROCEDURE//START", "PROCEDURE//END", "INFUSION//")),
    ("lab", ("LAB//", "ICU_CHART//", "Blood Pressure", "Weight (Lbs", "BMI (kg", "Height (Inches")),
    ("pharmacy", ("MEDICATION//",)),
)
"""The code families each profile's notes name (``prompts/profiles/*.md``): a code pattern that contains one of the
marks (after its backslashes are dropped) is of that profile's domain."""

CREATININE = "50912"
"""Serum creatinine, ``LAB//RESULT//50912//mg/dL``: the nephrology profile names it, so a lab code with this item id
is of the nephrology domain too."""

ICD_CODES: dict[tuple[str, str], dict[str, tuple[str, ...]]] = {
    ("DIAGNOSIS", "10CM"): {
        "cardiology": tuple(f"I{n:02d}" for n in range(53)),       # I00-I52: diseases of the heart, hypertension
        "critical_care": ("A40", "A41", "R652"),                    # sepsis, severe sepsis, septic shock
        "nephrology": ("N17", "N18", "N19", "Z992"),                # kidney failure, CKD, dialysis status
    },
    ("DIAGNOSIS", "9CM"): {
        "cardiology": tuple(str(n) for n in range(390, 430)),       # 390-429: the same, ICD-9
        "critical_care": ("038", "99591", "99592", "78552"),
        "nephrology": ("584", "585", "586", "V4511"),
    },
    ("PROCEDURE", "9CM"): {
        "cardiology": ("35", "36", "37"),                           # operations on the heart
        "critical_care": ("967",),                                  # invasive mechanical ventilation
        "nephrology": ("3995", "5498"),                             # hemodialysis, peritoneal dialysis
    },
    ("PROCEDURE", "10PCS"): {
        "cardiology": ("02",),                                      # heart and great vessels
        "critical_care": ("5A19",),                                 # respiratory ventilation
        "nephrology": ("5A1D",),                                    # urinary filtration (dialysis)
    },
}
"""The ICD codes of each profile's domain, by kind and version (MEDS writes them without dots). A code stem of a
pattern belongs to a profile when it and one of these codes start the same way (one is a prefix of the other)."""

STRUCTURAL = ("HOSPITAL_ADMISSION", "HOSPITAL_DISCHARGE", "MEDS_DEATH", "MEDS_BIRTH", "GENDER", "RACE", "INSURANCE",
              "LANGUAGE", "MARITAL_STATUS", "TRANSFER_TO", "ED_REGISTRATION", "ED_OUT")
"""Admission, discharge, death, birth and demographic codes: the planner's (it owns the fixed keys and the
non-clinical criteria), so they make no specialist relevant."""

_ICD_TAG = re.compile(r"(9CM|10CM|10PCS)//")
_NOT_LITERAL = re.compile(r"\[[^\]]*\]|\{[^}]*\}|\\.")       # character classes, repetition counts, escapes
_STEM = re.compile(r"[A-Z0-9]+")


def _icd_profiles(text: str) -> set[str]:
    """The profiles whose ICD codes one of the pattern's code stems starts like (``ICD_CODES``)."""
    kinds = [k for k in ("DIAGNOSIS", "PROCEDURE") if k in text] or ["DIAGNOSIS"]
    clean = _NOT_LITERAL.sub("", text)
    tags = list(_ICD_TAG.finditer(clean))
    out: set[str] = set()
    for i, tag in enumerate(tags):
        segment = clean[tag.end():tags[i + 1].start() if i + 1 < len(tags) else len(clean)]
        for stem in (s for s in _STEM.findall(segment) if len(s) >= 2):
            for kind in kinds:
                for profile, codes in ICD_CODES.get((kind, tag.group(1)), {}).items():
                    if any(stem.startswith(c) or c.startswith(stem) for c in codes):
                        out.add(profile)
    return out


def code_profiles(pattern: str) -> set[str] | None:
    """The specialists whose domain a predicate's code (an exact code or an ACES regex) is of: the code families of
    ``FAMILY_MARKS``, creatinine, and the ICD codes of ``ICD_CODES``. An empty set for the planner's codes
    (``STRUCTURAL``); None for a code that no rule covers (unmapped)."""
    text = str(pattern).replace("\\", "") if "\\" in str(pattern) else str(pattern)
    found = {profile for profile, marks in FAMILY_MARKS if any(m in text for m in marks)}
    if "LAB//" in text and CREATININE in text:
        found.add("nephrology")
    if _ICD_TAG.search(str(pattern)):
        found |= _icd_profiles(str(pattern))
    if found:
        return found
    return set() if any(s in text for s in STRUCTURAL) else None


def predicate_codes(config: dict) -> tuple[list[tuple[str, str]], list[str]]:
    """((predicate, code pattern) for every code of the config's predicates and patient demographics, the predicates
    with a value bound). A code is a string, ``{regex: ...}`` or ``{any: [...]}`` (ACES); derived predicates have
    none."""
    codes, bounded = [], []
    for section in ("predicates", "patient_demographics"):
        for name, pred in (config.get(section) or {}).items() if isinstance(config.get(section), dict) else ():
            if not isinstance(pred, dict):
                continue
            code = pred.get("code")
            if isinstance(code, str):
                codes.append((str(name), code))
            elif isinstance(code, dict) and isinstance(code.get("regex"), str):
                codes.append((str(name), code["regex"]))
            elif isinstance(code, dict) and isinstance(code.get("any"), list):
                codes += [(str(name), str(c)) for c in code["any"]]
            if pred.get("value_min") is not None or pred.get("value_max") is not None:
                bounded.append(str(name))
    return codes, bounded


def _threshold_owner() -> str:
    """Who the frozen key list gives a threshold to (``codes.<concept>.threshold``): the lab specialist."""
    return default_owner("codes.x.threshold")


def relevance(reference_yaml: str, hidden_keys: Iterable[str]) -> dict:
    """The specialists a task needs, by a fixed rule on the task's own files (section a):

    - every code of ``reference.yaml``'s predicates (and patient demographics) names the specialists of its domain
      (``code_profiles``): the codes are what a correct config has to get right, so the specialist whose profile
      covers them is the one whose knowledge the task needs;
    - a predicate with a value bound, and a ``codes.<concept>.threshold`` key of ``hidden_spec.yaml``, are
      thresholds, which the frozen key list gives to the lab specialist (``spec.default_owner``);
    - admission, discharge, death, birth and demographic codes are the planner's and make no specialist relevant;
      a code that no rule covers is listed in ``unmapped`` and makes none relevant either.

    Returns ``{"relevant": sorted profiles, "because": {profile: sorted reasons}, "unmapped": sorted codes}``, or
    ``{"relevant": None, "error": ...}`` when the reference cannot be read."""
    try:
        config = yaml.safe_load(reference_yaml)
    except yaml.YAMLError as e:
        return {"relevant": None, "because": {}, "unmapped": [], "error": f"reference.yaml: {type(e).__name__}"}
    if not isinstance(config, dict):
        return {"relevant": None, "because": {}, "unmapped": [], "error": "reference.yaml: not a mapping"}
    because: dict[str, set[str]] = {}
    unmapped: set[str] = set()
    codes, bounded = predicate_codes(config)
    for _, code in codes:
        profiles = code_profiles(code)
        if profiles is None:
            unmapped.add(code)
        for p in profiles or ():
            because.setdefault(p, set()).add(code)
    lab = _threshold_owner()
    for name in bounded:
        because.setdefault(lab, set()).add(f"a value bound (predicate {name})")
    for key in hidden_keys:
        if is_valid_key(key) and parse_key(key)[0] == "codes.threshold":
            because.setdefault(lab, set()).add(key)
    return {"relevant": sorted(because), "because": {p: sorted(v) for p, v in sorted(because.items())},
            "unmapped": sorted(unmapped)}


def task_relevance(task: TaskFolder) -> dict:
    """``relevance`` of a task folder: its ``reference.yaml`` and the keys of its ``hidden_spec.yaml``."""
    return relevance(task.reference_yaml, task.hidden_spec.fields)
