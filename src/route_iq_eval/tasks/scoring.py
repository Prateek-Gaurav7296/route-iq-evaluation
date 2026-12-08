from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from route_iq_eval.contracts.enums import TaskCategory
from route_iq_eval.contracts.models import EvalCase

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)
_WORD_RE = re.compile(r"[a-z0-9]+")


def score_case(case: EvalCase, output: str | None) -> tuple[float, dict[str, float], dict]:
    if not output or not output.strip():
        return 0.0, {"empty": 1.0}, {"error": "empty_output"}
    dispatch = {
        TaskCategory.CREATIVE_WRITING: _score_creative,
        TaskCategory.SUMMARISATION: _score_summarisation,
        TaskCategory.CODING: _score_coding,
        TaskCategory.EXTRACTION: _score_extraction,
        TaskCategory.DOC_QA: _score_doc_qa,
    }
    return dispatch[case.task_category](case, output)


def _norm(text: str) -> str:
    return " ".join(_WORD_RE.findall(text.lower()))


def _contains(haystack: str, needle: str) -> bool:
    normalised_needle = _norm(needle)
    if not normalised_needle:
        return needle in haystack
    return normalised_needle in _norm(haystack)


def _matches_any(haystack: str, spec: str | list | None) -> bool:
    if spec is None:
        return False
    options = spec if isinstance(spec, list) else [spec]
    return any(_contains(haystack, str(option)) for option in options)


def _score_creative(case: EvalCase, output: str) -> tuple[float, dict[str, float], dict]:
    expected = case.expected
    must = expected.get("must_include") or []
    forbidden = expected.get("forbidden") or []
    min_words = int(expected.get("min_words") or 0)
    max_words = int(expected.get("max_words") or 10_000)
    words = output.split()
    hits = sum(1 for item in must if _matches_any(output, item))
    coverage = hits / len(must) if must else 1.0
    banned_hits = sum(1 for item in forbidden if _matches_any(output, item))
    forbidden_score = 0.0 if banned_hits else 1.0
    length_ok = 1.0 if min_words <= len(words) <= max_words else 0.0
    tokens = _WORD_RE.findall(output.lower())
    uniq = len(set(tokens)) / max(len(tokens), 1)
    repetition = min(uniq / 0.45, 1.0) if tokens else 0.0
    score = 0.45 * coverage + 0.25 * forbidden_score + 0.15 * length_ok + 0.15 * repetition
    metrics = {
        "constraint_coverage": coverage,
        "forbidden_ok": forbidden_score,
        "length_ok": length_ok,
        "lexical_diversity": repetition,
    }
    return score, metrics, {"word_count": len(words)}


def _score_summarisation(case: EvalCase, output: str) -> tuple[float, dict[str, float], dict]:
    points = case.expected.get("key_points") or []
    max_words = int(case.input.get("max_words") or case.expected.get("max_words") or 80)
    hits = sum(1 for point in points if _matches_any(output, point))
    coverage = hits / len(points) if points else 0.0
    words = output.split()
    completeness = 1.0 if words else 0.0
    length_penalty = 1.0 if len(words) <= max_words else max(0.0, 1.0 - (len(words) - max_words) / max_words)
    invented = case.expected.get("must_not_claim") or []
    fidelity = 0.0 if any(_matches_any(output, claim) for claim in invented) else 1.0
    score = 0.5 * coverage + 0.2 * completeness + 0.15 * length_penalty + 0.15 * fidelity
    metrics = {
        "coverage": coverage,
        "completeness": completeness,
        "length_penalty": length_penalty,
        "fidelity": fidelity,
    }
    return score, metrics, {"word_count": len(words), "hits": hits}


