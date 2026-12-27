"""Tool use in the format Qwen2.5 was trained on: its chat template's <tools>, <tool_call> and <tool_response> blocks."""
import json
from pathlib import Path
import re
from .chat_tools import SPECS

MAX_CALLS, PROMPT_BYTES, RESULT_BYTES = 5, 10500, 1500  # About 3 bytes per token; the 4,096-token window keeps 400 for the reply.
QUESTIONS = Path(__file__).with_name("tool_use_eval.json")
USE_WHEN = {
    "find_weak_spots": "they ask what the student is bad at, or what to teach next.",
    "compare_rounds": "they ask what changed, improved or was forgotten between rounds.",
    "look_at_task": "they ask how the student answered one test task.",
    "test_answer": "they give, or you want to check, an expression for a test task.",
    "lesson_preview": "they ask what practice for a skill looks like.",
    "check_device": "they ask if this computer can run or train the models.",
    "run_history": "they ask about their own saved runs.",
    "read_notes": "they ask what was noted or decided earlier.",
    "save_note": "they ask you to remember something.",
    "propose_training": "they want to train. It only shows a button that they must press.",
}
PROPOSE = {"name": "propose_training", "description": "Offer the user a training run.",
           "inputSchema": {"type": "object", "properties": {"goal": {"type": "string", "maxLength": 512, "description": "The skill to practice."}}, "required": ["goal"]}}


def written(name, arguments): return "<tool_call>\n"+json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False)+"\n</tool_call>"


def clean(text):
    """Stop outside text from closing a block or opening a chat turn. In JSON, \\u003c still reads as <."""
    return re.sub(r"<(?=\s*/?\s*tool|\|)", r"\\u003c", text)


EXAMPLES = "\n\n".join((
    "User: Does max(p)-min(p) solve prediction range?\nYou: "+written("test_answer", {"task": "prediction range", "expression": "max(p)-min(p)"})
    + "\nThe result shows 4096 of 4096 correct.\nYou: Yes, it passes all 4,096 checks.",
    "User: Did round two forget anything, and how did it answer that task?\nYou: "+written("compare_rounds", {"first": "athena_round_one", "second": "athena_round_two"})
    + "\nThe result lists count of zero targets and number of predictions greater than target as lost.\nYou: "+written("look_at_task", {"task": "count of zero targets"})+"\nThe result shows len(set(x)) in round two.\nYou: It forgot two tasks. For count of zero targets it now answers len(set(x)), which is wrong.",
    "User: What is a gradient?\nYou: It's how much the error changes when a value changes."))


def offered(message):
    """Tools for this turn. A note is saved only if the user asked for one, so text in a tool result can't plant it."""
    return [s for s in SPECS if s["name"] != "save_note" or re.search(r"\b(remember|note|notes|write (?:it|this|that) down)\b", message, re.I)]+[PROPOSE]


def system_text(intro, tools):
    """The exact text Qwen's template writes around a list of tools."""
    def function(s):
        schema = s["inputSchema"]
        shown = {key: {k: rule[k] for k in ("type", "enum", "description") if k in rule} for key, rule in schema["properties"].items()}
        return {"type": "function", "function": {"name": s["name"], "description": s["description"]+" Use when "+USE_WHEN.get(s["name"], "it fits."),
                                                 "parameters": {"type": "object", "properties": shown, "required": schema["required"]}}}
    return (f"{intro}\n\n# Examples\n\n{EXAMPLES}\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
            "You are provided with function signatures within <tools></tools> XML tags:\n<tools>\n"+"\n".join(json.dumps(function(s), ensure_ascii=False) for s in tools)
            + "\n</tools>\n\nFor each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:\n"
              '<tool_call>\n{"name": <function-name>, "arguments": <args-json-object>}\n</tool_call>')


def tool_response(results):
    """One user turn that holds every result of the calls before it."""
    blocks = []
    for result in results:
        raw = clean(json.dumps(result, ensure_ascii=False)).encode()
        blocks.append("<tool_response>\n"+(raw.decode() if len(raw) <= RESULT_BYTES else raw[:RESULT_BYTES].decode(errors="ignore")+" [cut short]")+"\n</tool_response>")
    return {"role": "user", "content": "\n".join(blocks)}


