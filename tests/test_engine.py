from pathlib import Path

from route_iq_eval.cache.store import ResponseCache
from route_iq_eval.catalog.loader import load_eval_config, load_models
from route_iq_eval.contracts.enums import SlotName
from route_iq_eval.contracts.models import ProviderResult, ProviderUsage
from route_iq_eval.persistence.store import SqliteStore
from route_iq_eval.runner.engine import BakeOffEngine

ROOT = Path(__file__).resolve().parents[1]


class ScriptedProvider:
    name = "openrouter"

    def complete(self, *, model_id: str, messages: list[dict[str, str]], temperature: float, max_tokens: int, timeout_s: float):
        system = messages[0]["content"] if messages else ""
        user = messages[-1]["content"]
        output = _scripted_output(system, user)
        return ProviderResult(
            output=output,
            usage=ProviderUsage(prompt_tokens=40, completion_tokens=30, total_tokens=70),
            latency_ms=12.0,
            provider_cost_usd=0.0001,
        )


def _scripted_output(system: str, user: str) -> str:
    if "def add" in user or "Implement def add" in user:
        return "def add(a, b):\n    return a + b\n"
    if "is_even" in user:
        return "def is_even(n):\n    return n % 2 == 0\n"
    if "palindrome" in user:
        return "def palindrome(s):\n    t=''.join(ch.lower() for ch in s if ch.isalnum())\n    return t==t[::-1]\n"
    if "clamp" in user:
        return "def clamp(x, lo, hi):\n    return min(hi, max(lo, x))\n"
    if "unique_keep_order" in user:
        return "def unique_keep_order(items):\n    out=[]\n    for x in items:\n        if x not in out: out.append(x)\n    return out\n"
    if "word_count" in user:
        return "def word_count(text):\n    return len(text.split())\n"
    if "flatten" in user:
        return "def flatten(nested):\n    out=[]\n    for part in nested:\n        out.extend(part)\n    return out\n"
    if "title_case" in user:
        return "def title_case(name):\n    return name.title()\n"
    if "running_sum" in user:
        return "def running_sum(nums):\n    total=0\n    out=[]\n    for n in nums:\n        total+=n\n        out.append(total)\n    return out\n"
    if "safe_div" in user:
        return "def safe_div(a, b):\n    return a / b\n"
    if "JSON object" in system or "Keys:" in system:
        if "Priya" in user:
            return '{"name":"Priya Shah","city":"Pune","role":"Operations Lead"}'
        if "ORD-441" in user:
            return '{"order_id":"ORD-441","total":128.5,"currency":"USD"}'
        if "BA-118" in user:
            return '{"flight":"BA-118","origin":"London Heathrow","destination":"New York JFK"}'
        if "Kettle" in user:
            return '{"product":"Quiet Kettle","sku":"Kettle-Q2","in_stock":14}'
        if "P-90" in user:
            return '{"patient_id":"P-90","dose_mg":10,"frequency":"once daily"}'
        if "River Festival" in user:
            return '{"event":"River Festival","start_date":"21 June","city":"Bristol"}'
        if "Meridian delayed" in user:
            return '{"company":"Meridian","delay_from":"July","delay_to":"October","city":"Leeds"}'
        if "Queen Street" in user:
            return '{"street":"Queen Street","restriction":"motor parking 7 a.m. to 7 p.m."}'
        if "AN-2403" in user:
            return '{"lot_code":"AN-2403","product":"almond butter","allergen":"peanut"}'
        if "route 18" in user.lower() or "Night bus route 18" in user:
            return '{"route":"18","nights":"Fridays and Saturdays","start":"1 March"}'
        return "{}"
    if "NOT_IN_DOCS" in system or "Answer using only" in system:
        if "CEO" in user or "donated" in user:
            return "NOT_IN_DOCS\nCitations:"
        if "1 March" in user or "later hours" in user:
            return "1 March\nCitations: D1"
        if "4200" in user or "How many jars" in user:
            return "4200\nCitations: D1"
        if "Gallery" in user:
            return "Gallery 3\nCitations: D1"
        if "Manchester" in user or "ship from" in user:
            return "Manchester\nCitations: D2"
        if "ticket" in user:
            return "18 pounds\nCitations: D1"
        if "medication" in user:
            return "No\nCitations: D2"
        if "lot code" in user:
            return "AN-2403\nCitations: D1"
        if "parking" in user:
            return "7 a.m. to 7 p.m.\nCitations: D1"
        return "NOT_IN_DOCS\nCitations:"
    if "route 18" in user.lower() and "council" in user.lower():
        return "Night bus route 18 runs until 1 a.m. from 1 March. No fare change."
    if "Harbour Lab" in user or "walking programme" in user:
        return "A 12-week walking programme reduced back pain among 90 office workers."
    if "almond butter" in user and "recalled" in user.lower():
        return "Northwind recalled almond butter lot AN-2403 after undeclared peanut traces."
    if "east wing" in user:
        return "The east wing closes in April; collect holds at the west desk."
    if "70 km/h" in user or "small craft" in user:
        return "Gusts of 70 km/h and a 1.8 metre swell last until Saturday. Schools stay open."
    if "river festival" in user.lower() and "Ticket sales" in user:
        return "Tickets open 5 May at 18 pounds. The festival is in June."
    if "Meridian delayed" in user:
        return "Leeds warehouse slips to October. Ship from Manchester until then."
    if "Queen Street" in user and "cycle lane" in user:
        return "Queen Street cycle lane opened. Parking is restricted."
    if "haemoglobin" in user:
        return "Adults took 10 mg iron for six weeks and haemoglobin rose."
    if "railway clock" in user:
        return "A 1912 railway clock goes on display in Gallery 3 on Friday. Donor unnamed."
    return (
        "In the fog you see the lighthouse at midnight. A cat watches from a wooden frame "
        "beside cinnamon steam. Elena writes about orchids at altitude by the river tonight. "
        "The timetable lists a late bus. You oil a rusted chain and score the umbrella weather. "
        "Nurses wait for the kettle. A willow keeps a forgotten name."
    )


def test_full_bake_off_writes_three_slots(tmp_path: Path):
    config = load_eval_config(ROOT / "configs/eval.yaml")
    models = load_models(ROOT / "configs/models.yaml")
    engine = BakeOffEngine(
        config=config,
        models=models,
        provider=ScriptedProvider(),
        store=SqliteStore(tmp_path / "test.db"),
        cache=ResponseCache(tmp_path / "cache"),
        project_root=ROOT,
    )
    table = engine.run(run_id="test-run")
    assert set(table.tasks) == {
        "creative_writing",
        "summarisation",
        "coding",
        "extraction",
        "doc_qa",
    }
    for entry in table.tasks.values():
        assert SlotName.HIGH in entry.slots
        assert SlotName.GOOD in entry.slots
        assert SlotName.CHEAPEST in entry.slots
    assert table.actual_cost_usd > 0
    assert table.actual_cost_usd < table.budget_usd
