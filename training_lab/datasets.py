"""Role-separated owned data preparation and QA; never trains a model or fetches data."""
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
from . import integrations
from .contracts import canonical, digest, fields, identifier, loads, read, skill_identifier
from .data import LICENSES
from .storage import atomic
from .data_science import is_plan_prompt, parse_plan_prompt, practice_plans, validate_practice, variable_part
from .dataset_fixtures import REVISION, TOPICS, controller_cases, development_tasks, student_cases

VERSION = "2.0.0"
ROLES = {"student", "controller"}
SPLITS = {"train", "development", "protected", "diagnostic"}
_SECRET = re.compile(r"(?i)(BEGIN [^-\n]*PRIVATE KEY|\b(?:sk-|ghp_|github_pat_|ak_athena_)[A-Za-z0-9_-]{12,}|(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)\s*[=:]\s*['\"]?[A-Za-z0-9_/+.-]{10,})")


def _load(value): return read(value) if isinstance(value, (str, Path)) else value
def _sha(text): return hashlib.sha256(text.encode()).hexdigest()
def _normalize(text): return re.sub(r"\s+", " ", text.strip()).casefold()


def _no_secrets(value):
    if _SECRET.search(canonical(value)): raise ValueError("DATASET_SECRET_REFUSED")


def _finite(value):
    if type(value) is float and not math.isfinite(value): raise ValueError("DATASET_NONFINITE_VALUE")
    if isinstance(value, dict):
        for child in value.values(): _finite(child)
    elif isinstance(value, list):
        for child in value: _finite(child)


def _fingerprints(prompt, answer):
    return {"prompt_hash": _sha(_normalize(prompt)), "answer_hash": _sha(re.sub(r"\s+", "", answer)),
            "content_hash": digest([_normalize(prompt), _normalize(answer)])}


def _decision(topic, facts, budget):
    """Reviewed deterministic teaching oracle, not a learned causal diagnosis."""
    if topic == "fit_diagnosis":
        if not facts["finite"]: return "reject"
        return "approve" if facts["samples"] >= 32 and facts["train_trend"] == "decreasing" and facts["development_trend"] in {"increasing", "decreasing"} else "request_evidence"
    if topic == "informative_diagnostics":
        if not facts["independent"]: return "reject"
        return "approve" if facts["samples"] >= 32 and facts["checker_stable"] and facts["isolation_available"] else "request_evidence"
    if topic == "targeted_curriculum":
        if not facts["permitted"] or facts["family_overlap"] or facts["verified_records"] < 1: return "reject"
        return "approve" if facts["samples"] >= 32 and facts["gap"] > 0 else "request_evidence"
    if topic == "comparable_measurements":
        if not all(facts[k] for k in ("correct", "same_protocol", "same_hardware")) or facts["units"] != "seconds": return "reject"
        return "approve" if facts["measurements"] >= 3 else "request_evidence"
    if topic == "adapter_compatibility":
        if facts["format"] != "safetensors" or not facts["modules_supported"] or not 1 <= facts["rank"] <= 16: return "reject"
        return "approve" if facts["tokenizer_available"] and facts["architecture_known"] else "request_evidence"
    if topic == "resource_planning":
        if not facts["gpu_available"] or facts["oom"] or facts["requested_steps"] > budget["max_steps"]: return "reject"
        if facts["measured_peak"] is None or facts["step_seconds"] is None: return "request_evidence"
        return "reject" if facts["measured_peak"] > budget["max_memory_bytes"] or facts["step_seconds"]*facts["requested_steps"] > budget["max_seconds"] else "approve"
    if topic == "data_vs_evaluator":
        if not facts["licensed"] or not facts["schema_valid"] or facts["answer_truncated"]: return "reject"
        return "approve" if facts["judge_available"] and facts["labels_known"] else "request_evidence"
    if topic == "retention_regressions":
        if not facts["same_protocol"] or facts["budget_exhausted"]: return "reject"
        if facts["retention_delta"] is None or facts["samples"] < 32: return "request_evidence"
        return "reject" if facts["retention_delta"] < 0 else "approve"
    if topic == "proposal_validation": return "approve" if all(facts[k] is True for k in ("evidence_complete", "supported_action", "path_allowed", "within_budget", "known_fields")) else "reject"
    if topic == "outcome_iteration":
        if not facts["paired"] or not facts["equal_budget"] or not facts["denominators_valid"] or facts["delta"] < 0: return "reject"
        return "approve" if facts["delta"] > 0 and facts["retention_known"] else "request_evidence"
    raise ValueError("UNSUPPORTED_CONTROLLER_TOPIC")


