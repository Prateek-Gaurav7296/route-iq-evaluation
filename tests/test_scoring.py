from route_iq_eval.contracts.enums import TaskCategory
from route_iq_eval.contracts.models import EvalCase
from route_iq_eval.tasks.scoring import score_case


def test_summarisation_coverage():
    case = EvalCase(
        id="s1",
        task_category=TaskCategory.SUMMARISATION,
        input={"source": "x", "max_words": 40},
        expected={"key_points": ["route 18", "March"], "must_not_claim": ["fare increase"]},
        evaluation_method="key_points",
    )
    score, metrics, _ = score_case(case, "Night bus route 18 starts in March with no other changes.")
    assert metrics["coverage"] == 1.0
    assert score > 0.7


def test_summarisation_key_point_aliases():
    case = EvalCase(
        id="s2",
        task_category=TaskCategory.SUMMARISATION,
        input={"source": "x", "max_words": 40},
        expected={"key_points": [["01:00", "1 a.m."], "March"], "must_not_claim": ["02:00"]},
        evaluation_method="key_points",
    )
    score, metrics, _ = score_case(case, "Service begins at 1 a.m. in March.")
    assert metrics["coverage"] == 1.0
    assert metrics["fidelity"] == 1.0
    assert score > 0.7


def test_extraction_field_f1():
    case = EvalCase(
        id="e1",
        task_category=TaskCategory.EXTRACTION,
        input={"document": "x", "fields": ["name", "city"]},
        expected={"fields": {"name": "Priya Shah", "city": "Pune"}},
        evaluation_method="field_match",
    )
    score, metrics, parsed = score_case(case, '{"name": "Priya Shah", "city": "Pune"}')
    assert parsed["city"] == "Pune"
    assert metrics["field_f1"] == 1.0
    assert score > 0.9


def test_doc_qa_unanswerable():
    case = EvalCase(
        id="q1",
        task_category=TaskCategory.DOC_QA,
        input={"question": "salary?", "documents": [{"id": "D1", "text": "buses"}]},
        expected={"unanswerable": True, "answer": "NOT_IN_DOCS", "citations": []},
        evaluation_method="grounded_qa",
    )
    score, metrics, _ = score_case(case, "NOT_IN_DOCS\nCitations:")
    assert metrics["refusal"] == 1.0
    assert score >= 0.85


def test_coding_hidden_tests():
    case = EvalCase(
        id="c1",
        task_category=TaskCategory.CODING,
        input={"prompt": "add"},
        expected={"tests": [{"function": "add", "args": [2, 3], "expected": 5}]},
        evaluation_method="hidden_tests",
    )
    score, metrics, _ = score_case(case, "def add(a, b):\n    return a + b\n")
    assert metrics["parse_ok"] == 1.0
    assert metrics["tests_passed"] == 1.0
    assert score == 1.0
