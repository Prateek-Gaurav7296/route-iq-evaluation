from enum import StrEnum


class TaskCategory(StrEnum):
    CREATIVE_WRITING = "creative_writing"
    SUMMARISATION = "summarisation"
    CODING = "coding"
    EXTRACTION = "extraction"
    DOC_QA = "doc_qa"


class SlotName(StrEnum):
    HIGH = "high"
    GOOD = "good"
    CHEAPEST = "cheapest"


class RunStatus(StrEnum):
    PLANNED = "planned"
    RUNNING = "running"
    COMPLETED = "completed"
    STOPPED_BUDGET = "stopped_budget"
    PARTIAL = "partial"
    FAILED = "failed"


class RequestStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    SKIPPED = "skipped"
    CACHED = "cached"


class CostSource(StrEnum):
    PROVIDER = "provider"
    CALCULATED = "calculated"
    RESERVE = "reserve"
    UNKNOWN = "unknown"
    CACHE_REPLAY = "cache_replay"
