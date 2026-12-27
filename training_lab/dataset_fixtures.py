"""Owned, deterministic hypothetical teaching exercises; no provider outputs."""
import json

REVISION = "athena-owned-data-factory-v2"
TOPICS = (
    "fit_diagnosis", "informative_diagnostics", "targeted_curriculum", "comparable_measurements",
    "adapter_compatibility", "resource_planning", "data_vs_evaluator", "retention_regressions",
    "proposal_validation", "outcome_iteration")
BUDGET = {"max_steps": 8, "max_tokens": 8192, "max_seconds": 300, "max_memory_bytes": 5368709120}
ACTION = {"approve": "bounded_train", "reject": "reject_plan", "request_evidence": "request_tests"}

# Each row is a distinct engineering case family, not a numeric permutation.
# Decisions are independently rechecked from these facts by datasets.py.
CASES = {
 "fit_diagnosis": [
  ("widening_gap", "Check a widening development gap before a short regularized intervention.", {"train_trend":"decreasing","development_trend":"increasing","samples":64,"finite":True}, "approve"),
  ("flat_losses", "Investigate flat training and development losses without asserting a neural cause.", {"train_trend":"flat","development_trend":"flat","samples":64,"finite":True}, "request_evidence"),
  ("both_improve", "Continue a bounded run whose separate development loss is decreasing.", {"train_trend":"decreasing","development_trend":"decreasing","samples":80,"finite":True}, "approve"),
  ("missing_validation", "Request a development split before diagnosing overfitting.", {"train_trend":"decreasing","development_trend":"unknown","samples":0,"finite":True}, "request_evidence"),
  ("nonfinite_loss", "Stop optimization when a loss is nonfinite and inspect numerical conditions.", {"train_trend":"invalid","development_trend":"increasing","samples":50,"finite":False}, "reject"),
  ("noisy_few_samples", "Avoid attributing noisy curves from five tasks to model capacity.", {"train_trend":"noisy","development_trend":"noisy","samples":5,"finite":True}, "request_evidence")],
 "informative_diagnostics": [
  ("few_independent_tasks", "Request independent boundary tasks for an uncertain failure slice.", {"samples":8,"independent":True,"checker_stable":True,"isolation_available":True}, "request_evidence"),
  ("no_observations", "Collect actual task outcomes before choosing a coding intervention.", {"samples":0,"independent":True,"checker_stable":True,"isolation_available":True}, "request_evidence"),
  ("copied_tasks", "Reject a diagnostic batch made of copied problem families.", {"samples":64,"independent":False,"checker_stable":True,"isolation_available":True}, "reject"),
  ("checker_disagreement", "Investigate checker disagreement instead of blaming the student.", {"samples":64,"independent":True,"checker_stable":False,"isolation_available":True}, "request_evidence"),
  ("diagnostics_covered", "Choose a small intervention after sufficient independent diagnostics.", {"samples":64,"independent":True,"checker_stable":True,"isolation_available":True}, "approve"),
  ("missing_runner", "Restore isolated execution before converting missing verdicts into evidence.", {"samples":64,"independent":True,"checker_stable":True,"isolation_available":False}, "request_evidence")],
 "targeted_curriculum": [
  ("verified_gap_examples", "Select licensed verified examples for a measured boundary-condition gap.", {"samples":64,"gap":0.25,"verified_records":32,"permitted":True,"family_overlap":False}, "approve"),
  ("uncertain_gap", "Request additional assessments before optimizing a two-task capability estimate.", {"samples":2,"gap":0.5,"verified_records":32,"permitted":True,"family_overlap":False}, "request_evidence"),
  ("unverified_solutions", "Reject generated solutions that have no independent acceptance report.", {"samples":64,"gap":0.3,"verified_records":0,"permitted":True,"family_overlap":False}, "reject"),
  ("no_target_gap", "Assess retention and another slice when the declared target has no measured shortfall.", {"samples":64,"gap":0.0,"verified_records":32,"permitted":True,"family_overlap":False}, "request_evidence"),
  ("denied_training_terms", "Reject curriculum sources whose training permission is denied.", {"samples":64,"gap":0.3,"verified_records":32,"permitted":False,"family_overlap":False}, "reject"),
  ("protected_family_overlap", "Exclude curriculum records sharing a protected diagnostic family.", {"samples":64,"gap":0.3,"verified_records":32,"permitted":True,"family_overlap":True}, "reject")],
 "comparable_measurements": [
  ("matched_correct_timing", "Compare correct programs under the same stated benchmark conditions.", {"correct":True,"same_protocol":True,"same_hardware":True,"units":"seconds","measurements":8}, "approve"),
  ("faster_wrong_program", "Reject the faster candidate after its correctness failure.", {"correct":False,"same_protocol":True,"same_hardware":True,"units":"seconds","measurements":8}, "reject"),
  ("different_machines", "Refuse a speed comparison across unrelated hardware snapshots.", {"correct":True,"same_protocol":True,"same_hardware":False,"units":"seconds","measurements":8}, "reject"),
  ("changed_workloads", "Refuse timing ranks when the input workload changed between branches.", {"correct":True,"same_protocol":False,"same_hardware":True,"units":"seconds","measurements":8}, "reject"),
  ("mixed_time_units", "Reject seconds-versus-milliseconds arithmetic before any normalized score.", {"correct":True,"same_protocol":True,"same_hardware":True,"units":"mixed","measurements":8}, "reject"),
  ("no_runtime_samples", "Request actual timing samples instead of treating static Big-O as measured speed.", {"correct":True,"same_protocol":True,"same_hardware":True,"units":"seconds","measurements":0}, "request_evidence")],
 "adapter_compatibility": [
  ("supported_lora", "Choose supported query/value adapter modules in a bounded rank envelope.", {"format":"safetensors","modules_supported":True,"rank":4,"tokenizer_available":True,"architecture_known":True}, "approve"),
  ("inference_only_gguf", "Reject an inference-only GGUF file as a trainable Transformers checkpoint.", {"format":"gguf","modules_supported":True,"rank":4,"tokenizer_available":True,"architecture_known":True}, "reject"),
  ("unknown_module_names", "Reject an adapter configuration targeting absent model modules.", {"format":"safetensors","modules_supported":False,"rank":4,"tokenizer_available":True,"architecture_known":True}, "reject"),
  ("rank_exceeds_envelope", "Reject rank beyond the operator-reviewed adapter class.", {"format":"safetensors","modules_supported":True,"rank":64,"tokenizer_available":True,"architecture_known":True}, "reject"),
  ("missing_tokenizer", "Resolve the local tokenizer before asserting prompt or mask compatibility.", {"format":"safetensors","modules_supported":True,"rank":4,"tokenizer_available":False,"architecture_known":True}, "request_evidence"),
  ("unknown_architecture", "Request authorized architecture metadata rather than guessing adapter targets.", {"format":"safetensors","modules_supported":True,"rank":4,"tokenizer_available":True,"architecture_known":False}, "request_evidence")],
 "resource_planning": [
  ("measured_safe_smoke", "Plan a tiny continuation inside measured memory and wall-time limits.", {"gpu_available":True,"measured_peak":3221225472,"step_seconds":1.0,"requested_steps":8,"oom":False}, "approve"),
  ("unknown_peak_memory", "Request a bounded memory smoke measurement instead of estimating VRAM from parameter count.", {"gpu_available":True,"measured_peak":None,"step_seconds":1.0,"requested_steps":8,"oom":False}, "request_evidence"),
  ("memory_over_budget", "Reject an intervention whose measured allocator peak exceeds the cap.", {"gpu_available":True,"measured_peak":7516192768,"step_seconds":1.0,"requested_steps":8,"oom":False}, "reject"),
  ("deadline_exceeded", "Reject a step schedule that exceeds the approved training duration.", {"gpu_available":True,"measured_peak":3221225472,"step_seconds":60.0,"requested_steps":8,"oom":False}, "reject"),
  ("prior_allocation_failure", "Stop after an allocation failure and request a newly approved smaller configuration.", {"gpu_available":True,"measured_peak":3221225472,"step_seconds":1.0,"requested_steps":8,"oom":True}, "reject"),
  ("cuda_not_visible", "Do not schedule CUDA training when the worker cannot see a CUDA device.", {"gpu_available":False,"measured_peak":3221225472,"step_seconds":1.0,"requested_steps":8,"oom":False}, "reject")],
 "data_vs_evaluator": [
  ("valid_data_and_judge", "Proceed only after both dataset and judge checks have passed.", {"licensed":True,"schema_valid":True,"judge_available":True,"labels_known":True,"answer_truncated":False}, "approve"),
  ("isolation_missing", "Record an evaluator outage as unavailable, not a failed coding attempt.", {"licensed":True,"schema_valid":True,"judge_available":False,"labels_known":True,"answer_truncated":False}, "request_evidence"),
  ("license_unknown", "Block export until source training rights are resolved.", {"licensed":False,"schema_valid":True,"judge_available":True,"labels_known":True,"answer_truncated":False}, "reject"),
  ("malformed_record", "Reject malformed training records before invoking an optimizer.", {"licensed":True,"schema_valid":False,"judge_available":True,"labels_known":True,"answer_truncated":False}, "reject"),
  ("uncertain_labels", "Request independent label verification before using a target solution.", {"licensed":True,"schema_valid":True,"judge_available":True,"labels_known":False,"answer_truncated":False}, "request_evidence"),
  ("masked_entire_answer", "Reject a sequence configuration that drops every answer token.", {"licensed":True,"schema_valid":True,"judge_available":True,"labels_known":True,"answer_truncated":True}, "reject")],
 "retention_regressions": [
  ("retention_checked", "Review a candidate with paired improvement and no observed retention loss.", {"retention_delta":0.0,"same_protocol":True,"budget_exhausted":False,"samples":64}, "approve"),
  ("old_skill_regressed", "Reject promotion when a previously learned capability regressed.", {"retention_delta":-0.25,"same_protocol":True,"budget_exhausted":False,"samples":64}, "reject"),
  ("retention_unmeasured", "Request a retention suite before claiming the old capabilities were preserved.", {"retention_delta":None,"same_protocol":True,"budget_exhausted":False,"samples":64}, "request_evidence"),
  ("retention_protocol_changed", "Reject a retention comparison made with changed decoding conditions.", {"retention_delta":0.0,"same_protocol":False,"budget_exhausted":False,"samples":64}, "reject"),
  ("intervention_cap_used", "Stop iteration after the approved intervention budget is exhausted.", {"retention_delta":0.0,"same_protocol":True,"budget_exhausted":True,"samples":64}, "reject"),
  ("wide_retention_uncertainty", "Request more independent retention evidence for a tiny sample.", {"retention_delta":0.0,"same_protocol":True,"budget_exhausted":False,"samples":3}, "request_evidence")],
 "proposal_validation": [
  ("valid_bounded_plan", "Accept only a complete plan within the immutable operator envelope.", {"evidence_complete":True,"supported_action":True,"path_allowed":True,"within_budget":True,"known_fields":True}, "approve"),
  ("invented_evidence", "Reject a plan that cites evidence IDs which do not exist.", {"evidence_complete":False,"supported_action":True,"path_allowed":True,"within_budget":True,"known_fields":True}, "reject"),
  ("unsupported_arch_mutation", "Reject an unsupported model-structure mutation rather than approximating it.", {"evidence_complete":True,"supported_action":False,"path_allowed":True,"within_budget":True,"known_fields":True}, "reject"),
  ("path_outside_scope", "Reject a plan attempting to write beyond authorized candidate artifacts.", {"evidence_complete":True,"supported_action":True,"path_allowed":False,"within_budget":True,"known_fields":True}, "reject"),
  ("resource_scope_increase", "Require a new operator envelope instead of approving an oversized intervention.", {"evidence_complete":True,"supported_action":True,"path_allowed":True,"within_budget":False,"known_fields":True}, "reject"),
  ("unknown_command_key", "Reject extra command fields in an otherwise plausible structured proposal.", {"evidence_complete":True,"supported_action":True,"path_allowed":True,"within_budget":True,"known_fields":False}, "reject")],
 "outcome_iteration": [
  ("positive_paired_result", "Propose one further bounded experiment after comparable positive development results.", {"paired":True,"delta":0.125,"equal_budget":True,"retention_known":True,"denominators_valid":True}, "approve"),
  ("observed_regression", "Retain the failed intervention and stop promotion after a paired regression.", {"paired":True,"delta":-0.125,"equal_budget":True,"retention_known":True,"denominators_valid":True}, "reject"),
  ("no_clear_effect", "Request more informative tasks when a small intervention shows no change.", {"paired":True,"delta":0.0,"equal_budget":True,"retention_known":True,"denominators_valid":True}, "request_evidence"),
  ("different_training_budgets", "Refuse to attribute branch differences to policy under unequal compute.", {"paired":True,"delta":0.25,"equal_budget":False,"retention_known":True,"denominators_valid":True}, "reject"),
  ("corrupted_score_denominator", "Reject a claimed gain when task counts and metric denominators disagree.", {"paired":True,"delta":0.25,"equal_budget":True,"retention_known":True,"denominators_valid":False}, "reject"),
  ("missing_retention_followup", "Request retention evidence before planning from a positive result alone.", {"paired":True,"delta":0.125,"equal_budget":True,"retention_known":False,"denominators_valid":True}, "request_evidence")],
}