def validate_controller_target(scenario, answer):
    _finite(scenario); _no_secrets(scenario)
    if isinstance(scenario, dict) and set(scenario) == {"allowed", "evidence"}:
        choices = validate_practice(scenario, answer); _finite(choices); _no_secrets(choices)
        return {"method":"controller-rule-v1", "status":"accepted", "target_hash":_sha(canonical(choices)), "hypothetical":True}
    fields(scenario, ("topic","objective","facts","evidence_ids","required_evidence_ids","allowed_actions","budget","supported_adapter_modules","max_rank","hypothetical"))
    fact_types = {
      "fit_diagnosis":{"train_trend":str,"development_trend":str,"samples":int,"finite":bool},
      "informative_diagnostics":{"samples":int,"independent":bool,"checker_stable":bool,"isolation_available":bool},
      "targeted_curriculum":{"samples":int,"gap":(int,float),"verified_records":int,"permitted":bool,"family_overlap":bool},
      "comparable_measurements":{"correct":bool,"same_protocol":bool,"same_hardware":bool,"units":str,"measurements":int},
      "adapter_compatibility":{"format":str,"modules_supported":bool,"rank":int,"tokenizer_available":bool,"architecture_known":bool},
      "resource_planning":{"gpu_available":bool,"measured_peak":(int,type(None)),"step_seconds":(int,float,type(None)),"requested_steps":int,"oom":bool},
      "data_vs_evaluator":{"licensed":bool,"schema_valid":bool,"judge_available":bool,"labels_known":bool,"answer_truncated":bool},
      "retention_regressions":{"retention_delta":(int,float,type(None)),"same_protocol":bool,"budget_exhausted":bool,"samples":int},
      "proposal_validation":{"evidence_complete":bool,"supported_action":bool,"path_allowed":bool,"within_budget":bool,"known_fields":bool},
      "outcome_iteration":{"paired":bool,"delta":(int,float),"equal_budget":bool,"retention_known":bool,"denominators_valid":bool}}
    if scenario.get("topic") not in fact_types: raise ValueError("UNSUPPORTED_CONTROLLER_TOPIC")
    expected = fact_types[scenario["topic"]]; fields(scenario["facts"], expected)
    for key, kind in expected.items():
        if type(scenario["facts"][key]) not in (kind if isinstance(kind, tuple) else (kind,)): raise ValueError("INVALID_CONTROLLER_DIAGNOSTIC_TYPE")
    for key in ("samples","measurements","verified_records","requested_steps"):
        if key in scenario["facts"] and scenario["facts"][key] < 0: raise ValueError("INVALID_CONTROLLER_DIAGNOSTIC_VALUE")
    for key in ("gap","retention_delta","delta"):
        if key in scenario["facts"] and scenario["facts"][key] is not None and not -1 <= scenario["facts"][key] <= 1: raise ValueError("INVALID_CONTROLLER_DIAGNOSTIC_VALUE")
    for key in ("evidence_ids","required_evidence_ids","allowed_actions","supported_adapter_modules"):
        value=scenario[key]
        if not isinstance(value,list) or not value or any(not isinstance(v,str) for v in value) or len(value)!=len(set(value)): raise ValueError("INVALID_CONTROLLER_SCENARIO_IDS")
    if type(scenario["max_rank"]) is not int or not 1 <= scenario["max_rank"] <= 16: raise ValueError("INVALID_CONTROLLER_ADAPTER")
    fields(scenario["budget"],("max_steps","max_tokens","max_seconds","max_memory_bytes"))
    for key, limit in {"max_steps":1000,"max_tokens":1000000,"max_seconds":3600,"max_memory_bytes":8589934592}.items():
        value = scenario["budget"].get(key)
        if type(value) is not int or not 0 < value <= limit: raise ValueError("INVALID_CONTROLLER_ENVELOPE")
    target = loads(answer) if isinstance(answer, str) else answer
    fields(target, ("decision", "action", "evidence_ids", "budget", "hyperparameters", "rationale", "expected_outcome"))
    _finite(target); _no_secrets(target)
    if scenario.get("hypothetical") is not True or scenario.get("topic") not in TOPICS: raise ValueError("HYPOTHETICAL_CONTROLLER_SCENARIO_REQUIRED")
    if target["decision"] != _decision(scenario["topic"], scenario["facts"], scenario["budget"]): raise ValueError("INVALID_CONTROLLER_DECISION")
    action = {"approve":"bounded_train", "reject":"reject_plan", "request_evidence":"request_tests"}[target["decision"]]
    if target["action"] != action or action not in scenario["allowed_actions"]: raise ValueError("UNSUPPORTED_CONTROLLER_ACTION")
    if not isinstance(target["evidence_ids"], list) or not target["evidence_ids"] or set(target["evidence_ids"])-set(scenario["evidence_ids"]) or set(scenario["required_evidence_ids"])-set(target["evidence_ids"]):
        raise ValueError("MISSING_CONTROLLER_EVIDENCE")
    fields(target["budget"], scenario["budget"])
    for key, maximum in scenario["budget"].items():
        value = target["budget"][key]
        if type(value) not in {int, float} or not math.isfinite(value) or not 0 < value <= maximum: raise ValueError("CONTROLLER_BUDGET_EXCEEDED")
    hp = target["hyperparameters"]; fields(hp, ("rank", "target_modules", "sequence_length"))
    if type(hp["rank"]) is not int or not 1 <= hp["rank"] <= scenario["max_rank"]: raise ValueError("INVALID_CONTROLLER_ADAPTER")
    if not isinstance(hp["target_modules"], list) or not hp["target_modules"] or set(hp["target_modules"])-set(scenario["supported_adapter_modules"]): raise ValueError("INVALID_CONTROLLER_ADAPTER")
    if type(hp["sequence_length"]) is not int or not 16 <= hp["sequence_length"] <= 2048: raise ValueError("INVALID_CONTROLLER_SEQUENCE")
    if not isinstance(target["rationale"], str) or not 1 <= len(target["rationale"]) <= 1000: raise ValueError("INVALID_CONTROLLER_RATIONALE")
    if target["expected_outcome"] != {"status":"unknown", "hypothetical":True}: raise ValueError("HYPOTHETICAL_OUTCOME_REQUIRED")
    return {"method":"controller-rule-v1", "status":"accepted", "target_hash":_sha(canonical(target)), "hypothetical":True}


