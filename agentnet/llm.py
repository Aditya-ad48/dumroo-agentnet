"""Run the same network with Groq models as the coders: python -m agentnet.llm"""
import os, re, sys
import requests
from .network import Halted
from .tasks import TASKS
from .world import build

URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = {"Coder-Alpha": os.environ.get("MODEL_ALPHA", "openai/gpt-oss-20b"),
          "Coder-Beta": os.environ.get("MODEL_BETA", "openai/gpt-oss-120b")}
SYSTEM = ("You fix one buggy Python function. Reply with only the corrected function in a "
          "python code block. Keep its name and signature. Do not use imports.")

class LLMError(Exception):
    """An API problem, which must not count against an agent's reputation."""

def extract_code(text: str) -> str:
    block = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
    return (block.group(1) if block else text).strip()

def solver(model: str, api_key: str):
    def solve(task, hint):
        prompt = f"Task: {TASKS[task]['spec']}\n\nBuggy code:\n{TASKS[task]['buggy']}"
        if hint:
            prompt += f"\n\nYour last fix failed: {hint}. Check edge cases and try again."
        body = {"model": model, "temperature": 0.2,
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}
        try:
            reply = requests.post(URL, json=body, timeout=60, headers={"Authorization": f"Bearer {api_key}"})
            reply.raise_for_status()
            return extract_code(reply.json()["choices"][0]["message"]["content"] or "")
        except requests.HTTPError:
            raise LLMError(f"{model}: HTTP {reply.status_code}: {reply.text[:300]}")
        except (requests.RequestException, KeyError, ValueError) as e:
            raise LLMError(f"{model}: {type(e).__name__}: {e}")
    return solve

def main():
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        sys.exit("Set GROQ_API_KEY first.")
    net, team = build(db="agentnet.db", stop_file="STOP")
    net.delay = float(os.environ.get("DELAY", "0"))
    for name, model in MODELS.items():
        team[name].solve = solver(model, api_key)
        net.log.add("MODEL", name, model)
        print(f"{name} uses {model}")
    try:
        for task in TASKS:
            net.solve(team["Planner"], task)
        print("\nlog head (keep a copy):", net.log.head)
    except Halted as e:
        print(f"\nHALTED by human: {e}")
    except LLMError as e:
        sys.exit(f"\nLLM call failed, no penalty recorded. {e}")

if __name__ == "__main__":
    main()