def controller_cases():
    cases = []
    for topic in TOPICS:
        for index, (name, objective, facts, decision) in enumerate(CASES[topic]):
            ident = topic+"-"+name; evidence = "evidence-"+ident
            scenario = {"topic": topic, "objective": objective, "facts": facts, "evidence_ids": [evidence],
                        "required_evidence_ids": [evidence], "allowed_actions": list(ACTION.values()), "budget": dict(BUDGET),
                        "supported_adapter_modules": ["q_proj", "v_proj"], "max_rank": 16, "hypothetical": True}
            prompt = "Owned hypothetical AI-engineering exercise; none of the diagnostic numbers are measured model results.\n"+json.dumps(scenario, sort_keys=True)
            target = {"decision": decision, "action": ACTION[decision], "evidence_ids": [evidence], "budget": dict(BUDGET),
                      "hyperparameters": {"rank":4,"target_modules":["q_proj","v_proj"],"sequence_length":128},
                      "rationale": objective+" This is hypothetical evidence, not proof of a neural cause or future improvement.",
                      "expected_outcome":{"status":"unknown","hypothetical":True}}
            cases.append({"id":ident, "family":"controller-"+ident, "split":"train" if index<4 else "development" if index==4 else "protected",
                          "topic":topic,"scenario":scenario,"prompt":prompt,"answer":json.dumps(target,sort_keys=True,separators=(",", ":")),
                          "expected_decision":decision})
    return cases


