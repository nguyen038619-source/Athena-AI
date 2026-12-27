"""Read-only GitHub acquisition from an exact, approved immutable scope.

No search expansion, archive extraction, repository checkout, redirects, builds,
model downloads or training eligibility is granted by this adapter.
"""
from dataclasses import asdict, dataclass
import base64
import hashlib
import http.client
import json
from pathlib import PurePosixPath
import re
import ssl
import time
from urllib.parse import quote, urlsplit
from .contracts import VERSION, bounded, fields, identifier, loads

SOURCE_TYPES = frozenset({".py", ".cpp", ".cc", ".cxx", ".h", ".hpp", ".md", ".txt", ".rst", "LICENSE", "COPYING", "NOTICE"})
BUILD_FILES = frozenset({"setup.py", "build.py", "install.py", "bootstrap.py", "makefile", "cmakelists.txt", "dockerfile", "package.json", "pyproject.toml"})
SHA = re.compile(r"[0-9a-f]{40}")


def _string(value, maximum=256):
    if not isinstance(value, str) or not 1 <= len(value) <= maximum: raise ValueError("INVALID_ACQUISITION_TEXT")
    return value


def _path(value):
    _string(value, 512)
    if not re.fullmatch(r"[A-Za-z0-9_./ -]+", value) or value.startswith("/") or "//" in value:
        raise ValueError("SOURCE_PATH_REFUSED")
    path = PurePosixPath(value)
    if value != path.as_posix() or any(p in {".", "..", ".git", ".ssh", ".aws"} or p == ".env" or p.startswith(".env.") for p in path.parts):
        raise ValueError("SOURCE_PATH_REFUSED")
    if path.name.lower() in BUILD_FILES or ".github" in path.parts: raise ValueError("BUILD_OR_WORKFLOW_SOURCE_REFUSED")
    return value


@dataclass(frozen=True)
class AcquisitionScope:
    schema_version: str
    approval_id: str
    repository: str
    ref: str
    paths: tuple[str, ...]
    source_types: tuple[str, ...]
    visibility: str
    private_authorized: bool
    owner_authorized: bool
    approved_licenses: tuple[str, ...]
    allow_unknown_license_metadata: bool

    @classmethod
    def from_dict(cls, data):
        fields(data, cls.__dataclass_fields__)
        if data["schema_version"] != VERSION: raise ValueError("ACQUISITION_SCHEMA_MISMATCH")
        identifier(data["approval_id"])
        repo = data["repository"]
        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}/[A-Za-z0-9_.-]{1,100}", repo) or repo.split("/")[1] in {".", ".."}:
            raise ValueError("EXACT_GITHUB_REPOSITORY_REQUIRED")
        if not isinstance(data["ref"], str) or SHA.fullmatch(data["ref"]) is None: raise ValueError("PINNED_COMMIT_REQUIRED")
        for key in ("private_authorized", "owner_authorized", "allow_unknown_license_metadata"):
            if type(data[key]) is not bool: raise ValueError("ACQUISITION_AUTHORIZATION_REQUIRED")
        if data["owner_authorized"] is not True: raise ValueError("ACQUISITION_NOT_APPROVED")
        if data["visibility"] not in {"public", "private"}: raise ValueError("INVALID_REPOSITORY_VISIBILITY")
        if data["visibility"] == "private" and data["private_authorized"] is not True: raise ValueError("PRIVATE_REPOSITORY_NOT_APPROVED")
        paths, types, licenses = data["paths"], data["source_types"], data["approved_licenses"]
        for values in (paths, types, licenses):
            if not isinstance(values, list) or len(values) > 32 or any(not isinstance(v, str) for v in values) or len(set(values)) != len(values):
                raise ValueError("INVALID_ACQUISITION_ALLOWLIST")
        if not paths or not types or any(t not in SOURCE_TYPES for t in types): raise ValueError("SOURCE_TYPE_NOT_APPROVED")
        for path in paths:
            _path(path)
            kind = PurePosixPath(path).suffix.lower() or PurePosixPath(path).name
            if kind not in types: raise ValueError("SOURCE_TYPE_NOT_APPROVED")
        if any(not re.fullmatch(r"[A-Za-z0-9.+-]{1,64}", l) or l in {"NOASSERTION", "NONE", "unknown"} for l in licenses):
            raise ValueError("INVALID_LICENSE_ALLOWLIST")
        return cls(**dict(data, paths=tuple(paths), source_types=tuple(types), approved_licenses=tuple(licenses)))

    def to_dict(self):
        result = asdict(self)
        for key in ("paths", "source_types", "approved_licenses"): result[key] = list(result[key])
        return result


