"""Immutable public contracts. Coordinates are zero-based, end-exclusive Unicode columns."""
from dataclasses import asdict, dataclass
import hashlib
import io
from pathlib import Path
import tokenize

MAX_SOURCE_BYTES = 262144
SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class SourceRange:
    start_line: int = 0
    start_column: int = 0
    end_line: int = 0
    end_column: int = 0


@dataclass(frozen=True)
class SourceUnit:
    path: str
    language: str
    hash: str
    encoding: str
    text: str

    @classmethod
    def from_path(cls, path):
        p = Path(path)
        if any(name == ".env" or name.startswith(".env.") for name in (p.name, p.resolve().name)):
            raise ValueError("ENVIRONMENT_FILE_REFUSED")
        if not p.is_file():
            raise ValueError("SOURCE_NOT_FILE")
        with p.open("rb") as stream:
            data = stream.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("SOURCE_TOO_LARGE")
        language = {".py": "python", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp"}.get(p.suffix)
        if language is None:
            raise ValueError("UNSUPPORTED_LANGUAGE")
        encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0] if language == "python" else "utf-8"
        try:
            text = data.decode(encoding)
        except (UnicodeError, LookupError) as error:
            raise ValueError("SOURCE_ENCODING_ERROR") from error
        return cls(p.name, language, hashlib.sha256(data).hexdigest(), encoding, text)


@dataclass(frozen=True)
class Policy:
    id: str = "static-v1"
    max_ast_nodes: int = 30000
    max_nesting: int = 4
    trusted_cpp: bool = False
    compile_flags: tuple[str, ...] = ("-std=c++20",)


@dataclass(frozen=True)
class AnalysisRequest:
    source: SourceUnit
    policy: Policy = Policy()
    enabled_analyzers: tuple[str, ...] = ("structure", "complexity", "quality", "numerical")
    dimensions: tuple[str, ...] = ("n", "m", "V", "E", "k")


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    category: str
    message: str
    range: SourceRange
    evidence: tuple[str, ...]
    limitations: tuple[str, ...]
    suggested_investigation: str


@dataclass(frozen=True)
class Structure:
    kind: str
    name: str
    scope: str
    range: SourceRange
    details: tuple[str, ...] = ()


@dataclass(frozen=True)
class Explanation:
    operation: str
    expression: str
    range: SourceRange
    children: tuple["Explanation", ...] = ()


@dataclass(frozen=True)
class ComplexityClaim:
    resource: str
    case: str
    variables: tuple[str, ...]
    expression: str
    assumptions: tuple[str, ...]
    method: str
    status: str
    confidence: str
    cost_model: str
    scope: str
    range: SourceRange
    explanation: Explanation
    unsupported_constructs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Metric:
    name: str
    value: float | None
    unit: str
    method: str
    status: str
    reason: str | None = None


@dataclass(frozen=True)
class RunResult:
    verdict: str
    exit_status: int | None = None
    wall_seconds: float | None = None
    cpu_seconds: float | None = None
    peak_memory_bytes: int | None = None
    output_truncated: bool | None = None
    environment: tuple[tuple[str, str], ...] = ()
    reason: str | None = None


@dataclass(frozen=True)
class TestResult:
    id: str
    run: RunResult
    checker: str


@dataclass(frozen=True)
class EvaluationReport:
    schema_version: str
    source_hash: str
    language: str
    tool_versions: tuple[tuple[str, str], ...]
    policy_id: str
    status: str
    findings: tuple[Finding, ...] = ()
    complexity_claims: tuple[ComplexityClaim, ...] = ()
    test_results: tuple[TestResult, ...] = ()
    performance: tuple[Metric, ...] = ()
    unsupported_metrics: tuple[str, ...] = ()
    environment: tuple[tuple[str, str], ...] = ()
    limitations: tuple[str, ...] = ()
    structure: tuple[Structure, ...] = ()

    def to_dict(self):
        return asdict(self)