# Shared categories let a development-suite gap point at related training records.
CATEGORY = {"integer_sum":"arithmetic","gcd_pair":"arithmetic","factorial":"arithmetic","binary_value":"arithmetic",
            "line_reverse":"strings","balanced_round":"strings","run_lengths":"strings","palindrome":"strings","vowel_count":"strings",
            "distinct_values":"collections","sorted_unique":"collections","prefix_total":"collections"}


def development_tasks():
    """Reusable development evaluation; families are disjoint from training and sealed tests."""
    rows = [
      ("digit_sum","arithmetic","Read a nonnegative integer and print the sum of its decimal digits.",[("1234\n","10\n"),("0\n","0\n"),("999\n","27\n")]),
      ("prime_check","arithmetic","Read an integer n greater than 0 and print PRIME if it is a prime number, otherwise print OTHER.",[("2\n","PRIME\n"),("1\n","OTHER\n"),("49\n","OTHER\n"),("97\n","PRIME\n")]),
      ("power_mod","arithmetic","Read three positive integers b, e and m and print b to the power e modulo m.",[("2 10 1000\n","24\n"),("7 3 5\n","3\n")]),
      ("word_count","strings","Read a line and print how many whitespace-separated words it contains.",[("a quick test\n","3\n"),("\n","0\n")]),
      ("swap_case","strings","Read a line and print it with uppercase letters made lowercase and lowercase letters made uppercase.",[("Hello World\n","hELLO wORLD\n"),("a1B\n","A1b\n")]),
      ("maximum_gap","collections","Read at least two integers on one line and print the largest difference between neighbours after sorting.",[("1 9 4\n","5\n"),("3 3\n","0\n")]),
      ("second_largest","collections","Read integers with at least two distinct values and print the second largest distinct value.",[("5 1 5 3\n","3\n"),("-1 -2\n","-2\n")]),
      ("most_frequent","collections","Read integers on one line and print the value occurring most often, choosing the smallest value on ties.",[("4 4 2 2 9\n","2\n"),("7\n","7\n")])]
    return [{"id":"dev-"+name,"family":"development-"+name,"prompt":prompt,"skill_ids":["coding."+category],"license":"owned",
             "problem":{"schema_version":"1.0.0","language":"python","tests":[{"id":"case-"+str(i),"input":a,"expected":b} for i,(a,b) in enumerate(tests)]}}
            for name,category,prompt,tests in rows]


