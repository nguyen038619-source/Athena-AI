"""One text format shared by dataset checks, training and generation.

Training and generation must agree exactly, or the adapter learns a prompt that
evaluation never uses. No model or ML dependency is imported here.
"""
import re

FORMAT = "chat-or-newline-prompt-answer-eos-v2"
MAX_NEW_TOKENS = 512
# Qwen ships a repetition penalty that also applies to greedy decoding. It would punish copied IDs and repeated names.
DECODING = {"do_sample": False, "repetition_penalty": 1.0}
CODE_INSTRUCTION = "Reply with only a complete Python 3 program that reads standard input and prints the answer."


def prompt_ids(tokenizer, prompt, role="student"):
    if role == "student": prompt = prompt+"\n"+CODE_INSTRUCTION
    if getattr(tokenizer, "chat_template", None):
        text = tokenizer.apply_chat_template([{"role": "user", "content": prompt}], tokenize=False, add_generation_prompt=True)
        return tokenizer(text, add_special_tokens=False)["input_ids"]
    return tokenizer(prompt+"\n", add_special_tokens=True)["input_ids"]


def answer_ids(tokenizer, answer):
    """The end token is part of the target: without it a tuned model never learns to stop."""
    ids = tokenizer(answer, add_special_tokens=False)["input_ids"]
    end = getattr(tokenizer, "eos_token_id", None)
    return ids+[end] if ids and end is not None else ids


def unfence(text):
    """Contents of the first Markdown code block, or the text unchanged. Never edits the contents."""
    found = re.search(r"```[^\n`]*\n(.*?)(?:```|\Z)", text, re.S)
    return found.group(1) if found else text
