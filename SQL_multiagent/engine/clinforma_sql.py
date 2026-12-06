"""Shared SCARE v0.7.4 primitives; active orchestration lives in workflow.py."""


from __future__ import annotations


import csv


import hashlib


import importlib.util


import json


import math


import os


import random


import re


import sqlite3


import time


from collections import Counter, defaultdict


from dataclasses import asdict, dataclass, field


from decimal import Decimal


from pathlib import Path


from typing import Any, Callable, Optional


class BudgetExceeded(RuntimeError):
    pass


class OutputTruncated(ValueError):
    pass


@dataclass
class Settings:
    project: str = "YOUR_GCP_PROJECT"
    model: str = "gemini-3-flash-preview"
    location: str = "global"
    thinking: str = "high"
    temperature: float = 1.0
    max_calls: int = 16
    max_output_tokens_per_call: int = 8192
    max_generated_tokens: int = 65536  # candidate + thinking tokens per method/sample
    max_tools: int = 6               # agent-requested retrieval/validation only; controlled checks separate
    max_pubmed_searches: int = 2
    max_repairs: int = 2
    max_initial_specialists: int = 3
    max_extra_specialists: int = 2
    max_bytes_per_query: int = 5 * 1024**3
    max_bytes_per_sample: int = 20 * 1024**3
    timeout_seconds: int = 180
    max_result_rows: int = 10000
    max_schema_chars: int = 180000
    max_prompt_chars: int = 350000
    seed: int = 42
    b0_official_clinsql_prompt: bool = True
    max_batch_tasks: int = 100
    planning_thinking: str = "low"
    review_thinking: str = "low"
    max_tool_rounds_per_stage: int = 2
    max_format_retries_per_stage: int = 1
    max_truncation_retries_per_stage: int = 1

    def __post_init__(self):
        for key in ("max_calls", "max_output_tokens_per_call", "max_generated_tokens", "max_tools",
                    "max_bytes_per_query", "max_bytes_per_sample", "timeout_seconds", "max_result_rows", "max_batch_tasks"):
            if getattr(self, key) <= 0:
                raise ValueError(f"{key} must be positive")
        if self.max_pubmed_searches < 0:
            raise ValueError("max_pubmed_searches cannot be negative")
        if self.max_repairs < 0:
            raise ValueError("max_repairs cannot be negative")
        for key in ("max_tool_rounds_per_stage", "max_format_retries_per_stage", "max_truncation_retries_per_stage"):
            if getattr(self,key) < 0:
                raise ValueError(f"{key} cannot be negative")


@dataclass(frozen=True)
class Task:
    id: str
    question: str
    dataset: str
    split: str
    db_id: str
    dialect: str
    task_type: str = "generation"
    candidate_sql: Optional[str] = None
    domain: str = ""
    difficulty: str = ""
    source_path: str = ""

    def public(self):
        # Deliberate allowlist. Neither paths nor labels/rubrics go to agents.
        return {k: getattr(self, k) for k in
                ("question", "dialect", "task_type", "candidate_sql")}


@dataclass
class Reference:
    sql: Optional[str] = None
    answerability: Optional[str] = None
    result_csv: Optional[str] = None
    sql_rubric: Optional[str] = None
    results_rubric: Optional[str] = None
    extra: dict = field(default_factory=dict)


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def load_scare(path, split="test", dialect="sqlite"):
    """Native SCARE correction-data/*.json, verified upstream fields.
    Inputs: question + pred_sql ONLY. gt_sql, sampled_category, gt_exe,
    pred_exe and exec_acc are never sent to agents. The supplied pred_exe is
    intentionally not reused; candidates are validated on your configured DB.
    """
    rows = json.loads(Path(path).read_text())
    if not isinstance(rows, list):
        raise ValueError("Use SCARE correction-data/*_test_set_correction_data.json")
    tasks, refs = [], {}
    for i, row in enumerate(rows):
        required = {"question", "pred_sql", "gt_sql", "sampled_category", "db_id", "id"}
        if not required <= row.keys():
            raise ValueError(f"Missing native SCARE fields: {required - row.keys()}")
        candidate_category = str(row["sampled_category"]).lower()
        mapping = {"answerable_correct": "answerable", "answerable_incorrect": "answerable",
                   "ambiguous": "ambiguous", "unanswerable": "unanswerable"}
        if candidate_category not in mapping:
            raise ValueError(f"Unknown sampled_category {candidate_category!r}; inspect labels rather than guessing")
        category = mapping[candidate_category]
        # Candidate-level identifier; all variants of a question must stay in the same split.
        uid = f"scare/{split}/{row['db_id']}/{row['id']}/{row.get('generator_name','unknown')}/{i}"
        candidate = row["pred_sql"]
        if not isinstance(candidate, str):
            raise ValueError("SCARE pred_sql must be a string")
        tasks.append(Task(uid, row["question"], "scare", split, "scare_" + row["db_id"], dialect,
                          task_type="correction", candidate_sql=candidate))
        gold = row["gt_sql"]
        if gold is None or str(gold).strip().lower() == "null":
            gold = None
        refs[uid] = Reference(sql=gold, answerability=category,
                              extra={"source_question_id": row["id"], "generator_name": row.get("generator_name"),
                                     "candidate_category": candidate_category})
    return tasks, refs


