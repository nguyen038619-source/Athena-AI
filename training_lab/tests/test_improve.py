"""The improvement loop with a simulated student, and its numeric fit on tiny arrays. No model is loaded."""
import copy
import json
import math
import unittest
from training_lab.integrations import enable_local_modules

enable_local_modules()
from teacher_model.harness import improve as loop, lessons

SKILLS = loop.SKILLS
SIZE = {"check": 12, "confirm": 6, "test": 3}


class Student:
    """Each version solves a scripted number of tasks per skill: base, then one entry per trained candidate."""
    def __init__(self, base, versions, choices=None, confirm=None, broken=None):
        self.scores, self.versions, self.choices, self.confirm, self.broken = {"base": base}, list(versions), choices, confirm, broken
        self.log, self.saved = [], []

    def check(self, name, split):
        self.log.append((split, name))
        if self.broken == split: raise RuntimeError("stopped")
        solved, cases = self.scores[name]
        if split == "confirm" and self.confirm: solved = self.confirm[name != "base"]
        elif split != "check": solved = [min(SIZE[split], n) for n in solved]
        skills = {k: [n, SIZE[split]] for k, n in zip(SKILLS, solved)}
        return {"tasks": sum(solved), "cases": cases, "skills": skills, "rows": []}

    def choose(self, goal, counts, history):
        self.log.append(("choose", len(history)))
        if self.choices: return self.choices[min(len(history), len(self.choices)-1)]
        return dict(focus=min(counts, key=lambda k: counts[k][0]/counts[k][1]), rank=16, steps=160, rate=.001)

    def harvest(self, name, focus): return [{"task": "one", "answer": "sum(x)", "skill": focus}]

    def train(self, name, parent, choice, protect, extra, uniform=False):
        self.log.append(("uniform" if uniform else "train", name, parent, dict(choice), list(protect), len(extra)))
        version = ([1]*4, 0) if uniform else self.versions.pop(0) if self.versions else self.scores[parent]
        if isinstance(version, Exception): raise version
        if isinstance(version, float): return {"last20": version}
        self.scores[name] = version
        return {"first20": 2., "last20": 1.}

    def save(self, report): self.saved.append(json.loads(json.dumps(report, allow_nan=False)))
    def run(self, **limits): return loop.improve(self, "Improve my student", self.save, **limits)
    def seen(self, kind): return [row for row in self.log if row[0] == kind]


