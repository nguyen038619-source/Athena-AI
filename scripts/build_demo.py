"""Copy the recorded training results into demo/data.js so the page opens offline. Trains nothing."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT/"teacher_model/harness"
RUN = HARNESS/"adaptive_run"


def load(path): return json.loads(path.read_text(encoding="utf8"))


def build():
    report = load(RUN/"report.json")
    names = {"practice": ("base_development", "guided_development", "guided_second_development"),
             "final": ("base", "guided", "guided_second")}
    sets = {key: [load(RUN/(name+".json")) for name in files] for key, files in names.items()}
    repeats = load(HARNESS/"results/replications.json")
    keep = ("goal", "teacher_choice", "second_choice", "guided_loss", "guided_second_loss", "uniform_second")
    data = {"source": "teacher_model/harness/adaptive_run", "run": {key: report[key] for key in keep}, "sets": sets,
            "repeats": [{"seed": r["seed"], "guided": r["guided"]["tasks"], "plain": r["uniform"]["tasks"]} for r in repeats]}
    for rows, key in ((sets["practice"], ("development", "feedback", "second_feedback")), (sets["final"], ("base", "guided", "guided_second"))):
        for answers, name in zip(rows, key):
            if sum(a["passed"] for a in answers) != report[name]["tasks"]: raise SystemExit("Saved answers disagree with the report: "+name)
    return data


if __name__ == "__main__":
    data = build()
    text = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    (ROOT/"demo/data.js").write_text("// Made by scripts/build_demo.py from recorded results.\nwindow.ATHENA="+text+";\n", encoding="utf8")
    print("demo/data.js", len(text), "characters")