@dataclass(frozen=True)
class AcquisitionBudget:
    max_files: int = 8
    max_file_bytes: int = 65536
    max_total_bytes: int = 262144
    max_api_bytes: int = 2097152
    max_seconds: float = 30.0
    max_requests: int = 32
    requests_per_minute: int = 30
    max_path_depth: int = 8

    def __post_init__(self):
        for name, high in (("max_files", 32), ("max_file_bytes", 262144), ("max_total_bytes", 1048576),
                           ("max_api_bytes", 8388608), ("max_requests", 128), ("requests_per_minute", 60), ("max_path_depth", 16)):
            bounded(getattr(self, name), 1, high, True)
        bounded(self.max_seconds, .01, 300)

    @classmethod
    def from_dict(cls, data): fields(data, (), cls.__dataclass_fields__); return cls(**data)
    def to_dict(self): return asdict(self)


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict
    body: bytes


def github_transport(url, headers, timeout, max_bytes):
    """Verified TLS directly to GitHub; environment proxies and redirects unused."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "api.github.com" or parsed.port not in {None, 443} or parsed.username or parsed.fragment:
        raise ValueError("GITHUB_API_ONLY")
    connection = http.client.HTTPSConnection("api.github.com", 443, timeout=timeout, context=ssl.create_default_context())
    deadline = time.monotonic()+timeout
    try:
        connection.request("GET", parsed.path+("?"+parsed.query if parsed.query else ""), headers=headers)
        sock = connection.sock
        response = connection.getresponse(); data = bytearray()
        while True:
            remaining = deadline-time.monotonic()
            if remaining <= 0: raise ValueError("ACQUISITION_TIME_BUDGET_EXCEEDED")
            if sock is not None: sock.settimeout(remaining)
            block = response.read1(min(65536, max_bytes+1-len(data)))
            if not block: break
            data.extend(block)
            if len(data) > max_bytes: raise ValueError("ACQUISITION_API_BYTE_BUDGET_EXCEEDED")
        return HttpResponse(response.status, {k.lower(): v for k, v in response.getheaders()}, bytes(data))
    finally: connection.close()


class GitHubAcquirer:
    def __init__(self, scope, budget=None, *, token=None, transport=None, event_sink=None, clock=time.monotonic):
        self.scope = AcquisitionScope.from_dict(scope.to_dict() if isinstance(scope, AcquisitionScope) else scope)
        self.budget = AcquisitionBudget.from_dict(budget.to_dict() if isinstance(budget, AcquisitionBudget) else budget or {})
        if token is not None and (not isinstance(token, str) or not 1 <= len(token) <= 4096 or any(c in token for c in "\r\n")):
            raise ValueError("INVALID_GITHUB_CREDENTIAL")
        self._token, self.transport, self.event_sink, self.clock = token, transport or github_transport, event_sink, clock
        self.events = []; self.requests = 0; self.api_bytes = 0; self.source_bytes = 0
        self._request_times = []; self._tree_cache = {}; self._seen = {}; self._paths_seen = set(); self._started = None; self._remote_limited = False

    def _event(self, kind, **payload):
        event = {"schema_version": VERSION, "sequence": len(self.events)+1, "source": "github_acquisition", "type": kind,
                 "approval_id": self.scope.approval_id, "payload": payload}
        self.events.append(event)
        if self.event_sink: self.event_sink(dict(event))

    def _boundary(self, cancel):
        if cancel is not None and (cancel() if callable(cancel) else cancel.is_set()): raise ValueError("ACQUISITION_CANCELLED")
        if self.clock()-self._started >= self.budget.max_seconds: raise ValueError("ACQUISITION_TIME_BUDGET_EXCEEDED")
        if self._remote_limited: raise ValueError("GITHUB_RATE_LIMITED")

    def _request(self, path, cancel, allowed=(200,)):
        self._boundary(cancel)
        current = self.clock(); self._request_times = [t for t in self._request_times if current-t < 60]
        if self.requests >= self.budget.max_requests: raise ValueError("ACQUISITION_REQUEST_BUDGET_EXCEEDED")
        if len(self._request_times) >= self.budget.requests_per_minute: raise ValueError("ACQUISITION_RATE_BUDGET_EXCEEDED")
        remaining = self.budget.max_api_bytes-self.api_bytes
        if remaining <= 0: raise ValueError("ACQUISITION_API_BYTE_BUDGET_EXCEEDED")
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ATHENA-Scoped-Read-Only"}
        if self._token is not None: headers["Authorization"] = "Bearer "+self._token
        self.requests += 1; self._request_times.append(current)
        response = self.transport("https://api.github.com"+path, headers, min(15.0, self.budget.max_seconds-(current-self._started)), remaining)
        if not isinstance(response, HttpResponse) or type(response.status) is not int or not isinstance(response.body, bytes) or not isinstance(response.headers, dict):
            raise ValueError("INVALID_GITHUB_TRANSPORT_RESPONSE")
        self.api_bytes += len(response.body)
        if self.api_bytes > self.budget.max_api_bytes: raise ValueError("ACQUISITION_API_BYTE_BUDGET_EXCEEDED")
        self._boundary(cancel)
        rate = {str(k).lower(): str(v) for k, v in response.headers.items()}
        self._event("github_request_completed", endpoint=path.split("?", 1)[0], status=response.status, response_bytes=len(response.body))
        if 300 <= response.status < 400: raise ValueError("GITHUB_REDIRECT_REFUSED")
        if response.status == 429 or response.status == 403 and (rate.get("x-ratelimit-remaining") == "0" or "retry-after" in rate):
            raise ValueError("GITHUB_RATE_LIMITED")
        if rate.get("x-ratelimit-remaining") == "0": self._remote_limited = True
        if response.status not in allowed:
            raise ValueError("GITHUB_AUTH_UNAVAILABLE" if response.status in {401, 403} else "GITHUB_RESOURCE_UNAVAILABLE")
        if response.status == 404: return None
        value = loads(response.body)
        if not isinstance(value, dict): raise ValueError("INVALID_GITHUB_API_OBJECT")
        return value

    def _tree(self, sha, cancel):
        if SHA.fullmatch(sha or "") is None: raise ValueError("INVALID_GITHUB_TREE_ID")
        if sha not in self._tree_cache:
            data = self._request("/repos/"+self.scope.repository+"/git/trees/"+sha, cancel)
            if data.get("sha") != sha or data.get("truncated") is not False or not isinstance(data.get("tree"), list):
                raise ValueError("INCOMPLETE_GITHUB_TREE")
            self._tree_cache[sha] = data["tree"]
        return self._tree_cache[sha]

    def acquire(self, paths=None, cancel=None):
        selected = list(self.scope.paths) if paths is None else paths
        if not isinstance(selected, list) or not selected or any(not isinstance(p, str) for p in selected) or len(set(selected)) != len(selected):
            raise ValueError("INVALID_ACQUISITION_PATHS")
        if set(selected)-set(self.scope.paths): raise ValueError("SOURCE_PATH_NOT_APPROVED")
        if len(selected) > self.budget.max_files: raise ValueError("ACQUISITION_FILE_BUDGET_EXCEEDED")
        if len(set(selected)|self._paths_seen) > self.budget.max_files: raise ValueError("ACQUISITION_FILE_BUDGET_EXCEEDED")
        if any(len(PurePosixPath(p).parts) > self.budget.max_path_depth for p in selected): raise ValueError("SOURCE_PATH_DEPTH_EXCEEDED")
        if self.scope.visibility == "private" and self._token is None:
            return self._result("unavailable", [], [], "GITHUB_PRIVATE_AUTH_REQUIRED")
        if self._started is None: self._started = self.clock()
        records, metadata = [], []
        try:
            repo_path = "/repos/"+self.scope.repository
            repository = self._request(repo_path, cancel)
            if str(repository.get("full_name", "")).lower() != self.scope.repository.lower() or type(repository.get("private")) is not bool:
                raise ValueError("GITHUB_REPOSITORY_IDENTITY_MISMATCH")
            if repository["private"] != (self.scope.visibility == "private"): raise ValueError("GITHUB_VISIBILITY_SCOPE_MISMATCH")
            commit = self._request(repo_path+"/git/commits/"+self.scope.ref, cancel)
            if commit.get("sha") != self.scope.ref: raise ValueError("GITHUB_COMMIT_IDENTITY_MISMATCH")
            root = commit.get("tree", {}).get("sha")
            license_info = self._request(repo_path+"/license?ref="+self.scope.ref, cancel, allowed=(200, 404))
            license_id = ((license_info or {}).get("license") or {}).get("spdx_id") or "unknown"
            license_known = license_id not in {"unknown", "NOASSERTION", "NONE"}
            license_approved = license_known and license_id in self.scope.approved_licenses
            if license_known and not license_approved: raise ValueError("SOURCE_LICENSE_NOT_APPROVED")
            if not license_known and not self.scope.allow_unknown_license_metadata: raise ValueError("SOURCE_LICENSE_UNRESOLVED")
            license_context = {"spdx_id": license_id, "approved": license_approved,
                               "path": (license_info or {}).get("path"), "blob_sha": (license_info or {}).get("sha"),
                               "review": "operator_review_and_independent_verification_required"}
            for path in selected:
                self._boundary(cancel)
                self._paths_seen.add(path)
                tree = root; entry = None; parts = PurePosixPath(path).parts
                for index, component in enumerate(parts):
                    matches = [row for row in self._tree(tree, cancel) if isinstance(row, dict) and row.get("path") == component]
                    if len(matches) != 1: raise ValueError("GITHUB_APPROVED_PATH_NOT_FOUND")
                    entry = matches[0]
                    if index < len(parts)-1:
                        if entry.get("type") != "tree" or entry.get("mode") != "040000": raise ValueError("SOURCE_SYMLINK_OR_SUBMODULE_REFUSED")
                        tree = entry.get("sha")
                    elif entry.get("type") != "blob" or entry.get("mode") not in {"100644", "100755"}:
                        raise ValueError("SOURCE_SYMLINK_OR_SUBMODULE_REFUSED")
                blob_sha = entry.get("sha")
                if not isinstance(blob_sha, str) or SHA.fullmatch(blob_sha) is None: raise ValueError("INVALID_GITHUB_BLOB_ID")
                if type(entry.get("size")) is not int or not 0 <= entry["size"] <= self.budget.max_file_bytes: raise ValueError("ACQUISITION_FILE_BYTE_BUDGET_EXCEEDED")
                data = self._request(repo_path+"/git/blobs/"+blob_sha, cancel)
                if data.get("sha") != blob_sha or data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
                    raise ValueError("INVALID_GITHUB_BLOB")
                encoded = "".join(data["content"].split())
                if len(encoded) > ((self.budget.max_file_bytes+2)//3)*4: raise ValueError("ACQUISITION_FILE_BYTE_BUDGET_EXCEEDED")
                try: raw = base64.b64decode(encoded, validate=True)
                except (ValueError, TypeError) as error: raise ValueError("INVALID_GITHUB_BLOB_ENCODING") from error
                if len(raw) != entry["size"] or data.get("size") != len(raw) or len(raw) > self.budget.max_file_bytes:
                    raise ValueError("GITHUB_BLOB_SIZE_MISMATCH")
                if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest() != blob_sha: raise ValueError("GITHUB_BLOB_HASH_MISMATCH")
                self.source_bytes += len(raw)
                if self.source_bytes > self.budget.max_total_bytes: raise ValueError("ACQUISITION_SOURCE_BYTE_BUDGET_EXCEEDED")
                try: code = raw.decode("utf-8")
                except UnicodeError as error: raise ValueError("SOURCE_ENCODING_UNSUPPORTED") from error
                if self._token and self._token in code or re.search(r"(?i)(BEGIN .*PRIVATE KEY|\b(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{16,}|(?:api_key|password|access_token)\s*[:=]\s*['\"]?\w{8})", code):
                    raise ValueError("POSSIBLE_SOURCE_SECRET_REFUSED")
                content_hash = hashlib.sha256(raw).hexdigest()
                if content_hash in self._seen:
                    metadata.append({"path": path, "duplicate_of": self._seen[content_hash], "content_hash": content_hash})
                    continue
                source_id = "github-"+hashlib.sha256((self.scope.repository+self.scope.ref+path).encode()).hexdigest()[:32]
                self._seen[content_hash] = source_id
                record = {"schema_version": VERSION, "source_id": source_id, "repository": self.scope.repository, "revision": self.scope.ref,
                          "path": path, "url": "https://github.com/"+self.scope.repository+"/blob/"+self.scope.ref+"/"+quote(path, safe="/"),
                          "blob_sha": blob_sha, "content_hash": content_hash, "bytes": len(raw), "license": license_id,
                          "license_context": license_context, "attribution": "Source: "+self.scope.repository+" at "+self.scope.ref,
                          "visibility": self.scope.visibility, "approval_id": self.scope.approval_id, "approved": True,
                          "training_eligible": False, "license_eligible": license_approved, "verification_status": "unverified",
                          "eligibility_reason": "INDEPENDENT_VERIFICATION_AND_EXPORT_REVIEW_REQUIRED", "untrusted_content": True,
                          "code": code, "fixture": bool(getattr(self.transport, "fixture", False))}
                if license_approved: records.append(record)
                else:
                    # Unknown licensing permits diagnostic metadata, never source export.
                    metadata.append({k: record[k] for k in ("source_id", "repository", "revision", "path", "url", "blob_sha", "content_hash", "bytes", "license", "license_context", "training_eligible", "eligibility_reason")})
                self._event("source_acquired", source_id=source_id, path=path, content_hash=content_hash, bytes=len(raw),
                            license=license_id, training_eligible=False, code_retained=license_approved)
            return self._result("completed", records, metadata, None)
        except Exception as error:
            reason = str(error) if isinstance(error, ValueError) and re.fullmatch(r"[A-Z0-9_]{1,128}", str(error)) else "GITHUB_ACQUISITION_UNAVAILABLE"
            status = "cancelled" if reason == "ACQUISITION_CANCELLED" else "budget_exceeded" if "BUDGET" in reason else "rate_limited" if reason == "GITHUB_RATE_LIMITED" else "unavailable"
            self._event("acquisition_stopped", reason=reason)
            return self._result(status, records, metadata, reason)

    def _result(self, status, records, metadata, reason):
        return {"schema_version": VERSION, "status": status, "reason": reason, "records": records, "research_metadata": metadata,
                "events": list(self.events), "usage": {"requests": self.requests, "api_bytes": self.api_bytes, "source_bytes": self.source_bytes,
                "elapsed_seconds": max(0.0, self.clock()-self._started) if self._started is not None else 0.0},
                "scope": self.scope.to_dict(), "transport": "github_https" if self.transport is github_transport else "operator_injected",
                "fixture": bool(getattr(self.transport, "fixture", False)), "training_eligible": False, "weights_changed": False}


def research_records(result):
    """Project reviewed source fields without granting data-factory eligibility."""
    if not isinstance(result, dict) or not isinstance(result.get("records"), list): raise ValueError("INVALID_ACQUISITION_RESULT")
    keys = ("source_id", "repository", "revision", "path", "license", "attribution", "approved", "training_eligible", "code", "fixture", "content_hash")
    rows = []
    for row in result["records"]:
        if row.get("license_eligible") is not True or row.get("training_eligible") is not False: raise ValueError("SOURCE_EXPORT_REVIEW_REQUIRED")
        rows.append({key: row[key] for key in keys})
    return rows
