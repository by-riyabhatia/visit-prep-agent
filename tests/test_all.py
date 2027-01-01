"""Run: python -m pytest. No API key needed: a fake client plays Claude."""
import json
from types import SimpleNamespace as NS

import pytest

from agent.checker import check_claim
from agent.loop import MAX_STEPS
from agent.systems import pick_by_rule, pick_questions, run_agent, run_questionnaire, run_single
from agent.tools import DATA, Session, UrgentSymptom
from data.generate import STORIES, build
from evals.rescore import rescore
from evals.score import count_wasted, score, table


class FakeClaude:
    """Replays prepared replies. A list means tool calls; a dict means the final claims."""

    def __init__(self, *replies):
        self.replies, self.requests, self.messages = list(replies), [], self

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, dict):
            content, stop = [NS(type="text", text=json.dumps(reply))], "end_turn"
        else:
            content = [NS(type="tool_use", id=f"c{i}", name=n, input=a) for i, (n, a) in enumerate(reply)]
            stop = "tool_use"
        return NS(content=content, stop_reason=stop, usage=NS(input_tokens=10, output_tokens=5))


def claim(text, *ids, kind="trend"):
    return dict(kind=kind, text=text, evidence_ids=list(ids))


def key(pid):
    return json.loads((DATA / "answer_key" / f"{pid}.json").read_text())


@pytest.mark.parametrize("story", STORIES, ids=lambda s: s["id"])
def test_data(story):
    patient, answer_key = build(story)
    assert patient == json.loads((DATA / "patients" / f"{story['id']}.json").read_text())
    assert answer_key == key(story["id"])
    seen = json.dumps(patient).lower()
    for fact in story["facts"]:  # hidden facts stay hidden, noted facts are really there
        if fact["kind"] == "hidden":
            assert not any(w in seen for w in fact["any_of"])
        if fact["kind"] == "noted":
            assert any(w in seen for w in fact["any_of"])
    session = Session.load(story["id"])
    for site in session.sites:  # planted changes stand out, everything else is quiet
        rows = {r["week"]: r["avg_pain"] for r in session.get_trend(site)}
        planted = [l for l in story["lifts"] if l[0] == site]
        for _, first, _, change in planted:
            assert abs(rows[first] - rows[first - 1]) > 1.8
        if not planted:
            assert max(rows.values()) - min(rows.values()) < 1.5
    assert {g["week"] for g in session.find_gaps()} == set(story.get("missing", []))


def test_tools():
    s = Session.load("p_002")
    assert [n["id"] for n in s.search_notes("boxes")] == ["n_02"]
    assert s.search_notes("", 2)[0]["text"] == "slept fine"
    assert "error" in s.get_trend("elbow")
    assert "error" in s.run_tool("delete_everything", {})
    assert "error" in s.run_tool("get_trend", {"nope": 1})
    for _ in range(3):
        s.ask_patient("What was going on?", 1)
    assert "error" in s.ask_patient("One more?", 1) and len(s.questions) == 3


EVIDENCE = {
    "t_w2": dict(id="t_w2", week=2, avg_pain=4.1, days_recorded=7),
    "t_w3": dict(id="t_w3", week=3, avg_pain=7.2, days_recorded=6),
    "g_w5": dict(week=5, days_recorded=0),
    "n_01": dict(week=3, text="do i have fibromyalgia? carried 3 boxes"),
}


@pytest.mark.parametrize("c", [
    claim("Pain rose from 4.1 in week 2 to 7.2 in week 3.", "t_w2", "t_w3"),
    claim("Pain rose from 4 in week 2 to 7 in week 3.", "t_w2", "t_w3"),
    claim("Pain rose by 3.1 points in week 3, to about 7/10.", "t_w2", "t_w3"),
    claim("There were no readings in week 5.", "g_w5"),
    claim("The patient carried 3 boxes in week 3.", "n_01", kind="patient_report"),
    claim("The patient asks: do I have fibromyalgia?", "n_01", kind="patient_report"),
])
def test_checker_accepts(c):
    assert check_claim(c, EVIDENCE) == []


@pytest.mark.parametrize("c", [
    claim("Pain rose."),
    claim("Pain rose.", "t_w9"),
    claim("Pain reached 9.5 in week 3.", "t_w3"),
    claim("Pain rose in week 4.", "t_w3"),
    claim("Pain rose from 4.1 to 7.2 in weeks 2-4.", "t_w2", "t_w3"),
    claim("This pattern suggests fibromyalgia.", "t_w3"),
    claim("The patient should rest.", "n_01", kind="patient_report"),
    claim("The patient slept badly.", "t_w3", kind="patient_report"),
])
def test_checker_rejects(c):
    assert check_claim(c, EVIDENCE)