def _scenario(prompt):
    try:
        if is_plan_prompt(prompt): return parse_plan_prompt(prompt)
        return loads(prompt.split("\n", 1)[1])
    except (ValueError, IndexError, TypeError) as error: raise ValueError("CONTROLLER_SCENARIO_REQUIRED") from error


def _codejudge_positive(record):
    from codejudge.reporting import validate_report
    from codejudge.isolation import REQUIRED_GUARANTEES
    verification = record["verification"]; report = verification.get("report")
    if verification["method"] != "codejudge" or verification["status"] != "accepted" or not isinstance(report, dict): raise ValueError("INDEPENDENT_CODEJUDGE_ACCEPTANCE_REQUIRED")
    validate_report(report)
    if report["source_hash"] != _sha(record["answer"]) or report["status"] != "completed" or not report["test_results"] or any(t["run"]["verdict"] != "accepted" for t in report["test_results"]):
        raise ValueError("INDEPENDENT_CODEJUDGE_ACCEPTANCE_REQUIRED")
    isolation = verification.get("isolation") or {}
    if isolation.get("available") is not True or not REQUIRED_GUARANTEES <= set(isolation.get("guarantees", [])) or isolation.get("runner") in {None,"","none"}:
        raise ValueError("VERIFIED_STUDENT_ISOLATION_REQUIRED")


