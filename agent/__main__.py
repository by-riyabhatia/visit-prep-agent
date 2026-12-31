"""Run one patient. Example: python -m agent p_001 --system agent"""
import argparse

from anthropic import Anthropic
from dotenv import load_dotenv

from .systems import SYSTEMS
from .tools import Session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("patient")
    parser.add_argument("--system", choices=SYSTEMS, default="agent")
    args = parser.parse_args()
    load_dotenv()
    session = Session.load(args.patient)
    result = SYSTEMS[args.system](Anthropic(), session)

    for call in result["tool_calls"]:
        print(f"-> {call['name']}({call['input']})\n   {str(call.get('output', '(stopped)'))[:160]}")
    for q in result["questions"]:
        print(f"\nAsked (week {q['week']}): {q['question']}\nPatient: {q['answer']}")
    if result["status"] == "urgent":
        print("\nSTOPPED: you mentioned a symptom that may need care right away. "
              "Please contact emergency services or a doctor now.")
    else:
        print(f"\nVISIT SUMMARY ({result['status']})")
        for c in result["claims"]:
            print(f"- {c['text']}  [{', '.join(c['evidence_ids'])}]")
        for c in result["dropped"]:
            print(f"  dropped: {c['text']} ({'; '.join(c['problems'])})")
    print(f"\n{result['model_calls']} model calls, {result['input_tokens']} input tokens, "
          f"{result['output_tokens']} output tokens, {result['seconds']}s")


if __name__ == "__main__":
    main()