def clean_sql(text):
    fences = re.findall(r"```(?:sql|bigquery|postgresql|sqlite)?\s*\n(.*?)```", text, re.S | re.I)
    if fences:
        return fences[-1].strip()
    return text.strip()


def readonly_sql(sql, dialect):
    """Fail closed on scripts, DDL/DML, external table functions and non-query ASTs."""
    import sqlglot
    from sqlglot import exp
    statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise ValueError("Only one SELECT/WITH query is allowed.")
    tree = statements[0]
    forbidden = ("Insert", "Update", "Delete", "Create", "Drop", "Alter", "Command",
                 "Merge", "Copy", "Transaction", "Into", "Lock", "Grant", "Revoke")
    for name in forbidden:
        cls = getattr(exp, name, None)
        if cls and tree.find(cls):
            raise ValueError(f"Disallowed SQL construct: {name}")
    if re.search(r"\b(EXTERNAL_QUERY|EXTERNAL_OBJECT_TRANSFORM|EXPORT|LOAD_EXTENSION|READFILE|WRITEFILE|PG_SLEEP)\s*\(", sql, re.I):
        raise ValueError("External/file/side-effect functions are not allowed.")
    return tree


@dataclass
class QueryResult:
    status: str
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    row_count: Optional[int] = None
    truncated: bool = False
    error: Optional[str] = None
    bytes_processed: int = 0
    bytes_billed: int = 0
    job_id: Optional[str] = None
    cache_hit: Optional[bool] = None

    def feedback(self):
        # Agents get structural feedback, not patient rows or expected answers.
        return {k: v for k, v in asdict(self).items() if k != "rows"}


class SQLiteBackend:
    dialect = "sqlite"

    def __init__(self, path):
        self.path = Path(path).expanduser().resolve()
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.identity = "sqlite:" + digest({"path": str(self.path), "size": self.path.stat().st_size,
                                             "mtime_ns": self.path.stat().st_mtime_ns})
        self.schema = self._schema()

    def _connect(self, settings=None):
        con = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        con.execute("PRAGMA query_only=ON")
        if settings:
            deadline = time.monotonic() + settings.timeout_seconds
            con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        return con

    def _schema(self):
        with self._connect() as con:
            return "\n".join(r[0] for r in con.execute(
                "SELECT sql FROM sqlite_master WHERE type IN ('table','view') AND sql IS NOT NULL ORDER BY name"))

    def validate(self, sql, cfg, byte_limit=None):
        readonly_sql(sql, self.dialect)
        with self._connect(cfg) as con:
            con.execute("EXPLAIN QUERY PLAN " + sql).fetchall()
        return QueryResult("validated")

    def dictionary_query(self, term, dictionary="procedures"):
        if dictionary == "medications":
            with self._connect() as con:
                columns = {r[1] for r in con.execute('PRAGMA table_info("prescriptions")')}
            if "drug" not in columns:
                return None
            escaped = term.replace("'", "''").replace("%", "").replace("_", " ")
            return ("SELECT drug,COUNT(*) AS record_count FROM prescriptions "
                    f"WHERE LOWER(drug) LIKE '%{escaped}%' GROUP BY drug ORDER BY record_count DESC,drug LIMIT 30")
        table = {"procedures": "d_icd_procedures", "diagnoses": "d_icd_diagnoses"}.get(dictionary)
        if not table:
            raise ValueError("dictionary must be procedures, diagnoses or medications")
        with self._connect() as con:
            columns = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
        if not {"icd_code", "long_title"} <= columns:
            return None
        fields = "icd_code,long_title" + (",icd_version" if "icd_version" in columns else "")
        escaped = term.replace("'", "''").replace("%", "").replace("_", " ")
        return f'SELECT {fields} FROM "{table}" WHERE LOWER(long_title) LIKE \'%{escaped}%\' LIMIT 30'

    def execute(self, sql, cfg, byte_limit=None):
        readonly_sql(sql, self.dialect)
        with self._connect(cfg) as con:
            cur = con.execute(sql)
            columns = [c[0] for c in cur.description]
            rows = cur.fetchmany(cfg.max_result_rows + 1)
        truncated = len(rows) > cfg.max_result_rows
        return QueryResult("executed", columns, [list(r) for r in rows[:cfg.max_result_rows]],
                           None if truncated else len(rows), truncated)