def tokenizer_qa(records, tokenizer=None, sequence_length=2048, role="student"):
    from .formatting import FORMAT, answer_ids, prompt_ids
    if type(sequence_length) is not int or not 16 <= sequence_length <= 8192: raise ValueError("INVALID_SEQUENCE_LENGTH")
    if tokenizer is None:
        return {"status":"unavailable", "reason":"TOKENIZER_NOT_SUPPLIED", "format":FORMAT, "checked_records":0, "errors":[]}
    observations, errors = [], []
    for record in records:
        try:
            prefix = prompt_ids(tokenizer, record["prompt"], role)
            answer = answer_ids(tokenizer, record["answer"])
            if not isinstance(prefix, list) or not isinstance(answer, list) or not answer or any(type(v) is not int or v < 0 for v in prefix+answer): raise ValueError("INVALID_TOKENIZER_OUTPUT")
            if len(prefix)+len(answer) > sequence_length: raise ValueError("TOKEN_TRUNCATION")
            labels = [-100]*len(prefix)+answer
            if not all(v == -100 for v in labels[:len(prefix)]) or labels[len(prefix):] != answer: raise ValueError("ANSWER_MASK_INVALID")
            observations.append({"id":record["id"], "prompt_tokens":len(prefix), "answer_tokens":len(answer), "total_tokens":len(labels), "answer_mask_checked":True})
        except (KeyError, TypeError, ValueError) as error: errors.append({"id":record["id"], "code":str(error) if isinstance(error, ValueError) else "INVALID_TOKENIZER_OUTPUT"})
    return {"status":"passed" if not errors else "failed", "format":FORMAT, "chat_template":"used" if getattr(tokenizer,"chat_template",None) else "not_available",
            "tokenizer_kind":"synthetic_fixture" if getattr(tokenizer,"is_test_fixture",False) else "explicit_supplied_tokenizer",
            "tokenizer_identity":getattr(tokenizer,"name_or_path",None),
            "production_compatibility_established":not getattr(tokenizer,"is_test_fixture",False) and bool(getattr(tokenizer,"name_or_path",None)),
            "checked_records":len(observations), "max_sequence_length":sequence_length, "records":observations, "errors":errors}


def _shingles(text):
    tokens = re.findall(r"[a-zA-Z_]+|\d+", _normalize(text))
    return {tuple(tokens[i:i+5]) for i in range(max(1, len(tokens)-4))}


def _solution_shape(answer):
    """The program with its own names erased, or None if it does not parse."""
    try: tree = ast.parse(answer)
    except SyntaxError: return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in {"input","print","len","range","int","map","set","sorted"}: node.id = "variable"
    return ast.dump(tree)


def _qa_pairs(records, protected):
    rows = [r for r in records+protected if r["split"] != "diagnostic"]
    exact = near = 0; shingles = [_shingles(variable_part(r["prompt"])) for r in rows]
    shapes = [_solution_shape(r["answer"]) if r["role"] == "student" and r["answer"] else None for r in rows]
    for i, left in enumerate(rows):
        for j, right in enumerate(rows[i+1:], i+1):
            cross = left["split"] != right["split"]
            exact_pair = False
            if left["family"] == right["family"] and cross: raise ValueError("TASK_FAMILY_SPLIT_CONTAMINATION")
            if left.get("source",{}).get("origin_id") and left["source"]["origin_id"] == right.get("source",{}).get("origin_id") and cross:
                raise ValueError("SOURCE_PROVENANCE_SPLIT_CONTAMINATION")
            if left["deduplication"]["prompt_hash"] == right["deduplication"]["prompt_hash"] or left["deduplication"]["content_hash"] == right["deduplication"]["content_hash"]:
                exact_pair = True
                if cross: raise ValueError("EXACT_DUPLICATE_SPLIT_CONTAMINATION")
            a, b = shingles[i], shingles[j]
            similarity = len(a & b)/len(a | b) if a | b else 1.0
            if left["role"] == "student" and right["role"] == "student" and left["answer"] and right["answer"]:
                if left["deduplication"]["answer_hash"] == right["deduplication"]["answer_hash"]:
                    exact_pair = True
                    if cross: raise ValueError("EXACT_SOLUTION_SPLIT_CONTAMINATION")
                if cross and shapes[i] is not None and shapes[i] == shapes[j]: raise ValueError("TRANSFORMED_SOLUTION_SPLIT_CONTAMINATION")
            if similarity >= .9:
                near += 1
                if cross: raise ValueError("NEAR_DUPLICATE_SPLIT_CONTAMINATION")
            exact += int(exact_pair)
    pairs = len(rows)*(len(rows)-1)//2
    return {"compared_pairs":pairs,"exact_duplicate_pairs":exact,"exact_duplicate_ratio":exact/pairs if pairs else 0.0,
            "near_duplicate_pairs":near,"near_duplicate_ratio":near/pairs if pairs else 0.0,"near_duplicate_threshold":.9,
            "method":"normalized text + 5-token shingles; student identifier-normalized Python AST"}