class LoopTests(unittest.TestCase):
    def test_keeps_improvements_and_builds_on_them(self):
        student = Student(([0, 1, 1, 1], 5), [([2, 1, 1, 1], 9), ([1, 1, 1, 1], 9), ([2, 3, 1, 1], 12), ([2, 2, 1, 1], 9)])
        report = student.run(max_rounds=2)
        self.assertEqual([r["kept"] for r in report["rounds"]], ["round1_try1", "round2_try1"])
        self.assertEqual([r["parent"] for r in report["rounds"]], ["base", "round1_try1"])
        self.assertEqual((report["best"], report["stopped_because"]), ("round2_try1", "round_limit"))
        self.assertEqual(report["rounds"][0]["candidates"][1]["reason"], "another_try_was_better")
        self.assertEqual(report["rounds"][0]["protect"], ["errors", "classification", "statistics"])
        control = student.seen("uniform")
        self.assertEqual((len(control), control[0][2], control[0][3]["steps"]), (1, "base", 320))
        self.assertEqual(report["gain_over_base"], report["guided"]["tasks"]-report["base"]["tasks"])
        self.assertIs(report["promoted"], False)

    def test_undoes_a_version_that_forgets_even_if_it_solves_more(self):
        student = Student(([1, 2, 2, 2], 0), [([9, 2, 1, 2], 99)]*2)
        report = student.run(max_rounds=1)
        self.assertEqual(report["best"], "base")
        self.assertEqual({c["reason"] for c in report["rounds"][0]["candidates"]}, {"forgot: classification"})
        self.assertEqual(student.seen("confirm")+student.seen("uniform"), [])
        self.assertEqual(report["guided"], report["base"])

    def test_ties(self):
        same = Student(([1]*4, 10), [([1]*4, 5000)]*2).run(max_rounds=1)
        self.assertEqual((same["best"], same["rounds"][0]["candidates"][0]["reason"]), ("base", "no_new_check_solved"))
        cases = Student(([1]*4, 10), [([2, 1, 1, 1], 20), ([2, 1, 1, 1], 30)]).run(max_rounds=1)
        self.assertEqual(cases["best"], "round1_try2")
        full = Student(([1]*4, 10), [([2, 1, 1, 1], 20), ([2, 1, 1, 1], 20)]).run(max_rounds=1)
        self.assertEqual(full["best"], "round1_try1")

    def test_a_failed_lesson_is_replaced_until_none_is_left(self):
        student = Student(([1, 2, 3, 12], 0), [], [dict(focus="errors", rank=16, steps=160, rate=.001)])
        report = student.run(max_rounds=9)
        self.assertEqual([r["focus"] for r in report["rounds"]], ["errors", "gradients", "classification", "balanced"])  # Statistics is already solved.
        self.assertIsNone(report["rounds"][0]["fallback"])
        self.assertIn("already failed", report["rounds"][1]["fallback"])
        self.assertEqual(report["stopped_because"], "no_lesson_helped")

    def test_invalid_choices_use_measured_scores(self):
        good = dict(focus="errors", rank=16, steps=160, rate=.001)
        for bad in (None, {}, dict(good, focus="tests"), dict(good, rank=128), dict(good, rate=math.nan), dict(good, steps=True)):
            report = Student(([3, 2, 1, 3], 0), [], [bad]).run(max_rounds=1)
            self.assertTrue(report["rounds"][0]["fallback"])
            self.assertIn(report["rounds"][0]["focus"], ("classification", "errors"))
            self.assertIn({k: report["rounds"][0]["choice"][k] for k in loop.DEFAULT}, loop.SETTINGS)
        student = Student(([1]*4, 0), [], [dict(good, focus="unsupported")])
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_TRAINING_GOAL"): student.run()
        self.assertEqual(student.seen("train")+student.seen("test"), [])

    def test_tries_differ_and_react(self):
        for version, stronger in ((([1]*4, 0), True), (([5, 0, 1, 1], 0), False)):
            student = Student(([1]*4, 0), [version]*3, [dict(focus="gradients", rank=32, steps=160, rate=.001)])
            student.run(max_rounds=1, tries=2)
            first, second = (loop.SETTINGS.index({k: row[3][k] for k in loop.DEFAULT}) for row in student.seen("train"))
            self.assertEqual(second > first, stronger)

    def test_confirm_can_send_everything_back(self):
        student = Student(([1]*4, 0), [([5, 1, 1, 1], 9)]*2, confirm=([2]*4, [2]*4))
        report = student.run(max_rounds=1)
        self.assertEqual((report["best"], report["gain_over_base"], report["confirm"]["rejected"]), ("base", 0, "round1_try1"))
        self.assertTrue(report["confirm"]["reason"])
        self.assertEqual(student.seen("confirm"), [("confirm", "base"), ("confirm", "round1_try1")])
        self.assertEqual(student.seen("test"), [("test", "base")])

    def test_the_test_tasks_come_last_and_once_per_version(self):
        student = Student(([1]*4, 0), [([2, 1, 1, 1], 1), ([1]*4, 0)])
        student.run(max_rounds=1)
        self.assertEqual(student.log[-3:], [("test", "base"), ("test", "round1_try1"), ("test", "uniform")])
        self.assertEqual(len(student.seen("test")), 3)

    def test_failed_fits_cost_only_themselves(self):
        for broken in (RuntimeError("out of memory"), ValueError("NONFINITE_LOSS"), math.nan, math.inf):
            report = Student(([1]*4, 0), [broken, ([2, 1, 1, 1], 1)]).run(max_rounds=1)
            self.assertEqual(report["best"], "round1_try2")
            self.assertIsNone(report["rounds"][0]["candidates"][0]["loss"])

    def test_optional_steps_can_fail_without_losing_earlier_rounds(self):
        class Fragile(Student):
            def harvest(self, name, focus): raise RuntimeError("no memory")
            def check(self, name, split):
                if name == "round2_try1": raise RuntimeError("no memory")
                return super().check(name, split)
        report = Fragile(([1]*4, 0), [([2, 1, 1, 1], 1), ([1]*4, 0), ([2, 5, 1, 1], 1), ([1]*4, 0)]).run(max_rounds=2)
        self.assertEqual((report["best"], report["rounds"][0]["harvest_error"]), ("round1_try1", "RuntimeError"))
        self.assertEqual(report["rounds"][1]["candidates"][0]["reason"], "check_failed: RuntimeError")
        self.assertIn("guided", report)

    def test_a_crash_saves_the_report_and_goes_on_up(self):
        for split in ("check", "confirm", "test"):
            student = Student(([1]*4, 0), [([2, 1, 1, 1], 1)], broken=split)
            with self.assertRaises(RuntimeError): student.run(max_rounds=1)
            self.assertEqual(student.saved[-1]["error"], "RuntimeError")
            self.assertNotIn("promoted", student.saved[-1])

    def test_stops_when_everything_is_solved(self):
        done = Student(([12]*4, 0), []).run()
        self.assertEqual((done["rounds"], done["stopped_because"]), ([], "all_checks_solved"))
        later = Student(([11, 12, 12, 12], 0), [([12]*4, 1)]*2).run()
        self.assertEqual((len(later["rounds"]), later["stopped_because"]), (1, "all_checks_solved"))
        for limits in ({"max_rounds": 0}, {"tries": 0}, {"max_rounds": True}):
            with self.assertRaises(ValueError): Student(([1]*4, 0), []).run(**limits)

    def test_refuses_scores_that_cannot_be_compared(self):
        good = {"tasks": 1, "cases": 4, "skills": {"errors": [1, 2]}}
        loop.measured(good, good)
        for change in ({"tasks": 2}, {"cases": math.nan}, {"skills": {"errors": [1, 3]}}, {"skills": {"errors": [3, 2]}}, {"skills": {}}):
            with self.assertRaisesRegex(ValueError, "INVALID_CHECK_RESULT"): loop.measured(dict(good, **change), good)


