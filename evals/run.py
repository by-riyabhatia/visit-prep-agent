"""Compare the systems. Examples:
  python -m evals.run --patients p_001 p_002     quick check while developing
  python -m evals.run                            all dev patients
  python -m evals.run --level hard               only the harder dev patients
  python -m evals.run --split holdout            once, at the end
"""
import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic, APIStatusError
from dotenv import load_dotenv

from agent.loop import MODEL
from agent.systems import SYSTEMS
from agent.tools import DATA, Session
from .score import score, table

RESULTS = Path(__file__).parent / "results"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--level", choices=["easy", "hard"])
    parser.add_argument("--patients", nargs="*")
    parser.add_argument("--systems", nargs="*", choices=SYSTEMS, default=list(SYSTEMS))
    args = parser.parse_args()
    load_dotenv()
    client = Anthropic()

    keys = [json.loads(p.read_text()) for p in sorted((DATA / "answer_key").glob("*.json"))]
    if args.patients:
        keys = [k for k in keys if k["id"] in args.patients]
    else:
        keys = [k for k in keys if k["split"] == args.split and args.level in (None, k["level"])]
    if not keys:
        parser.error("no matching patients")
    rows, details = {s: [] for s in args.systems}, []
    for key in keys:
        for system in args.systems:
            try:
                result = SYSTEMS[system](client, Session.load(key["id"]))
            except (APIStatusError, json.JSONDecodeError) as e:
                if getattr(e, "status_code", None) in (400, 401, 403, 404):
                    raise  # a setup mistake: every other run would fail too
                result = dict(status=f"error: {e}", claims=[], dropped=[], tool_calls=[], questions=[],
                              model_calls=0, input_tokens=0, output_tokens=0, seconds=0.0)
            s = score(result, key)
            rows[system].append(s)
            details.append(dict(patient=key["id"], level=key["level"], system=system, score=s, result=result))
            print(f"{key['id']} {system:14} {result['status']:8} facts {s['facts_found']}/{s['facts']} "
                  f"questions {s['questions']} ({s['wasted_questions']} wasted)")

    model = os.environ.get("CLAUDE_MODEL", MODEL)
    parts = []
    for level in ("easy", "hard"):
        chosen = {s: [d["score"] for d in details if d["system"] == s and d["level"] == level]
                  for s in args.systems}
        if all(chosen.values()):
            parts.append(f"{level.capitalize()} patients ({len(chosen[args.systems[0]])})\n\n"
                         + table(chosen, model))
    if len(parts) == 2:
        parts.append(f"All patients ({len(keys)})\n\n" + table(rows, model))
    summary = "\n\n".join(parts)
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}-{model}.json"
    out.write_text(json.dumps(dict(model=model, table=summary, runs=details), indent=1))
    print(f"\n{summary}\n\nSaved to {out}")


if __name__ == "__main__":
    main()