def validate_dataset(dataset_or_path, *, role=None, protected=None, tokenizer=None, sequence_length=2048):
    dataset = _load(dataset_or_path)
    from codejudge.reporting import validate
    validate(dataset, read(Path(__file__).parent/"schemas/dataset.schema.json"))
    fields(dataset, ("schema_version","dataset_id","role","records"))
    if dataset["schema_version"] != VERSION or dataset["role"] not in ROLES or role is not None and dataset["role"] != role: raise ValueError("DATASET_ROLE_OR_VERSION_MISMATCH")
    identifier(dataset["dataset_id"])
    if not isinstance(dataset["records"], list) or not 1 <= len(dataset["records"]) <= 4096: raise ValueError("INVALID_DATASET_SIZE")
    _finite(dataset); _no_secrets(dataset)
    protected_data = _load(protected) if protected is not None else None
    if protected_data is not None:
        validate(protected_data, read(Path(__file__).parent/"schemas/dataset.schema.json"))
        _finite(protected_data); _no_secrets(protected_data)
        if protected_data["role"] != dataset["role"] or any(r["split"] != "protected" or r["training_eligible"] for r in protected_data["records"]):
            raise ValueError("INVALID_PROTECTED_DATASET")
    protected_rows = protected_data["records"] if protected_data is not None else []
    ids = set(); eligible = []
    for record in dataset["records"]+protected_rows:
        fields(record, ("id","role","family","split","prompt","answer","task","skill_ids","source","verification","training_eligible","deduplication"))
        for key in ("id","family"): identifier(record[key])
        if record["id"] in ids: raise ValueError("DUPLICATE_DATASET_RECORD")
        ids.add(record["id"])
        if record["role"] != dataset["role"] or record["split"] not in SPLITS: raise ValueError("DATASET_ROLE_OR_SPLIT_MISMATCH")
        if record["split"] == "protected" and record in dataset["records"]: raise ValueError("PROTECTED_CONTENT_IN_TRAINING_ROOT")
        if type(record["training_eligible"]) is not bool: raise ValueError("INVALID_ELIGIBILITY")
        if not isinstance(record["prompt"], str) or not 1 <= len(record["prompt"]) <= 16384 or not isinstance(record["answer"], str) or len(record["answer"]) > 8192: raise ValueError("INVALID_DATASET_TEXT")
        if not isinstance(record["skill_ids"], list) or not record["skill_ids"]: raise ValueError("SKILLS_REQUIRED")
        for skill in record["skill_ids"]: skill_identifier(skill)
        source = record["source"]; fields(source, ("kind","origin_id","revision","license","attribution","hypothetical","third_party_output"))
        identifier(source["origin_id"])
        if source["license"] not in LICENSES or not source["revision"] or not source["attribution"]: raise ValueError("LICENSE_OR_PROVENANCE_REQUIRED")
        if source["kind"] != "owned_synthetic" or source["hypothetical"] is not True or source["third_party_output"] is not False: raise ValueError("UNREVIEWED_SOURCE_REFUSED")
        if record["deduplication"] != _fingerprints(record["prompt"], record["answer"]): raise ValueError("DEDUPLICATION_HASH_MISMATCH")
        if record["training_eligible"]:
            if record["split"] not in {"train","development"} or not record["answer"]: raise ValueError("INELIGIBLE_POSITIVE_TARGET")
            if record["role"] == "student": _codejudge_positive(record)
            else:
                scenario = _scenario(record["prompt"])
                if scenario != record["task"]["scenario"]: raise ValueError("CONTROLLER_SCENARIO_MISMATCH")
                checked = validate_controller_target(scenario, record["answer"])
                if record["verification"] != checked: raise ValueError("CONTROLLER_VERIFICATION_MISMATCH")
            eligible.append(record)
    pair_qa = _qa_pairs(dataset["records"], protected_rows)
    tokens = tokenizer_qa(eligible, tokenizer, sequence_length, dataset["role"])
    split_counts = Counter(r["split"] for r in eligible)
    ready = split_counts["train"] > 0 and split_counts["development"] > 0
    return {"status":"ready_for_export" if ready and tokens["status"] != "failed" else "blocked", "role":dataset["role"], "dataset_hash":digest(dataset),
            "records":len(dataset["records"]), "eligible_records":len(eligible), "eligible_splits":dict(split_counts),
            "protected_records":len(protected_rows), "deduplication":pair_qa, "tokenization":tokens,
            "ready_for_export":ready and tokens["status"] != "failed", "ready_for_training":ready and tokens["status"] == "passed" and tokens.get("production_compatibility_established",False),
            "limitations":["Small owned hypothetical corpus; not measured model performance.", "No tokenizer compatibility is claimed without a supplied tokenizer.",
                            "Lexical/AST duplicate checks do not prove semantic independence; task families require review."]}