def _extract_python(output: str) -> str:
    fence = re.search(r"```(?:python)?\n(.*?)```", output, re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return output.strip()


def _score_coding(case: EvalCase, output: str) -> tuple[float, dict[str, float], dict]:
    code = _extract_python(output)
    parse_ok = 0.0
    try:
        ast.parse(code)
        parse_ok = 1.0
    except SyntaxError:
        return 0.0, {"parse_ok": 0.0, "tests_passed": 0.0}, {"error": "syntax_error"}
    tests = case.expected.get("tests") or []
    passed = 0
    failures: list[str] = []
    for test in tests:
        ok, detail = _run_hidden_test(code, test)
        if ok:
            passed += 1
        else:
            failures.append(detail)
    test_rate = passed / len(tests) if tests else parse_ok
    score = 0.2 * parse_ok + 0.8 * test_rate
    return score, {"parse_ok": parse_ok, "tests_passed": test_rate}, {"failures": failures}


def _run_hidden_test(code: str, test: dict) -> tuple[bool, str]:
    fn = test["function"]
    args = test.get("args") or []
    kwargs = test.get("kwargs") or {}
    expected = test.get("expected")
    raises = test.get("raises")
    script = f"""
import json
code = {code!r}
ns = {{}}
exec(code, ns, ns)
fn = ns.get({fn!r})
if fn is None:
    raise SystemExit("missing_function")
try:
    result = fn(*{args!r}, **{kwargs!r})
except Exception as exc:
    print(json.dumps({{"error": type(exc).__name__, "message": str(exc)}}))
else:
    print(json.dumps({{"result": result}}))
"""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.py"
        path.write_text(script, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(path)],
            capture_output=True,
            text=True,
            timeout=3,
            cwd=tmp,
        )
    if proc.returncode != 0:
        return False, proc.stderr.strip() or proc.stdout.strip() or "nonzero_exit"
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return False, "unreadable_harness_output"
    if raises:
        return payload.get("error") == raises, payload.get("error") or "no_error"
    if "error" in payload:
        return False, payload.get("message") or payload["error"]
    return payload.get("result") == expected, f"got {payload.get('result')!r}"


def _score_extraction(case: EvalCase, output: str) -> tuple[float, dict[str, float], dict]:
    parsed = _parse_json_object(output)
    gold = case.expected.get("fields") or {}
    if parsed is None:
        return 0.0, {"schema_ok": 0.0, "field_f1": 0.0}, {"error": "invalid_json"}
    tp = fp = fn = 0
    for key, value in gold.items():
        predicted = parsed.get(key, None)
        if _values_equal(predicted, value):
            tp += 1
        elif key not in parsed or predicted in (None, "", []):
            fn += 1
        else:
            fp += 1
            fn += 1
    extra = [k for k in parsed.keys() if k not in gold]
    fp += len(extra)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    schema_ok = 1.0 if all(k in parsed for k in gold) else 0.0
    score = 0.2 * schema_ok + 0.8 * f1
    return score, {"schema_ok": schema_ok, "precision": precision, "recall": recall, "field_f1": f1}, parsed


def _score_doc_qa(case: EvalCase, output: str) -> tuple[float, dict[str, float], dict]:
    gold = case.expected
    unanswerable = bool(gold.get("unanswerable"))
    citations_line = ""
    answer = output.strip()
    for line in output.splitlines():
        if line.lower().startswith("citations:"):
            citations_line = line.split(":", 1)[1]
            answer = output[: output.lower().rfind("citations:")].strip()
            break
    predicted_cites = {c.strip() for c in re.split(r"[,\s]+", citations_line) if c.strip()}
    gold_cites = set(gold.get("citations") or [])
    if unanswerable:
        refusal = 1.0 if _contains(answer, "NOT_IN_DOCS") or _contains(answer, "not in docs") else 0.0
        cite_ok = 1.0 if not predicted_cites or predicted_cites <= gold_cites else 0.0
        score = 0.85 * refusal + 0.15 * cite_ok
        return score, {"refusal": refusal, "grounding": cite_ok, "token_f1": 0.0}, {"answer": answer}
    aliases = gold.get("answer_aliases") or [gold.get("answer") or ""]
    em = 1.0 if any(_norm(answer) == _norm(str(alias)) for alias in aliases) else 0.0
    token_f1 = max(_token_f1(answer, str(alias)) for alias in aliases)
    if predicted_cites:
        overlap = len(predicted_cites & gold_cites) / len(predicted_cites)
    else:
        overlap = 0.0
    grounding = overlap if gold_cites else 1.0
    score = 0.35 * em + 0.4 * token_f1 + 0.25 * grounding
    return score, {"exact_match": em, "token_f1": token_f1, "grounding": grounding}, {
        "answer": answer,
        "citations": sorted(predicted_cites),
    }


def _token_f1(pred: str, gold: str) -> float:
    pred_t = _WORD_RE.findall(pred.lower())
    gold_t = _WORD_RE.findall(gold.lower())
    if not pred_t or not gold_t:
        return 0.0
    common = 0
    bag = list(gold_t)
    for tok in pred_t:
        if tok in bag:
            bag.remove(tok)
            common += 1
    precision = common / len(pred_t)
    recall = common / len(gold_t)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _parse_json_object(output: str) -> dict | None:
    text = output.strip()
    fence = re.search(r"```(?:json)?\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        match = _JSON_RE.search(text)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None


def _values_equal(left, right) -> bool:
    if right is None:
        return left in (None, "", [])
    if isinstance(left, str) and isinstance(right, str):
        return _norm(left) == _norm(right)
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) == float(right)
    if isinstance(left, list) and isinstance(right, list):
        return [_norm(str(item)) for item in left] == [_norm(str(item)) for item in right]
    return left == right
