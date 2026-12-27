"""Read-only bridges to existing statistical research and hardware contracts."""
from pathlib import Path
from contextlib import closing
import sys

REPO = Path(__file__).resolve().parents[1]


def enable_local_modules():
    for relative in ("CodeJudge/src", "backend/knowledge_base", "hardware_palace/python"):
        path = str(REPO/relative)
        if path not in sys.path: sys.path.insert(0, path)


enable_local_modules()


class KnowledgeBridge:
    def __init__(self, ledger=None): self.ledger = ledger

    def profile(self, scope):
        if not self.ledger or not Path(self.ledger).is_file():
            return {"status": "not_available", "reason": "KNOWLEDGE_LEDGER_NOT_CONFIGURED", "skills": []}
        # Read through a private in-memory backup; do not mutate the other chat's ledger.
        import sqlite3
        import tempfile
        from athena_knowledge.runtime import KnowledgeRuntime
        from athena_knowledge.contracts import Scope
        with tempfile.TemporaryDirectory(prefix="athena-knowledge-view-") as folder:
            target = Path(folder)/"view.sqlite"
            with closing(sqlite3.connect(Path(self.ledger).resolve().as_uri()+"?mode=ro", uri=True)) as source, closing(sqlite3.connect(target)) as copy:
                source.backup(copy)
            with KnowledgeRuntime(target) as runtime: return {"status": "available", "profile": runtime.profile(Scope.from_dict(scope))}

    def impression(self, evidence_id):
        if not self.ledger or not Path(self.ledger).is_file(): return {"status": "not_available", "reason": "KNOWLEDGE_LEDGER_NOT_CONFIGURED"}
        # Same read-only boundary, including restricted/audit behavior in the original API.
        import sqlite3
        from athena_knowledge.runtime import KnowledgeRuntime
        import tempfile
        with tempfile.TemporaryDirectory(prefix="athena-impression-view-") as folder:
            target = Path(folder)/"view.sqlite"
            with closing(sqlite3.connect(Path(self.ledger).resolve().as_uri()+"?mode=ro", uri=True)) as source, closing(sqlite3.connect(target)) as copy:
                source.backup(copy)
            with KnowledgeRuntime(target) as runtime: return {"status": "available", "impression": runtime.get_impression(evidence_id)}


def hardware_snapshot(path):
    if not path: return {"status": "not_available", "reason": "HARDWARE_SNAPSHOT_NOT_CONFIGURED"}
    from .contracts import read
    from athena_knowledge.integration import hardware_reference
    return {"status": "available", "snapshot": hardware_reference(read(path))}