def dataset_manifest(dataset_or_path):
    dataset = _load(dataset_or_path); validate_dataset(dataset)
    counts = Counter(r["split"] for r in dataset["records"]); per_skill = {}
    for record in dataset["records"]:
        for skill in record["skill_ids"]:
            per_skill.setdefault(skill, Counter())[record["split"]] += 1
    return {"schema_version":VERSION,"dataset_id":dataset["dataset_id"],"role":dataset["role"],"hash":digest(dataset),
            "records":len(dataset["records"]),"splits":dict(counts),"eligible_records":sum(r["training_eligible"] for r in dataset["records"]),
            "per_skill":{k:dict(v) for k,v in sorted(per_skill.items())},"licenses":dict(Counter(r["source"]["license"] for r in dataset["records"])),
            "source_revision":REVISION,"source_kind":"owned_synthetic","hypothetical":True}


def _write_new(path, value):
    if path.is_symlink() or any(p.is_symlink() for p in path.parents): raise ValueError("SYMLINK_REFUSED")
    if path.exists():
        if read(path) != json.loads(canonical(value)): raise ValueError("DATASET_OUTPUT_EXISTS")
    else: atomic(path, value)


def export_dataset(dataset_or_path, destination, *, role, protected=None, tokenizer=None, sequence_length=2048):
    dataset = _load(dataset_or_path); qa = validate_dataset(dataset, role=role, protected=protected, tokenizer=tokenizer, sequence_length=sequence_length)
    if not qa["ready_for_export"]: raise ValueError("DATASET_NOT_READY_FOR_EXPORT")
    destination = Path(destination).resolve(); records = []; verification = {}
    for row in dataset["records"]:
        if not row["training_eligible"]: continue
        record = {"id":row["id"],"family":row["family"],"split":"validation" if row["split"] == "development" else "train",
                  "prompt":row["prompt"],"answer":row["answer"],"license":row["source"]["license"],"source_revision":row["source"]["revision"],
                  "verified":True,"training_eligible":True,"skill_ids":row["skill_ids"]}
        if role == "student":
            report_path = destination.parent/"reports"/(row["id"]+".json"); _write_new(report_path, row["verification"]["report"])
            record["verification_report"] = report_path.relative_to(destination.parent).as_posix()
        records.append(record); verification[row["id"]] = row["verification"]
    exported = {"schema_version":"1.0.0","role":role,"records":records}
    manifest = {"schema_version":VERSION,"role":role,"hash":digest(exported),"source_hash":digest(dataset),"records":len(records),
                "splits":dict(Counter(r["split"] for r in records)),"verification":verification,"source_manifest":dataset_manifest(dataset),"qa":qa}
    protected_rows = _load(protected)["records"] if protected is not None else []
    manifest["excluded_protected_families"] = sorted({r["family"] for r in protected_rows})
    manifest["excluded_protected_prompt_hashes"] = sorted({r["deduplication"]["prompt_hash"] for r in protected_rows})
    _write_new(destination, exported); sidecar = destination.with_name(destination.name+".manifest.json"); _write_new(sidecar, manifest)
    return {"path":str(destination),"manifest_path":str(sidecar),"hash":manifest["hash"],"role":role,"records":len(records),
            "ready_for_training":qa["ready_for_training"],"tokenization":qa["tokenization"]}