@dataclass
class Meter:
    calls: int = 0
    tools: int = 0
    controlled_checks: int = 0
    database_executions: int = 0
    input_tokens: int = 0
    candidate_tokens: int = 0
    thinking_tokens: int = 0
    generated_charged: int = 0
    bytes_reserved: int = 0
    bytes_billed: int = 0
    executions_with_unknown_billing: int = 0


class GeminiModel:
    def __init__(self, settings):
        from google import genai
        from google.genai import types
        self.cfg = settings
        self.client = genai.Client(vertexai=True, project=settings.project, location=settings.location,
            http_options=types.HttpOptions(timeout=settings.timeout_seconds * 1000,
                                           retry_options=types.HttpRetryOptions(attempts=1)))

    def generate(self, prompt, max_tokens, structured):
        from google.genai import types
        schema = structured.get("schema") if isinstance(structured, dict) else None
        thinking = structured.get("thinking", self.cfg.thinking) if isinstance(structured, dict) else self.cfg.thinking
        cfg = types.GenerateContentConfig(
            temperature=self.cfg.temperature, max_output_tokens=max_tokens,
            seed=self.cfg.seed, thinking_config=types.ThinkingConfig(thinking_level=thinking),
            response_mime_type="application/json" if structured else "text/plain",
            response_json_schema=schema)
        result = self.client.models.generate_content(model=self.cfg.model, contents=prompt, config=cfg)
        candidates = getattr(result, "candidates", None) or []
        finish = getattr(candidates[0], "finish_reason", None) if candidates else None
        self.last_finish_reason = str(getattr(finish, "value", finish) or "UNKNOWN")
        self.last_thinking = thinking
        meta = result.usage_metadata
        usage = {"input_tokens": int(getattr(meta, "prompt_token_count", 0) or 0),
                 "candidate_tokens": int(getattr(meta, "candidates_token_count", 0) or 0),
                 "thinking_tokens": int(getattr(meta, "thoughts_token_count", 0) or 0)}
        return result.text or "", usage


def parse_object(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    obj = json.loads(text)
    # Compatibility for already archived singleton-array replies. Ambiguous multi-item
    # arrays are still rejected; new provider schemas require an object.
    if isinstance(obj, list) and len(obj) == 1 and isinstance(obj[0], dict):
        obj = obj[0]
    if not isinstance(obj, dict):
        raise ValueError("Agent output must be a JSON object")
    return obj


def validate_answer(obj):
    if obj.get("status") not in ("answerable", "ambiguous", "unanswerable"):
        raise ValueError("Missing/invalid answerability status")
    if obj["status"] == "answerable":
        if not isinstance(obj.get("sql"), str) or not obj["sql"].strip():
            raise ValueError("Answerable response must contain SQL")
        obj["sql"] = clean_sql(obj["sql"])
    elif obj.get("sql") not in (None, ""):
        raise ValueError("An abstention must not include SQL")
    return obj


def _cell_equal(a, b, rtol=1e-6, atol=1e-8):
    if a is None or b is None:
        return a is None and b is None
    try:
        if isinstance(a, (bool, int, float, Decimal)) and isinstance(b, (bool, int, float, Decimal)):
            return math.isclose(float(a), float(b), rel_tol=rtol, abs_tol=atol)
    except (ValueError, OverflowError):
        pass
    return str(a) == str(b)


def result_match(pred, gold, ordered=False):
    """Diagnostic row-multiset comparison; column POSITION retained, aliases ignored.
    Does not implement SM3's column permutation or any benchmark's official scorer.
    Truncation/errors => unknown, not false. Approximate quantile differences are not silently forgiven.
    """
    if pred.status != "executed" or gold.status != "executed" or pred.truncated or gold.truncated:
        return None
    if len(pred.columns) != len(gold.columns) or len(pred.rows) != len(gold.rows):
        return False
    def eq(x, y):
        return len(x) == len(y) and all(_cell_equal(a, b) for a, b in zip(x, y))
    if ordered:
        return all(eq(x, y) for x, y in zip(pred.rows, gold.rows))
    # Usually scalar/small aggregate results. Avoid quadratic blowups for large results.
    if len(pred.rows) > 1000:
        return Counter(tuple(map(str, r)) for r in pred.rows) == Counter(tuple(map(str, r)) for r in gold.rows)
    remaining = list(gold.rows)
    for row in pred.rows:
        hit = next((i for i, candidate in enumerate(remaining) if eq(row, candidate)), None)
        if hit is None:
            return False
        remaining.pop(hit)
    return True
