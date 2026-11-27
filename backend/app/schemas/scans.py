from typing import Literal, TypedDict


class ScanStatus(TypedDict, total=False):
    status: Literal["idle", "running", "complete", "cancelled", "error"]
    scan_id: str
    phase: str
    discovered: int
    parsed: int
    skipped: int
    errors: int
    message: str
    parse_seconds: float
    resolve_seconds: float
    commit_seconds: float