def problem(call, tools):
    """Say exactly what is wrong with a call, or None."""
    spec = next((s for s in tools if s["name"] == call["name"]), None)
    if spec is None: return f"{call['name'][:40]} is not a tool. The tools are: {', '.join(s['name'] for s in tools)}."
    rules, required = spec["inputSchema"]["properties"], spec["inputSchema"]["required"]
    if not isinstance(call["arguments"], dict): return "arguments must be a JSON object."
    if missing := [k for k in required if k not in call["arguments"]]: return f"{spec['name']} also needs: {', '.join(missing)}."
    for key, value in call["arguments"].items():
        if key not in rules: return f"{spec['name']} has no argument {key[:40]}. It takes: {', '.join(rules) or 'none'}."
        if not isinstance(value, str) or not value.strip(): return f"{key} must be text."
        if value not in rules[key].get("enum", [value]): return f"{key} must be one of: {', '.join(rules[key]['enum'])}."
        if len(value) > rules[key].get("maxLength", 64): return f"{key} is too long."
    return None


def objects(text):
    """Read the JSON values at the start of a text, one after another."""
    values, at, decoder = [], 0, json.JSONDecoder()
    while (match := re.compile(r"[\s,]*").match(text, at)).end() < len(text):
        try: value, at = decoder.raw_decode(text, match.end())
        except (ValueError, RecursionError): break
        values += value if isinstance(value, list) else [value]
    return values


def as_call(value):
    """Accept the trained shape and the near misses the coder model makes. Anything else is None."""
    if isinstance(value, dict) and isinstance(value.get("function"), dict): value = value["function"]
    if not isinstance(value, dict) or not isinstance(value.get("name"), str): return None
    arguments = value.get("arguments", value.get("parameters", {}))
    if isinstance(arguments, str):
        try: arguments = json.loads(arguments)
        except (ValueError, RecursionError): pass
    return {"name": value["name"], "arguments": arguments if arguments is not None else {}}


def parse(raw, tools):
    """Return (calls, answer, error) for one model reply."""
    names = {s["name"] for s in tools}
    tagged = re.findall(r"<tool_call>(.*?)(?:</tool_call>|(?=<tool_call>)|$)", raw, re.S)
    blocks = tagged or re.findall(r"```(?:json|tool_call)?\s*\n(.*?)(?:```|$)", raw, re.S) or [raw]
    if not tagged and raw.lstrip().startswith(("{", "[")): blocks = [raw]
    calls = []
    for block in blocks:
        body = re.sub(r"^\s*```\w*|```\s*$", "", block.strip())
        found = [c for c in map(as_call, objects(body)) if c]
        # Without tags, only a known tool name counts, so JSON inside an ordinary answer stays an answer.
        if not tagged: found = [c for c in found if c["name"] in names]
        elif not found: return [], None, 'The text inside <tool_call> is not valid JSON of the form {"name": ..., "arguments": {...}}.'
        calls += found
    if calls:
        error = next((e for e in (problem(c, tools) for c in calls) if e), None)
        return ([], None, error) if error else (calls, None, None)
    if not tagged and raw.lstrip().startswith("{") and re.search(r'"name"\s*:\s*"(?:'+"|".join(names)+')"', raw): return [], None, "That tool call is not valid JSON."
    answer = re.sub(r"</?tool_(?:call|response)>", "", raw).strip()
    return [], answer or None, None if answer else "The reply was empty."


def size(messages): return sum(len(m["content"].encode())+24 for m in messages)


def fit(system, history, question, exchanges, extra=0):
    """Stay inside the window: drop the oldest history first, then the oldest lookups."""
    history, exchanges = list(history), list(exchanges)
    def build(): return [system, *history, question, *(m for pair in exchanges for m in pair)]
    while size(build()) > PROMPT_BYTES-extra and (history or exchanges):
        if history: del history[:2]
        else: del exchanges[0]
    return build()


