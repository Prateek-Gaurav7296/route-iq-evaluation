from __future__ import annotations

from route_iq_eval.contracts.enums import TaskCategory
from route_iq_eval.contracts.models import EvalCase


def build_messages(case: EvalCase) -> list[dict[str, str]]:
    builders = {
        TaskCategory.CREATIVE_WRITING: _creative,
        TaskCategory.SUMMARISATION: _summarisation,
        TaskCategory.CODING: _coding,
        TaskCategory.EXTRACTION: _extraction,
        TaskCategory.DOC_QA: _doc_qa,
    }
    return builders[case.task_category](case)


def _creative(case: EvalCase) -> list[dict[str, str]]:
    constraints = case.input.get("constraints") or []
    constraint_text = "\n".join(f"- {item}" for item in constraints)
    return [
        {
            "role": "system",
            "content": "You are a careful creative writer. Follow every constraint exactly. Reply with the story only.",
        },
        {
            "role": "user",
            "content": f"{case.input['instruction']}\n\nConstraints:\n{constraint_text}",
        },
    ]


def _summarisation(case: EvalCase) -> list[dict[str, str]]:
    max_words = case.input.get("max_words", 80)
    return [
        {
            "role": "system",
            "content": (
                "Summarise the source. Do not invent facts. "
                f"Stay under {max_words} words. Reply with the summary only."
            ),
        },
        {"role": "user", "content": case.input["source"]},
    ]


def _coding(case: EvalCase) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "Write Python 3.12 code only. No markdown fences unless necessary. "
                "Implement the requested function. Do not print extra commentary."
            ),
        },
        {"role": "user", "content": case.input["prompt"]},
    ]


def _extraction(case: EvalCase) -> list[dict[str, str]]:
    fields = case.input.get("fields") or []
    field_text = ", ".join(fields)
    return [
        {
            "role": "system",
            "content": (
                "Extract the requested fields as a single JSON object. "
                f"Keys: {field_text}. Use null when unknown. No markdown."
            ),
        },
        {"role": "user", "content": case.input["document"]},
    ]


def _doc_qa(case: EvalCase) -> list[dict[str, str]]:
    docs = case.input.get("documents") or []
    rendered = []
    for doc in docs:
        rendered.append(f"[{doc['id']}]\n{doc['text']}")
    corpus = "\n\n".join(rendered)
    return [
        {
            "role": "system",
            "content": (
                "Answer using only the provided documents. "
                "If the documents do not contain the answer, reply exactly: NOT_IN_DOCS. "
                "After the answer, include a line Citations: comma-separated document ids."
            ),
        },
        {
            "role": "user",
            "content": f"Documents:\n{corpus}\n\nQuestion: {case.input['question']}",
        },
    ]
