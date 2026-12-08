from pathlib import Path

from route_iq_eval.datasets.loader import load_dataset

ROOT = Path(__file__).resolve().parents[1]
DATASETS = [
    ROOT / "datasets/creative_writing/v1.yaml",
    ROOT / "datasets/summarisation/v1.yaml",
    ROOT / "datasets/coding/v1.yaml",
    ROOT / "datasets/extraction/v1.yaml",
    ROOT / "datasets/doc_qa/v1.yaml",
]


def test_each_task_has_a_usable_bake_off_set():
    for path in DATASETS:
        manifest = load_dataset(path)
        assert len(manifest.cases) >= 18, path
        ids = [case.id for case in manifest.cases]
        assert len(ids) == len(set(ids)), path
        complexities = {case.complexity for case in manifest.cases}
        assert {"simple", "medium", "complex"} <= complexities, path
        assert any(case.complexity == "complex" for case in manifest.cases), path


def test_doc_qa_includes_unanswerable_and_distractors():
    manifest = load_dataset(ROOT / "datasets/doc_qa/v1.yaml")
    unanswerable = [case for case in manifest.cases if case.expected.get("unanswerable")]
    assert len(unanswerable) >= 2
    multi_doc = [case for case in manifest.cases if len(case.input.get("documents") or []) >= 2]
    assert len(multi_doc) >= 10


def test_coding_hidden_tests_are_non_trivial():
    manifest = load_dataset(ROOT / "datasets/coding/v1.yaml")
    for case in manifest.cases:
        tests = case.expected.get("tests") or []
        assert len(tests) >= 2, case.id
        names = {test["function"] for test in tests}
        assert names.isdisjoint({"add", "is_even", "title_case"})