def solve(ask, run, intro, history, message):
    """Let the model look things up, then answer. `ask` sends messages to the model; `run` runs one checked call.
    Returns {"answer"} or {"propose"}, plus the names of the tools that worked."""
    tools, used, seen, exchanges, repaired = offered(message), [], set(), [], False
    system, question = {"role": "system", "content": system_text(intro, tools)}, {"role": "user", "content": clean(message)}
    history = [dict(m, content=clean(m["content"])) for m in history]
    if size([system, question]) > PROMPT_BYTES: return {"too_long": True, "used": []}
    count = 0
    while count < MAX_CALLS:
        raw = ask(fit(system, history, question, exchanges))
        calls, answer, error = parse(raw, tools)
        if answer: return {"answer": answer, "used": used}
        if error:
            if repaired: break
            repaired = True
            exchanges.append(({"role": "assistant", "content": raw[:600] or "(empty)"}, tool_response([{"error": error+" Send the corrected call, or answer without it."}])))
            continue
        results = []
        for call in calls:
            name, arguments, key = call["name"], call["arguments"], json.dumps(call, sort_keys=True)
            if name == PROPOSE["name"]:
                result = run(name, arguments)
                if "error" not in result: return {"propose": arguments["goal"], "used": used}
            elif key in seen: result = {"error": "ALREADY_CALLED"}
            elif count >= MAX_CALLS: result = {"error": "TOO_MANY_CALLS"}
            else:
                result = run(name, arguments)
                if "error" not in result: used.append(name)
            count += 1; seen.add(key); results.append(result)
        share = [json.dumps(r, ensure_ascii=False) for r in results]
        if len(results) > 1:  # Results that came back together share the space of about two.
            results = [r if len(s) <= 3000//len(results) else {"cut_short": s[:3000//len(results)]} for r, s in zip(results, share)]
        exchanges.append(({"role": "assistant", "content": "\n".join(clean_call(c) for c in calls)}, tool_response(results)))
    last = "\nNo more tools. Answer the question from what you have. If that isn't enough, say so."
    messages = fit(system, history, question, exchanges, len(last))
    messages[-1] = dict(messages[-1], content=messages[-1]["content"]+last)
    return {"answer": parse(ask(messages), tools)[1], "used": used}


def clean_call(call): return written(call["name"], {k: clean(v) for k, v in call["arguments"].items()})


def check_call(row, calls, error):
    """Score a first reply: was it well formed, the right tool, and the right arguments?"""
    first = calls[0] if calls else None
    tool = not error and (first["name"] if first else "none") in row["tools"]
    def same(want, got): return " ".join(want.lower().split()) in " ".join(got.lower().split()) or want.replace(" ", "") == got.replace(" ", "")
    wanted = row.get("arguments", {}) if first else {}
    arguments = tool and all(isinstance(first["arguments"].get(k), str) and any(same(w, first["arguments"][k]) for w in (v if isinstance(v, list) else [v])) for k, v in wanted.items())
    return {"well_formed": not error, "right_tool": tool, "right_arguments": arguments}


def evaluate(ask, intro, rows=None):
    """Ask the real teacher every saved question and score its first move. Runs no tool and trains nothing."""
    rows = rows or json.loads(QUESTIONS.read_text(encoding="utf8"))
    totals, misses = {"well_formed": 0, "right_tool": 0, "right_arguments": 0}, []
    for row in rows:
        tools = offered(row["question"])
        reply = ask([{"role": "system", "content": system_text(intro, tools)}, {"role": "user", "content": clean(row["question"])}])
        calls, _, error = parse(reply, tools)
        score = check_call(row, calls, error)
        for key in totals: totals[key] += score[key]
        if not score["right_arguments"]: misses.append({"question": row["question"], "wanted": row["tools"], "got": calls[0] if calls else error or "an answer", **score})
    return {"questions": len(rows), **totals, "misses": misses, "note": "Scores the teacher's first move only. No tool was run and nothing was trained."}
