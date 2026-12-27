{
const data = window.ATHENA, run = data.run, $ = id => document.getElementById(id);
const TOTAL = 4096, SKILLS = {gradients: "Gradients", classification: "Classification", statistics: "Statistics", errors: "Errors"};
const solved = rows => rows.filter(r => r.passed).length;
const fact = (name, value) => `<div class="fact"><span>${name}</span><b>${value}</b></div>`;
const bar = (name, value, colour = "var(--part)") => `<div class="bar"><span>${name}</span><i style="--w:${value / 12 * 100}%;--c:${colour}"></i><b>${value}</b></div>`;
const loss = r => `${r.first20.toFixed(2)} to ${r.last20.toFixed(2)}`;
const training = (choice, result) => fact("Steps", choice.steps) + fact("Values trained this round", run.guided_loss.parameters.toLocaleString("en")) + fact("Training error", loss(result));
const [first, second, third] = data.sets.practice;

// Everything shown comes from data.js, which holds one recorded run.
const steps = [
  {tab: "Test", set: "practice", at: 0, title: "First, test the student.",
   text: "The student is a small coding model. ATHENA gives it 12 practice tasks before any training. It solves none, often because it explains instead of giving the one line of code it was asked for.",
   facts: fact("Student", "Qwen Coder 0.5B") + fact("Teacher", "Qwen Coder 7B, trained by us") + fact("Checks for each answer", TOTAL.toLocaleString("en"))},
  {tab: "Find the gap", set: "practice", at: 0, gap: Object.keys(SKILLS), title: "Then find what it needs to learn.",
   text: "Our goal for the teacher was to practice whatever skill scores lowest. All four are tied at zero, so it chooses a balanced lesson.",
   facts: fact("Teacher’s choice", "Practice all four skills") + fact("Teacher’s own focus checks", "14 to 24 of 24 after retraining")},
  {tab: "Train", set: "practice", at: 1, title: "Train, and the first tiles light up.",
   text: "This changes the model’s own trained values. It is not a better prompt.",
   facts: training(run.teacher_choice, run.guided_loss) + fact("Practice tasks solved", `${solved(first)} to ${solved(second)}`)},
  {tab: "Find the next gap", set: "practice", at: 1, gap: [run.second_choice.focus], title: "Look again. The gap has moved.",
   text: "Gradients and statistics now tie for weakest, at 1 of 4. The teacher takes gradients first and plans a second round around it.",
   facts: fact("Teacher’s choice", "Focus on gradients")},
  {tab: "Train again", set: "practice", at: 2, title: "Train on that gap.",
   text: "Round two builds on round one. The result feeds the next decision.",
   facts: training(run.second_choice, run.guided_second_loss) + fact("Practice tasks solved", `${solved(second)} to ${solved(third)}`)},
  {tab: "Final test", set: "final", at: 2, swap: true, title: `From 0 to ${solved(data.sets.final[2])} tasks out of 12.`,
   text: "These 12 tasks were kept out of training. It is the same small model, plus 42,880 trained values.",
   facts: `<span>Tasks solved as we repeated the training</span>` + ["Before training", "After round one", "After round two"].map((name, i) => bar(name, solved(data.sets.final[i]), "var(--lit)")).join("") +
     `<p>Each round is light: 21,440 trained values and no GPU needed, so it is cheap to repeat. Round two gained some skills and lost classification.</p>`}];

let now = 0, version = 2, timer = 0;
const esc = s => s.replace(/[&<>"]/g, c => `&#${c.charCodeAt()};`);

function board(step) {
  const rows = data.sets[step.set][step.swap ? version : step.at];
  $("count").textContent = `${solved(rows)} / 12`;
  $("caption").textContent = step.set === "final" ? "final test tasks solved" : "practice tasks solved";
  $("swap").innerHTML = step.swap ? [["Before", 0], ["After", 2]].map(([n, v]) => `<button type="button" data-v="${v}" aria-pressed="${v === version}">${n}</button>`).join("") : "";
  if ($("rows").dataset.set === step.set) {  // Same tasks: update in place so the tiles fill smoothly.
    Object.keys(SKILLS).forEach((key, i) => {
      const row = $("rows").children[i], mine = rows.filter(r => r.skill === key);
      row.classList.toggle("gap", !!step.gap?.includes(key));
      row.querySelector("small").textContent = `${solved(mine)} of ${mine.length}`;
    });
    document.querySelectorAll(".tile").forEach(tile => {
      const r = rows[tile.dataset.i];
      tile.classList.toggle("pass", r.passed); tile.style.setProperty("--h", r.correct / TOTAL * 100 + "%");
      tile.ariaLabel = `${r.task}: ${r.correct} of ${TOTAL} checks right`;
    });
    return;
  }
  $("rows").dataset.set = step.set;
  $("rows").innerHTML = Object.entries(SKILLS).map(([key, name]) => {
    const mine = rows.map((r, i) => [r, i]).filter(([r]) => r.skill === key);
    return `<div class="row ${step.gap?.includes(key) ? "gap" : ""}"><div>${name}<small>${solved(mine.map(m => m[0]))} of ${mine.length}</small></div><div class="tiles">` +
      mine.map(([r, i]) => `<button type="button" class="tile ${r.passed ? "pass" : ""}" data-i="${i}" style="--h:${r.correct / TOTAL * 100}%" aria-label="${esc(r.task)}: ${r.correct} of ${TOTAL} checks right"><span>${esc(r.task.replace(" elementwise (dot product)", ""))}</span></button>`).join("") + `</div></div>`;
  }).join("");
}
function show(i) {
  now = i; version = 2;
  const step = steps[i];
  $("title").textContent = step.title; $("text").textContent = step.text; $("facts").innerHTML = step.facts;
  board(step);
  $("steps").innerHTML = steps.map((s, k) => `<li><button type="button" data-k="${k}" class="${k < i ? "done" : ""}" ${k === i ? 'aria-current="step"' : ""}>${s.tab}</button></li>`).join("");
}
function stop() { clearInterval(timer); timer = 0; $("play").textContent = "Play"; }
function play() {
  if (timer) return stop();
  if (now === steps.length - 1) show(0);
  $("play").textContent = "Pause";
  timer = setInterval(() => { show(now + 1); if (now === steps.length - 1) stop(); }, 6000);
}
function open(i) {
  stop();
  const set = data.sets[steps[now].set], last = set[Math.max(1, steps[now].at)];
  $("task").textContent = set[0][i].task;
  $("pair").innerHTML = [["Before training", set[0][i]], ["After training", last[i]]].map(([name, r]) =>
    `<h3>${name}: ${r.correct.toLocaleString("en")} of 4,096 checks right</h3><pre>${esc(r.answer)}</pre>`).join("");
  $("answer").showModal();
}
$("play").onclick = play;
$("steps").onclick = e => { const b = e.target.closest("button"); if (b) { stop(); show(+b.dataset.k); $("steps").querySelector("[aria-current]").focus(); } };
$("rows").onclick = e => { const b = e.target.closest(".tile"); if (b) open(+b.dataset.i); };
$("swap").onclick = e => { const b = e.target.closest("button"); if (b) { version = +b.dataset.v; board(steps[now]); } };
addEventListener("keydown", e => {
  if ($("answer").open) return;
  const next = now + (e.key === "ArrowRight") - (e.key === "ArrowLeft");
  if (next !== now && steps[next]) { stop(); show(next); }
});
show(Math.min(steps.length - 1, Math.max(0, (+location.hash.slice(1) || 1) - 1)));
}
