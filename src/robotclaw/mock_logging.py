"""Mock adapter with append-only JSONL evidence logging."""

import json
from dataclasses import asdict
from pathlib import Path

from .interface import EvidenceRecord
from .mock_claw import MockRobotClaw


class LoggingMockRobotClaw(MockRobotClaw):
    def __init__(self, log_path):
        super().__init__()
        self.log_path = Path(log_path)

    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        payload = json.dumps(asdict(evidence), ensure_ascii=False, allow_nan=False)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(payload + "\n")
        return super().emit_evidence(evidence)