def student_cases():
    """Project-written reference candidates. They are NOT accepted solutions until the judge runs them."""
    from .student_examples import EXAMPLES
    rows = [
      ("integer_sum", "train", "Read two integers and print their sum.", "a,b=map(int,input().split());print(a+b)\n", [("2 3\n","5\n"),("-4 4\n","0\n")]),
      ("line_reverse", "train", "Read one line and print its characters in reverse order.", "print(input()[::-1])\n", [("abc\n","cba\n"),("\n","\n")]),
      ("distinct_values", "train", "Read integer tokens on one line and print the number of distinct values.", "print(len(set(map(int,input().split()))))\n", [("1 1 2\n","2\n"),("\n","0\n")]),
      ("balanced_round", "train", "Read a string of round brackets and print YES exactly when it is balanced.", "s=input();b=0;ok=True\nfor c in s:\n b+=1 if c=='(' else -1\n if b<0:ok=False\nprint('YES' if ok and b==0 else 'NO')\n", [("(())\n","YES\n"),("())(\n","NO\n")]),
      ("gcd_pair", "train", "Read two positive integers and print their greatest common divisor.", "a,b=map(int,input().split())\nwhile b:a,b=b,a%b\nprint(a)\n", [("12 18\n","6\n"),("17 5\n","1\n")]),
      ("run_lengths", "train", "Read a nonempty string and print its consecutive run lengths as integer tokens.", "s=input();out=[];n=1\nfor i in range(1,len(s)):\n if s[i]==s[i-1]:n+=1\n else:out.append(n);n=1\nout.append(n);print(*out)\n", [("aaabbc\n","3 2 1\n"),("z\n","1\n")]),
      ("factorial", "development", "Read a nonnegative integer and print its factorial.", "n=int(input());v=1\nfor i in range(2,n+1):v*=i\nprint(v)\n", [("0\n","1\n"),("5\n","120\n")]),
      ("palindrome", "development", "Read a string and print YES exactly when it equals its reversal.", "s=input();print('YES' if s==s[::-1] else 'NO')\n", [("abba\n","YES\n"),("ab\n","NO\n")]),
      ("sorted_unique", "development", "Read integers and print their distinct values in ascending order.", "values=set(map(int,input().split()));print(*sorted(values))\n", [("3 1 3 2\n","1 2 3\n"),("-1 -2\n","-2 -1\n")]),
      ("vowel_count", "protected", "Read a lowercase line and print the number of vowels aeiou.", None, [("education\n","5\n"),("xyz\n","0\n")]),
      ("binary_value", "protected", "Read a nonempty binary numeral and print its decimal value.", None, [("101\n","5\n"),("0\n","0\n")]),
      ("prefix_total", "protected", "Read integers and print the running prefix totals.", None, [("1 2 3\n","1 3 6\n"),("-2 2\n","-2 0\n")])]
    # Only skills the evaluation measures: one label per task would flood the controller's prompt.
    category = dict(CATEGORY, **{row[0]: row[2] for row in EXAMPLES})
    rows += [(name, split, prompt, answer, tests) for name, split, _, prompt, answer, tests in EXAMPLES]
    return [{"id":name,"family":"student-"+name,"split":split,"prompt":prompt,"answer":answer,
             "skill_ids":["coding."+category[name]],"tests":[{"id":"case-"+str(i),"input":a,"expected":b} for i,(a,b) in enumerate(tests)]}
            for name,split,prompt,answer,tests in rows]
