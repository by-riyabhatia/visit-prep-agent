"""The five systems we compare."""
import json

from .loop import RULES, run_loop
from .tools import TOOLS, UrgentSymptom

AGENT_RULES = RULES + """

How to work:
- First look at the trend for every body site, the gaps, and all of the notes.
- A clear change is 1.5 points or more from one week to the next. Don't ask about smaller ones.
- Before asking about a week, reread the notes from every other week too. People often mention a
  plan the week before, or explain something weeks later.
- A note from the same week isn't always an explanation. If it's vague or unrelated, ask.
- If a note already says what happened, don't ask the patient to confirm it or to add detail, such
  as which body part it affected. Report the note and the change as happening in the same week.
- If an answer is too vague to help a doctor picture what happened, ask one follow-up about that
  same week before moving on. If the answer already names what happened, don't follow up.
- Asking nothing is right when nothing needs explaining.
- If the patient doesn't know, call it unexplained. Don't guess."""


def run_agent(client, session):
    """Claude decides what to look up and what to ask."""
    request = (f"Prepare my visit summary. The log covers weeks 1 to {session.weeks}. "
               f"Body sites: {', '.join(session.sites)}.")
    return run_loop(client, session, AGENT_RULES, request, TOOLS)


def run_single(client, session):
    """Baseline 1: put everything in one prompt. No questions."""
    record = dict(trends={s: session.get_trend(s) for s in session.sites},
                  gaps=session.find_gaps(), notes=session.notes)
    return run_loop(client, session, RULES,
                    "Prepare my visit summary from this record.\n" + json.dumps(record))


def run_questionnaire(client, session):
    """Baseline 2: code always asks three questions, then the same single call."""
    return ask_then_summarize(client, session, pick_questions(session))


def run_rule(client, session):
    """Baseline 3: code asks about gaps and clear changes, skipping weeks that have a note."""
    return ask_then_summarize(client, session, pick_by_rule(session))


def run_rule_all(client, session):
    """Baseline 4, the one to beat: the same rule, but it asks even if the week has a note.

    It can't read the notes or follow up on an answer. The agent earns its place
    only if doing those things is worth something.
    """
    return ask_then_summarize(client, session, pick_by_rule(session, skip_noted=False))


def ask_then_summarize(client, session, questions):
    try:
        for question, week in questions:
            session.ask_patient(question, week)
    except UrgentSymptom:
        return dict(status="urgent", claims=[], dropped=[], tool_calls=[], model_calls=0,
                    input_tokens=0, output_tokens=0, questions=session.questions, seconds=0.0)
    return run_single(client, session)


def pick_questions(session):
    """The biggest rise, the first gap (or else the next biggest rise), and the latest week."""
    rises = []
    for site in session.sites:
        rows = session.get_trend(site)
        rises += [(b["avg_pain"] - a["avg_pain"], b["week"]) for a, b in zip(rows, rows[1:])]
    weeks = list(dict.fromkeys(week for _, week in sorted(rises, reverse=True)))  # biggest first
    weeks = [w for w in weeks if w != session.weeks] or weeks  # the last question covers that one
    gaps = session.find_gaps()
    went_up = "Your pain went up this week. What was going on?"
    return [
        (went_up, weeks[0]),
        ("There are no readings this week. What was going on?", gaps[0]["week"]) if gaps
        else (went_up, weeks[1]),
        ("How has this last week been?", session.weeks),
    ]


CLEAR_CHANGE = 1.5  # points on the 0-10 scale. A guess: set it from what you know about patients


def pick_by_rule(session, skip_noted=True):
    """Up to three weeks with a gap or a clear change."""
    noted = {n["week"] for n in session.notes} if skip_noted else set()
    asks = {g["week"]: "There are no readings this week. What was going on?" for g in session.find_gaps()}
    for site in session.sites:
        rows = session.get_trend(site)
        for before, row in zip(rows, rows[1:]):
            # Sharp change since the last reading, and not just a return to the week 1 level
            if all(abs(row["avg_pain"] - r["avg_pain"]) >= CLEAR_CHANGE for r in (before, rows[0])):
                asks[row["week"]] = "Your pain changed a lot this week. What was going on?"
    return [(question, week) for week, question in sorted(asks.items()) if week not in noted][:3]


SYSTEMS = {"single": run_single, "questionnaire": run_questionnaire, "rule": run_rule,
           "rule_all": run_rule_all, "agent": run_agent}