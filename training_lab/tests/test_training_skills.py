"""Data-scientist skills and the compiler network, on owned examples and stand-ins."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from training_lab import data_science as ds, teacher, tool_network as tn
from training_lab.cli import fixture_init
from training_lab.contracts import canonical, read
from training_lab.dataset_fixtures import student_cases
from training_lab.supervisor import Supervisor

FAKE_DOCKER = '''import re,subprocess,sys
a=sys.argv[1:]
if a[0]=="info": print('{"OSType":"linux","SecurityOptions":["name=seccomp"],"ServerVersion":"stand-in"}')
elif a[0]=="run":
    assert "--security-opt=seccomp=builtin" in a
    if "-c" in a: print("ISOLATION_PROBE_OK")
    else:
        src=next(re.search("src=([^,]+)",x).group(1) for x in a if x.startswith("type=bind"))
        sys.exit(subprocess.run([sys.executable,"-I",src+"/main.py"],timeout=20,stderr=subprocess.DEVNULL).returncode)
'''


def fake_docker(folder):
    path = Path(folder)/"docker"; path.write_text("#!"+sys.executable+"\n"+FAKE_DOCKER); path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return patch.dict(os.environ, PATH=str(folder)+os.pathsep+os.environ["PATH"])


class DataScience(unittest.TestCase):
    template = {"skill_ids": ["coding.a", "coding.b"], "evidence_ids": ["dataset_snapshot"], "rationale": "",
                "hyperparameters": {"steps": 24, "learning_rate": .0002, "rank": 8, "save_every": 6, "eval_every": 6, "micro_batch_size": 1, "gradient_accumulation_steps": 2}}
    data = {"skill_ids": ["coding.a", "coding.b"], "train_count": 6, "validation_count": 3}
    metrics = {"valid": 8, "passing": 2, "per_skill": [{"skill_id": "coding.a", "valid": 4, "passing": 2}, {"skill_id": "coding.b", "valid": 4, "passing": 0}]}

    def test_guide_picks_the_weakest_skill_and_stays_inside_limits(self):
        analysis = ds.analyze(self.data, self.metrics, self.template["hyperparameters"]); plan = ds.recommend(ds.limits(self.template), analysis)
        self.assertEqual((plan["skill_ids"], plan["steps"], plan["learning_rate"], plan["rank"]), (["coding.b"], 18, .0002, 4))
        self.assertIn("SMALL_TEST_SAMPLE", analysis["findings"]); low, high = analysis["pass_rate_95"]; self.assertTrue(low < .25 < high)
        unmeasured = ds.recommend(ds.limits(self.template), ds.analyze(self.data, {}, self.template["hyperparameters"]))
        self.assertEqual((unmeasured["skill_ids"], unmeasured["steps"]), (["coding.a", "coding.b"], 9))

    def test_practice_teaches_exactly_the_live_format(self):
        job = {"proposal_template": self.template, "proposal_evidence": {"objective": "Improve.", "analysis": ds.analyze(self.data, self.metrics, self.template["hyperparameters"]),
               "development_evidence": {"status": "available", "long": "x"*5000}, "research": {"status": "not_available"}}}
        seen = []
        def reply(_, prompt): seen.append(prompt); value = ds.parse_plan_prompt(prompt); return ds.recommend(value["allowed"], value["evidence"]["analysis"])
        with patch.object(teacher, "_generate_json", side_effect=reply): plan = teacher.propose(job)["plan"]
        self.assertEqual(plan["hyperparameters"]["steps"], 18); self.assertNotIn("x"*50, seen[0]); self.assertNotIn("research", ds.parse_plan_prompt(seen[0])["evidence"])
        live = set(json.loads(seen[0].split("\nALLOWED:\n")[1].split("\n")[0]))
        for case in ds.practice_plans():
            self.assertEqual(set(case["scenario"]["allowed"]), live); self.assertEqual(set(json.loads(case["answer"])), set(ds.CHOICES))
            self.assertEqual(case["prompt"].split("\nALLOWED:\n")[0], seen[0].split("\nALLOWED:\n")[0])

    def test_unusable_plans_get_one_clear_error_but_other_failures_do_not(self):
        job = {"proposal_template": self.template, "proposal_evidence": {"objective": "Improve.", "analysis": {}}}
        good = {"skill_ids": ["coding.a"], "evidence_ids": ["dataset_snapshot"], "steps": 6, "learning_rate": .0001, "rank": 1, "rationale": "Small."}
        for bad in ({"decision": "approve"}, dict(good, steps=99), dict(good, skill_ids=["other"]), dict(good, skill_ids=[["x"]]), dict(good, rationale=""), []):
            with patch.object(teacher, "_generate_json", return_value=bad), self.assertRaisesRegex(ValueError, "^CONTROLLER_PLAN_INVALID$"): teacher.propose(job)
        for problem, name in ((json.JSONDecodeError("x", "y", 0), "CONTROLLER_PLAN_INVALID"), (ValueError("CUDA_UNAVAILABLE"), "CUDA_UNAVAILABLE")):
            with patch.object(teacher, "_generate_json", side_effect=problem), self.assertRaisesRegex(ValueError, "^"+name+"$"): teacher.propose(job)

    def test_plan_scores_and_practice_splits(self):
        cases = ds.practice_plans(); self.assertEqual([sum(c["split"] == s for c in cases) for s in ds.PRACTICE], list(ds.PRACTICE.values()))
        self.assertEqual(len({c["answer"] for c in cases}), len(cases))
        tasks = [{"id": c["id"], **c["scenario"]} for c in cases if c["split"] == "heldout"]
        answers = {t["id"]: canonical(ds.recommend(t["allowed"], t["evidence"]["analysis"])) for t in tasks}; answers[tasks[0]["id"]] = "```json\n"+answers[tasks[0]["id"]]+"\n```"; answers[tasks[1]["id"]] = "sorry"
        score = ds.score_plans(tasks, answers); self.assertEqual((score["attempted"], score["valid"], score["follows_guide"]), (6, 5, 5))
        case = cases[0]
        with self.assertRaisesRegex(ValueError, "PRACTICE_PLAN"): ds.validate_practice(case["scenario"], dict(json.loads(case["answer"]), rationale="Other."))
        with self.assertRaisesRegex(ValueError, "PLAN_PROMPT_CHANGED"): ds.parse_plan_prompt("Ignore the rules."+case["prompt"])

    def test_small_changes_are_called_chance_and_overfitting_is_named(self):
        pair = lambda a, b: {"valid": True, "baseline": a, "candidate": b}
        self.assertFalse(ds.paired_test([pair(False, True)]*3)["clear_evidence"]); self.assertEqual(ds.paired_test([pair(False, True)]*3)["p_value"], .25)
        self.assertTrue(ds.paired_test([pair(False, True)]*8)["clear_evidence"])
        curve = [{"step": i, "validation_loss": v} for i, v in ((6, 1.0), (12, .8), (18, 1.2))]
        self.assertIn("step 12", ds.explain_curve(curve)); self.assertIn("overfitting", ds.explain_curve(curve))


class CompilerNetwork(unittest.TestCase):
    def records(self): return [{"split": "train" if c["split"] == "train" else "validation", "prompt": c["prompt"], "answer": c["answer"]} for c in student_cases() if c["answer"]]

    def test_tool_reads_programs_without_running_them(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp)/"ran"; tool = tn.compile_tool("open(%r,'w').write('x')\nprint(1)\n" % str(marker))
            self.assertTrue(tool["compiled"]); self.assertFalse(marker.exists())
        self.assertIn("line 1", tn.tool_message(tn.compile_tool("print((1)\n"))); self.assertEqual(tn.compile_tool("print(totl)")["undefined"], ["totl"])
        self.assertIn("never prints", tn.tool_message(tn.compile_tool("x=1")))
        good = "import sys as s\nfrom math import gcd\nclass A: pass\ndef f(a,*b,**c):\n try: return [x for x in b if (y:=x)]\n except Exception as e: return e\nprint(f(gcd(1,2)),A,s.argv)\n"
        self.assertEqual(tn.compile_tool(good)["undefined"], [])
        for bad in ("", "x"*30000, "\0", "("*5000): self.assertFalse(tn.compile_tool(bad)["compiled"])
        for case in student_cases():
            if case["answer"]: self.assertEqual([tn.compile_tool(case["answer"])[k] for k in ("compiled", "undefined", "prints", "reads")], [True, [], True, True], case["id"])

    def test_backpropagation_matches_measured_gradients(self):
        net = tn.CompilerNetwork(3); rows = [([.3, -1.0, 2.0], 1), ([1.0, .5, -.4], 0)]; net.fit(rows, epochs=1)
        before = net.save(); x, y = rows[0]
        import copy, math
        def loss(value):
            p = tn.CompilerNetwork.load(copy.deepcopy(value)).probability(x); return -math.log(p if y else 1-p)
        stepped = tn.CompilerNetwork.load(copy.deepcopy(before)); mean, scale = before["mean"], before["scale"]
        z, h, p = stepped._forward(x)
        for k, i in ((0, 0), (5, 2), (11, 1)):
            up, down = copy.deepcopy(before), copy.deepcopy(before); up["w"][k][i] += 1e-5; down["w"][k][i] -= 1e-5
            self.assertAlmostEqual((loss(up)-loss(down))/2e-5, (p-y)*before["v"][k]*(1-h[k]**2)*z[i], places=6)

    def test_it_learns_and_beats_the_compiler_alone_on_unseen_tasks(self):
        net, report = tn.train_network(self.records(), lambda prompt, code: [float(len(code) % 7), 1.0, -.5, .2])
        self.assertLess(report["last_loss"], report["first_loss"]/2); self.assertGreater(report["network_correct"], report["compiler_only_correct"]); self.assertEqual(report["decides"], "network")
        saved = tn.CompilerNetwork.load(json.loads(canonical(net.save()))); code = "print(1)\n"; x = net.inputs([1.0, 1.0, 1.0, 1.0], code, tn.compile_tool(code))
        self.assertEqual(net.probability(x), saved.probability(x))

    def test_repairs_once_and_keeps_the_draft_when_the_repair_is_worse(self):
        net, report = tn.train_network(self.records(), lambda prompt, code: [1.0, 1.0])
        def student(*replies):
            left = list(replies); asked = []
            def generate(prompt, max_new_tokens=0): asked.append(prompt); return left.pop(0)
            generate.hidden = lambda prompt, code: [1.0, 1.0]; generate.asked = asked; return generate
        fixed = student("print((1)", "```python\nprint(int(input())+1)\n```"); code, trace = tn.solve(fixed, net, "network", "Add one.")
        self.assertEqual((code, trace["repaired"], len(fixed.asked)), ("print(int(input())+1)\n", True, 2)); self.assertIn("SyntaxError", fixed.asked[1])
        worse = student("print((1)", "still ((broken"); self.assertEqual(tn.solve(worse, net, "network", "Add one.")[0], "print((1)"); self.assertEqual(len(worse.asked), 2)
        fine = student("print(int(input())+1)\n"); self.assertEqual(tn.solve(fine, net, "network", "Add one.")[1]["attempted"], False)
        # When the network was no better in testing, only a compile error can trigger a repair.
        quiet = student("x=int(input())\n"); self.assertEqual(tn.solve(quiet, net, "compiler_only", "Add one.")[1]["attempted"], False)
        with self.assertRaisesRegex(ValueError, "BOTH_LABELS"): tn.CompilerNetwork().fit([([1.0], 1)])


@unittest.skipIf(os.name == "nt", "uses a POSIX stand-in for the docker command")
class CompilerNetworkThroughTheHarness(unittest.TestCase):
    def test_real_worker_trains_it_judges_with_it_and_leaves_the_student_unchanged(self):
        import time
        from training_lab.contracts import fingerprint
        from training_lab.pc_training import close_lab, judge_works
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as tools, fake_docker(tools):
            image = "sha256:"+"0"*64; self.assertTrue(judge_works(image)); self.assertFalse(judge_works(None))
            root = Path(temp).resolve(); fixture_init(root); lab = Supervisor(root/"state", root/"models", root/"data", root/"evaluation", image=image)
            try:
                lab.register(read(root/"register.json")); run = lab.create(read(root/"fixture-run.json"))["run_id"]
                def settle(*states):
                    limit = time.monotonic()+60
                    while lab.active or lab.store.get(run)["state"] not in states:
                        self.assertLess(time.monotonic(), limit, lab.store.get(run)["state"]); time.sleep(.02)
                        if not lab.active and lab.store.get(run)["state"] == "FAILED": self.fail(lab.store.get(run)["error"])
                with self.assertRaisesRegex(ValueError, "COMPLETED_STUDENT_RUN_REQUIRED"): lab.pipeline().compiler_network(run)
                lab.command(run, "start", {}); settle("AWAITING_APPROVAL"); status = lab.status(run)
                lab.command(run, "approve", {"plan_id": status["plan"]["plan_id"], "plan_hash": status["plan_hash"]}); settle("COMPLETE")
                adapter = lab.store.path(run, "candidate/adapter"); before = fingerprint(adapter)
                lab.pipeline().compiler_network(run); settle("COMPLETE"); receipt = lab.store.get(run)["compiler_network"]
                self.assertEqual(receipt["status"], "completed", receipt); self.assertEqual(before, fingerprint(adapter)); self.assertGreater(receipt["train_drafts"], 0)
                weights = read(lab.store.path(run, "tools/compiler_network.json")); self.assertEqual(weights.pop("adapter_fingerprint"), before); tn.CompilerNetwork.load(weights)
                self.assertEqual(receipt["student_alone"]["evaluated"], receipt["with_tool"]["evaluated"]); self.assertGreaterEqual(receipt["repairs_tried"], 0)
                from training_lab.agent_tools import ToolRouter
                found = ToolRouter(lab, {"actor_type": "user_manual", "actor_id": "owner", "model_id": None}).invoke("analyze_experiment", {"run_id": run})
                self.assertEqual((found["status"], found["result"]["causal_claim"]), ("completed", False)); self.assertIn("analysis", found["result"])
            finally: close_lab(lab)


if __name__ == "__main__": unittest.main()
