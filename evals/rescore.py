"""Rescore saved results with the current checker and answer key. Makes no Claude calls.
Run: python -m evals.rescore

Why this exists: after the holdout runs, reading the output showed two scoring bugs.
  1. The checker misread lists such as "weeks 2, 3, and 4" and dropped true claims.
  2. For p_019, "slipped on the steps" didn't count as reporting a fall.
Both fixes apply to every system, and the original scores are shown next to the new ones.

Limit: this rechecks the claims in the final answer. If the old checker made Claude
reword or remove a claim before that, the first version is lost.
"""
import json
from pathlib import Path

from agent.checker import check
from agent.systems import SYSTEMS
from agent.tools import DATA, Session
from .score import score

RESULTS = Path(__file__).parent / "results"


def rescore(run):
    """Score one saved run again."""
    result = dict(run["result"])
    key = json.loads((DATA / "answer_key" / f"{run['patient']}.json").read_text())
    if result["status"] == "ok":
        # Replay the saved answers so that the notes get the same evidence IDs
        patient = json.loads((DATA / "patients" / f"{run['patient']}.json").read_text())
        answers = iter([q["answer"] for q in result["questions"]])
        session = Session(patient, lambda question, week: next(answers))
        for q in result["questions"]:
            session.ask_patient(q["question"], q["week"])
        claims = result["claims"] + [{k: v for k, v in c.items() if k != "problems"}
                                     for c in result["dropped"]]
        result["claims"], result["dropped"] = check(claims, session.evidence())
    return score(result, key)


def main():
    runs = {"dev": [], "holdout": []}
    used = {"dev": 0, "holdout": 0}
    for path in sorted(RESULTS.glob("*.json")):
        saved = json.loads(path.read_text())["runs"]
        if {r["system"] for r in saved} != set(SYSTEMS):
            continue  # only the final comparisons, which ran every system
        key = json.loads((DATA / "answer_key" / f"{saved[0]['patient']}.json").read_text())
        runs[key["split"]] += saved
        used[key["split"]] += 1

    lines = []
    for split, title in (("dev", "Development"), ("holdout", "Holdout")):
        if not runs[split]:
            continue
        patients = len({r["patient"] for r in runs[split]})
        lines += [f"{title}: {patients} patients, {used[split]} runs each, totals across runs", "",
                  "| System | Hidden facts, as first scored | Hidden facts, corrected "
                  "| All facts, as first scored | All facts, corrected | Questions (wasted) "
                  "| True claims restored |", "|---" * 7 + "|"]
        for system in SYSTEMS:
            mine = [r for r in runs[split] if r["system"] == system]
            old, new = [r["score"] for r in mine], [rescore(r) for r in mine]
            t = lambda rows, k: sum(s[k] for s in rows)
            lines.append(
                f"| {system} | {t(old, 'hidden_found')}/{t(old, 'hidden')} "
                f"| {t(new, 'hidden_found')}/{t(new, 'hidden')} "
                f"| {t(old, 'facts_found')}/{t(old, 'facts')} | {t(new, 'facts_found')}/{t(new, 'facts')} "
                f"| {t(new, 'questions')} ({t(new, 'wasted_questions')}) "
                f"| {t(old, 'dropped_claims') - t(new, 'dropped_claims')} |")
        lines.append("")
    text = "\n".join(lines)
    (RESULTS / "final_scores.md").write_text(text)
    print(text + f"\nSaved to {RESULTS / 'final_scores.md'}")


if __name__ == "__main__":
    main()