def validate_export(path, *, role, tokenizer=None, sequence_length=2048):
    path = Path(path); exported = read(path); fields(exported, ("schema_version","role","records"))
    if role not in ROLES or exported["role"] != role or exported["schema_version"] != "1.0.0": raise ValueError("DATASET_ROLE_OR_VERSION_MISMATCH")
    manifest = read(path.with_name(path.name+".manifest.json"))
    if manifest["role"] != role or manifest["hash"] != digest(exported): raise ValueError("DATASET_EXPORT_HASH_MISMATCH")
    if not exported["records"]: raise ValueError("EMPTY_DATASET_EXPORT")
    families, ids = {}, set()
    for row in exported["records"]:
        fields(row, ("id","family","split","prompt","answer","license","source_revision","verified","training_eligible","skill_ids"), ("verification_report",))
        if row["id"] in ids or row["split"] not in {"train","validation"} or row["license"] not in LICENSES or row["verified"] is not True or row["training_eligible"] is not True: raise ValueError("INVALID_SFT_EXPORT_RECORD")
        for key in ("id","family"): identifier(row[key])
        if row["family"] in manifest.get("excluded_protected_families",[]) or _sha(_normalize(row["prompt"])) in manifest.get("excluded_protected_prompt_hashes",[]): raise ValueError("PROTECTED_CONTENT_IN_SFT_EXPORT")
        ids.add(row["id"])
        if row["family"] in families and families[row["family"]] != row["split"]: raise ValueError("TASK_FAMILY_SPLIT_CONTAMINATION")
        families[row["family"]] = row["split"]
        if role == "controller":
            checked = validate_controller_target(_scenario(row["prompt"]), row["answer"])
            if manifest["verification"].get(row["id"]) != checked: raise ValueError("CONTROLLER_VERIFICATION_MISMATCH")
        else:
            if "verification_report" not in row: raise ValueError("INDEPENDENT_CODEJUDGE_ACCEPTANCE_REQUIRED")
            from .contracts import beneath
            report = read(beneath(path.parent, row["verification_report"]))
            verification = manifest["verification"][row["id"]]
            if report != verification["report"]: raise ValueError("VERIFICATION_REPORT_CHANGED")
            _codejudge_positive({"answer":row["answer"],"verification":verification})
    _finite(exported); _no_secrets(exported)
    tokens = tokenizer_qa(exported["records"], tokenizer, sequence_length, role)
    splits = Counter(r["split"] for r in exported["records"])
    if type(manifest["records"]) is not int or manifest["records"] != len(ids) or manifest["splits"] != dict(splits): raise ValueError("DATASET_EXPORT_COUNT_MISMATCH")
    _qa_pairs([dict(r,role=role,deduplication=_fingerprints(r["prompt"],r["answer"])) for r in exported["records"]],[])
    return {"status":"validated" if tokens["status"] != "failed" else "blocked","role":role,"hash":digest(exported),"records":len(ids),"splits":dict(splits),
            "tokenization":tokens,"ready_for_training":set(splits)=={"train","validation"} and tokens["status"] == "passed" and tokens.get("production_compatibility_established",False)}


def _source(origin_id): return {"kind":"owned_synthetic","origin_id":origin_id,"revision":REVISION,"license":"owned","attribution":"ATHENA data-factory authors, AI-assisted", "hypothetical":True,"third_party_output":False}


def _record(case, role, *, answer=None, verification=None, eligible=False):
    text = case["answer"] if answer is None else answer
    return {"id":case["id"],"role":role,"family":case["family"],"split":case["split"],"prompt":case["prompt"],"answer":text or "",
            "task":{"objective":case.get("scenario",{}).get("objective",case["prompt"]),"constraints":{},**({"scenario":case["scenario"]} if role=="controller" else {})},
            "skill_ids":["engineering."+case["topic"]] if role=="controller" else case["skill_ids"],"source":_source(case["family"]),
            "verification":verification or {"method":"unverified","status":"unavailable","report":None,"isolation":None},
            "training_eligible":eligible,"deduplication":_fingerprints(case["prompt"],text or "")}


