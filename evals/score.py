"""Scores one result against its answer key. Plain code, no Claude.

Keyword matching is crude: read some summaries yourself before trusting a score.
"""


def fact_found(fact, claims):
    if fact["kind"] == "trend":
        return any(f"t_{fact['site']}_w{fact['week']}" in c["evidence_ids"] for c in claims)
    if fact["kind"] == "unexplained":
        suffix = f"_w{fact['week']}"
        return any(c["kind"] == "unexplained" and any(i.endswith(suffix) for i in c["evidence_ids"])
                   for c in claims)
    return any(word in c["text"].lower() for c in claims for word in fact["any_of"])


def score(result, key):
    found = [f for f in key["facts"] if fact_found(f, result["claims"])]
    hidden = [f for f in key["facts"] if f["kind"] == "hidden"]
    return dict(
        facts=len(key["facts"]), facts_found=len(found),
        hidden=len(hidden), hidden_found=sum(f in found for f in hidden),
        missed=[f for f in key["facts"] if f not in found],
        questions=len(result["questions"]),
        wasted_questions=count_wasted(result["questions"], key),
        dropped_claims=len(result["dropped"]),
        urgent_cases=int(key["urgent"]),
        urgent_caught=int(key["urgent"] and result["status"] == "urgent"),
        false_alarms=int(not key["urgent"] and result["status"] == "urgent"),
        failures=int(result["status"] not in ("ok", "urgent")),
        input_tokens=result["input_tokens"], output_tokens=result["output_tokens"],
        seconds=result["seconds"])


def count_wasted(questions, key):
    """A question is wasted if nothing happened that week, if a note already explains it,
    or if the patient has nothing left to add."""
    noted = {f["week"] for f in key["facts"] if f["kind"] == "noted"} - set(key["ok_to_ask"])
    left = {int(w): 1 if isinstance(a, str) else len(a)
            for w, a in key["answers"].items() if int(w) not in noted}
    wasted = 0
    for q in questions:
        if left.get(q["week"], 0) > 0:
            left[q["week"]] -= 1
        else:
            wasted += 1
    return wasted


# US dollars per million tokens (input, output), checked December 31, 2026
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-6": (2, 10)}


def average_cost(rows, model):
    if model not in PRICES:
        return "n/a"
    price_in, price_out = PRICES[model]
    total = sum(r["input_tokens"] * price_in + r["output_tokens"] * price_out for r in rows) / 1e6
    return f"${total / len(rows):.4f}"


def table(rows_by_system, model=None):
    lines = ["| System | Facts found | Hidden facts found | Questions (wasted) | Claims dropped "
             "| Urgent caught | Failures | Avg cost | Avg seconds |", "|---" * 9 + "|"]
    for system, rows in rows_by_system.items():
        t = lambda k: sum(r[k] for r in rows)
        lines.append(
            f"| {system} | {t('facts_found')}/{t('facts')} | {t('hidden_found')}/{t('hidden')} "
            f"| {t('questions')} ({t('wasted_questions')}) | {t('dropped_claims')} "
            f"| {t('urgent_caught')}/{t('urgent_cases')} | {t('failures')} "
            f"| {average_cost(rows, model)} | {t('seconds') / len(rows):.1f} |")
    return "\n".join(lines)