class LessonTests(unittest.TestCase):
    def test_size_and_repeatability(self):
        sizes = {split: [sum(r["skill"] == k for r in lessons.exercises(split)) for k in SKILLS] for split in ("train", "check", "confirm")}
        self.assertEqual((sizes["check"], sizes["confirm"]), ([12]*4, [6]*4))
        self.assertGreaterEqual(sum(sizes["train"]), 150)
        self.assertGreaterEqual(min(sizes["train"]), 30)
        first = copy.deepcopy(lessons.library()); lessons.library.cache_clear()
        self.assertEqual(first, lessons.library())
        with self.assertRaises(ValueError): lessons.exercises("test")

    def test_reworded_test_tasks_are_screened_out(self):
        hidden = lessons.test_outputs()
        for code in ("max(p)-min(p)", "-(min(p)-max(p))", "sum(1 for a in x if a==0)", "[min(2,max(-2,a)) for a in g]"): self.assertIn(lessons.outputs(code), hidden)
        for split in ("train", "check", "confirm"):
            for row in lessons.exercises(split): self.assertNotIn(lessons.outputs(row["answer"]), hidden)


try: import numpy as np
except ImportError: np = None


@unittest.skipIf(np is None, "numpy is not installed")
class FitTests(unittest.TestCase):
    def setUp(self):
        from teacher_model.harness import optimize
        self.fit, rng = optimize, __import__("random").Random(3)
        self.x = np.array([[rng.gauss(0, 1) for _ in range(5)] for _ in range(60)])
        self.w = np.array([[rng.gauss(0, .3) for _ in range(5)] for _ in range(4)])
        self.y = np.array([max(range(4), key=lambda j: row[j]) for row in self.x])
        self.keep = np.array([i % 3 == 0 for i in range(60)])
        self.train, self.weights = np.array([i % 5 != 0 for i in range(60)]), np.array([1.]*60)
        self.choice = dict(rank=2, steps=60, rate=.02)

    def run_fit(self, **changes):
        settings = dict(dict(keep=np.array([False]*60), y=self.y, choice=self.choice), **changes)
        return self.fit.fit(self.x, settings.pop("y"), self.w, self.train, self.weights, settings.pop("keep"), settings.pop("choice"), 7, **settings)

    def test_gradient_matches_finite_differences(self):
        rng = np.random.default_rng(1)
        a, b, start = rng.normal(0, .3, (2, 5)), rng.normal(0, .3, (4, 2)), self.x@self.w.T
        def total(): return float(self.fit.objective(self.x, self.y, start, self.keep, a, b, 4.)[0].sum())
        _, g = self.fit.objective(self.x, self.y, start, self.keep, a, b, 4.)
        for array, grad in ((a, (g@b).T@self.x), (b, g.T@(self.x@a.T))):
            for i in range(array.shape[0]):
                for j in range(array.shape[1]):
                    row = array[i]; was = row[j]
                    row[j] = was+1e-5; up = total()
                    row[j] = was-1e-5; down = total()
                    row[j] = was
                    self.assertAlmostEqual((up-down)/2e-5, float(grad[i][j]), places=3)

    def test_learning_lowers_held_out_loss(self):
        a, b, loss = self.run_fit()
        self.assertLess(loss["held_after"], loss["held_before"]*.8)
        self.assertEqual((a.shape, b.shape), ((2, 5), (4, 2)))

    def test_protection_lowers_drift(self):
        def drift(strength):
            a, b, _ = self.run_fit(keep=self.keep, strength=strength)
            start = self.x@self.w.T
            old, new = self.fit.softmax(start)[self.keep], self.fit.softmax(start+(self.x@a.T)@b.T)[self.keep]
            return float(((new-old)**2).sum())
        self.assertLess(drift(8.), drift(0.)*.7)

    def test_early_stop_returns_the_best_step(self):
        noisy = np.array([(int(v)+1) % 4 if i % 5 == 0 else int(v) for i, v in enumerate(self.y)])  # Held-out rows disagree with practice.
        try: a, b, loss = self.run_fit(y=noisy, choice=dict(rank=2, steps=400, rate=.02), every=5)
        except ValueError as error: self.assertEqual(str(error), "NO_HELD_OUT_PROGRESS"); return
        self.assertLess(loss["steps_run"], 400)
        again = self.run_fit(y=noisy, choice=dict(rank=2, steps=loss["best_step"], rate=.02), every=5)
        self.assertAlmostEqual(again[2]["held_after"], loss["held_after"], places=5)

    def test_the_next_round_builds_on_its_parent(self):
        first = self.run_fit()
        second = self.run_fit(prior=first[:2])
        self.assertEqual(len(second[0]), 4)
        self.assertLess(second[2]["held_after"], first[2]["held_after"])

    def test_rank_is_capped(self):
        if not hasattr(np, "linalg"): self.skipTest("needs the full numpy")
        rng = np.random.default_rng(2)
        a, b = rng.normal(0, 1, (6, 9)), rng.normal(0, 1, (8, 6))
        small = self.fit.compress(a, b, 3)
        best = np.linalg.svd(b@a)[1]
        self.assertEqual(len(small[0]), 3)
        self.assertAlmostEqual(float(np.linalg.norm(b@a-small[1]@small[0])), float(np.sqrt((best[3:]**2).sum())), places=4)
        self.assertIs(self.fit.compress(a, b, 6)[0], a)


if __name__ == "__main__": unittest.main()