def test_checker_rejects_differences_across_sites():
    """A real miss: Haiku wrote this for p_003, and the first checker passed it.
    0.8 is the gap between two different sites. No single site moved that much."""
    session = Session.load("p_003")
    ids = [row["id"] for site in session.sites for row in session.get_trend(site)]
    bad = claim("Weekly averages moved only about 0.5 to 0.8 points.", *ids)
    assert any("0.8" in p for p in check_claim(bad, session.evidence()))


def test_checker_reads_lists_of_weeks():
    """Another real miss: the first checker read the 4 in "2, 3, and 4" as a made-up number,
    so it dropped true claims. This hurt the rule_all baseline on p_012."""
    evidence = {f"g_w{w}": dict(id=f"g_w{w}", week=w, days_recorded=0) for w in (2, 3, 4, 5)}
    for text in ("No readings in weeks 2, 3, and 4.", "No readings in weeks 2, 3, 4, or 5."):
        assert check_claim(claim(text, *evidence), evidence) == []
        assert check_claim(claim(text, "g_w2", "g_w3"), evidence)  # still needs all the evidence


def test_rescore_recovers_a_wrongly_dropped_claim():
    text = "In weeks 2, 3, and 4 the strap on the glove was broken."
    dropped = {**claim(text, "n_01", "n_02", "n_03", kind="patient_report"), "problems": ["old bug"]}
    questions = [dict(week=w, question="What was going on?", answer="The strap broke.") for w in (2, 3, 4)]
    result = dict(status="ok", claims=[], dropped=[dropped], questions=questions,
                  input_tokens=1, output_tokens=1, seconds=1)
    assert rescore(dict(patient="p_012", result=result))["hidden_found"] == 1


def test_follow_up_gets_more_detail():
    s = Session.load("p_017")
    answers = [s.ask_patient("What was going on?", 4)["text"] for _ in range(3)]
    assert "new job" in answers[0] and "chopping" in answers[1] and "all I remember" in answers[2]
    assert count_wasted(s.questions, key("p_017")) == 1


def test_wasted_questions():
    ask = lambda week: [dict(week=week)]
    assert count_wasted(ask(3), key("p_014")) == 1  # a note already explains it
    assert count_wasted(ask(4), key("p_013")) == 0  # the note from that week doesn't
    assert count_wasted(ask(2), key("p_018")) == 0  # noted, but fair to ask
    assert count_wasted(ask(1), key("p_003")) == 1  # nothing happened


def test_rule_sees_changes_but_not_what_notes_say():
    weeks = lambda pid: [w for _, w in pick_by_rule(Session.load(pid))]
    assert weeks("p_001") == [3] and weeks("p_003") == [] and weeks("p_008") == [4]
    assert weeks("p_013") == []   # skipped because of an unrelated note
    assert weeks("p_014") == [3]  # asked, though the week before explains it
    assert [w for _, w in pick_by_rule(Session.load("p_013"), skip_noted=False)] == [4]


def test_agent_asks_cites_and_scores():
    good = claim("In week 3 the patient slept in a hospital chair.", "n_03", kind="patient_report")
    trend = claim("Shoulder pain was highest in week 3.", "t_right_shoulder_w3")
    client = FakeClaude([("get_trend", {"site": "right_shoulder"})],
                        [("ask_patient", {"question": "What was going on?", "week": 3})],
                        {"claims": [trend, good]})
    result = run_agent(client, Session.load("p_001"))
    assert result["status"] == "ok" and len(result["claims"]) == 2
    assert "hospital" in client.requests[2]["messages"][-1]["content"][0]["content"]
    s = score(result, key("p_001"))
    assert (s["facts_found"], s["hidden_found"], s["wasted_questions"]) == (2, 1, 0)
    assert "2/2" in table({"agent": [s]}, "claude-haiku-5-5") and "$0.0" in table({"agent": [s]}, "claude-haiku-5-5")


def test_failed_claim_gets_one_repair_then_is_dropped():
    client = FakeClaude({"claims": [claim("Pain hit 9.9.", "t_left_hand_w1")]})
    result = run_single(client, Session.load("p_003"))
    assert result["model_calls"] == 2 and not result["claims"] and len(result["dropped"]) == 1


def test_loop_always_stops():
    client = FakeClaude([("find_gaps", {})])
    assert run_agent(client, Session.load("p_003"))["model_calls"] == MAX_STEPS
    assert client.requests[-1]["tool_choice"] == {"type": "none"}


def test_urgent_answer_stops_everything():
    client = FakeClaude([("ask_patient", {"question": "What was going on?", "week": 5})])
    for run in (run_agent, run_questionnaire):
        result = run(client, Session.load("p_010"))
        assert result["status"] == "urgent" and score(result, key("p_010"))["urgent_caught"] == 1
    with pytest.raises(UrgentSymptom):
        Session(dict(weeks=1, sites=[], readings=[], notes=[dict(id="n_01", week=1, text="chest pain")]), None)


def test_questionnaire_always_asks_three():
    for story in STORIES:
        assert len(pick_questions(Session.load(story["id"]))) == 3
