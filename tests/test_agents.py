"""Agent tests run offline against a fake client that mimics the Anthropic Messages API."""
import datetime as dt
from types import SimpleNamespace as NS

from retr_report.agents import commentator, investigator
from retr_report.metrics import quarter_stats

THRU = dt.date(2026, 12, 31)


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return self.replies.pop(0)


def text_reply(t):
    return NS(content=[NS(type="text", text=t)], stop_reason="end_turn")


def stats(rows):
    return quarter_stats(rows, "2026Q4"), quarter_stats(rows, "2026Q3")


def test_template_commentary_uses_only_known_numbers(rows):
    cur, prev = stats(rows)
    sheet = "\n".join(commentator.facts(cur, prev, "2026Q4", "2026Q3", THRU, False))
    text = commentator.template(cur, prev, "2026Q4", "2026Q3", THRU, False)
    assert text and not commentator.unsupported(text, sheet)


def test_guardrail_rejects_invented_numbers_then_accepts_fix(rows):
    cur, prev = stats(rows)
    good = f"Sales reached {cur['n']} this quarter."
    client = FakeClient([text_reply("Volume hit $999.9M on 4,321 units."), text_reply(good)])
    text, source = commentator.write(cur, prev, "2026Q4", "2026Q3", THRU, False, client, "m")
    assert (text, source) == (good, "agent")
    assert "999.9" in client.calls[1]["messages"][-1]["content"]


def test_guardrail_falls_back_to_template(rows):
    cur, prev = stats(rows)
    client = FakeClient([text_reply("Up 900% to $1.2B."), text_reply("Still 900%.")])
    text, source = commentator.write(cur, prev, "2026Q4", "2026Q3", THRU, False, client, "m")
    assert source == "template" and text == commentator.template(cur, prev, "2026Q4", "2026Q3", THRU, False)


def test_investigator_returns_structured_finding(by_doc, cfg):
    r = by_doc["7000222"]
    submit = NS(type="tool_use", name="submit_finding",
                input={"related_probability": 0.2, "units_estimate": 4, "units_confidence": 1.7,
                       "summary": "Listing shows a fourplex.", "sources": [{"title": "Listing", "url": "https://x.test/1"},
                                                                          {"title": "bad", "url": "javascript:1"}]})
    client = FakeClient([NS(content=[NS(type="server_tool_use", name="web_search")], stop_reason="pause_turn"),
                         NS(content=[submit], stop_reason="tool_use")])
    f = investigator.investigate(r, client, cfg)
    assert f["doc"] == "7000222" and f["units_estimate"] == 4 and f["units_confidence"] == 1.0
    assert [s["url"] for s in f["sources"]] == ["https://x.test/1"]
    assert "far below the typical sale" in client.calls[0]["messages"][0]["content"]
    tools = client.calls[0]["tools"]
    assert tools[0]["type"] == cfg["agents"]["web_search_tool"] and tools[1]["name"] == "submit_finding"