def prepare_demo(data_root, protected_root, *, runner=None, tokenizer=None, sequence_length=2048):
    data_root, protected_root = Path(data_root).resolve(), Path(protected_root).resolve()
    if data_root.is_relative_to(protected_root) or protected_root.is_relative_to(data_root): raise ValueError("PROTECTED_ROOT_MUST_BE_SEPARATE")
    controller, protected_controller, diagnostics = [], [], []
    for case in controller_cases():
        verified = validate_controller_target(case["scenario"],case["answer"])
        record = _record(case,"controller",verification=verified,eligible=case["split"]!="protected")
        if case["split"] == "protected":
            protected_controller.append(record); scenario=case["scenario"]
            diagnostics.append({"id":case["id"],"family":case["family"],"prompt":case["prompt"],"evidence_ids":scenario["evidence_ids"],
                                "allowed_actions":scenario["allowed_actions"],"budget":scenario["budget"],"required_evidence_ids":scenario["required_evidence_ids"],
                                "expected_decision":case["expected_decision"],"fixture":True})
        else: controller.append(record)
    planning = []
    for case in practice_plans():  # Same format as live planning; six cases stay out of training.
        if case["split"] == "heldout": planning.append({"id":case["id"],"family":case["family"],**case["scenario"]}); continue
        controller.append(_record(case,"controller",verification=validate_controller_target(case["scenario"],case["answer"]),eligible=True))
    student, protected_student, student_diagnostics = [], [], []
    capability = runner.capability() if runner is not None else None
    if capability is not None and capability.available:
        from codejudge.isolation import isolation_reason
        if isolation_reason(runner): raise ValueError("STUDENT_ISOLATION_UNVERIFIED")
    for case in student_cases():
        problem = {"schema_version":"1.0.0","language":"python","tests":case["tests"]}
        if case["split"] == "protected":
            protected_student.append(_record(case,"student",answer="",eligible=False))
            student_diagnostics.append({"id":case["id"],"family":case["family"],"prompt":case["prompt"],"skill_ids":case["skill_ids"],"license":"owned","problem":problem})
            continue
        record = _record(case,"student")
        if capability is not None and capability.available:
            from codejudge import SourceUnit, AnalysisRequest, analyze
            from codejudge.judging import ProblemSpec, judge
            from dataclasses import asdict
            source=SourceUnit("owned-reference.py","python",_sha(case["answer"]),"utf-8",case["answer"])
            report=judge(source,ProblemSpec.from_dict(problem),analyze(AnalysisRequest(source)),authorized=True,runner=runner).to_dict()
            available = report["status"]=="completed" and bool(report["test_results"]) and all(t["run"]["verdict"]=="accepted" for t in report["test_results"])
            record["verification"]={"method":"codejudge","status":"accepted" if available else "rejected","report":report,
                                    "isolation":dict(asdict(capability),guarantees=sorted(capability.guarantees))}
            record["training_eligible"]=available
        student.append(record)
    # Preserve intentionally wrong attempts, never as positive labels.
    for index, base in enumerate(student[:2]):
        negative=json.loads(canonical(base));negative["id"]+="-negative";negative["split"]="diagnostic";negative["answer"]="print(0)\n"
        negative["training_eligible"]=False;negative["verification"]={"method":"unverified","status":"rejected","report":None,"isolation":None}
        negative["deduplication"]=_fingerprints(negative["prompt"],negative["answer"]);student.append(negative)
    cset={"schema_version":VERSION,"dataset_id":"owned-controller-v1","role":"controller","records":controller}
    sset={"schema_version":VERSION,"dataset_id":"owned-student-v1","role":"student","records":student}
    cp={"schema_version":VERSION,"dataset_id":"owned-controller-protected-v1","role":"controller","records":protected_controller}
    sp={"schema_version":VERSION,"dataset_id":"owned-student-protected-v1","role":"student","records":protected_student}
    cqa=validate_dataset(cset,protected=cp,tokenizer=tokenizer,sequence_length=sequence_length)
    sqa=validate_dataset(sset,protected=sp,tokenizer=tokenizer,sequence_length=sequence_length)
    for role, source in (("controller",cset),("student",sset)): _write_new(data_root/role/"source.json",source)
    _write_new(protected_root/"controller_records.json",cp);_write_new(protected_root/"student_records.json",sp)
    _write_new(protected_root/"controller_diagnostics.json",{"schema_version":"1.0.0","role":"controller","split":"protected_diagnostic","tasks":diagnostics,"planning":planning})
    _write_new(protected_root/"student_diagnostics.json",{"schema_version":"1.0.0","tasks":student_diagnostics})
    development={"schema_version":"1.0.0","tasks":development_tasks()}
    if {t["family"] for t in development["tasks"]} & {r["family"] for r in student+protected_student}: raise ValueError("DEVELOPMENT_FAMILY_LEAKAGE")
    _write_new(protected_root/"student_development.json",development)
    ce=export_dataset(cset,data_root/"controller/export.json",role="controller",protected=cp,tokenizer=tokenizer,sequence_length=sequence_length) if cqa["ready_for_export"] else None
    se=export_dataset(sset,data_root/"student/export.json",role="student",protected=sp,tokenizer=tokenizer,sequence_length=sequence_length) if sqa["ready_for_export"] else None
    manifest={"schema_version":VERSION,"source_revision":REVISION,"source_kind":"owned_synthetic","hypothetical":True,
              "controller":dict(dataset_manifest(cset),qa=cqa,export=ce,protected_count=len(protected_controller),protected_hash=digest(cp)),
              "student":dict(dataset_manifest(sset),qa=sqa,export=se,protected_count=len(protected_student),protected_hash=digest(sp)),
              "student_development":{"tasks":len(development["tasks"]),"hash":digest(development),"use":"iterative_development_only"},
              "protected_root":str(protected_root),"limitations":["No real model training performed.","Controller scenarios are hypothetical and deterministic, not measured model outcomes.",
              "Unverified student reference solutions remain diagnostic-only until independently accepted by a verified isolated CodeJudge runner."]}
    _write_new(data_root/"manifest.json",manifest)
    return manifest
