"""Exercises the Claude tool-use loop with a scripted fake Messages API."""
from types import SimpleNamespace as NS

from app.ai import llm


def _block(kind, **kw):
    return NS(type=kind, **kw)


class FakeMessages:
    def __init__(self, script):
        self.script, self.calls = list(script), []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        content, stop = self.script.pop(0)
        return NS(content=content, stop_reason=stop, model=kwargs["model"],
                  usage=NS(input_tokens=100, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0))


def _new_app(client, tokens):
    from app.services.samples import SAMPLE_DATA

    pid = next(p["id"] for p in client.get("/api/v1/products", headers=tokens["rm"]).json() if p["code"] == "PL-STD")
    r = client.post("/api/v1/applications", json={"product_id": pid, "data": SAMPLE_DATA}, headers=tokens["rm"])
    return r.json()["id"]


def test_claude_agent_loop_runs_tools_and_records_overview(client, tokens, monkeypatch):
    from app.ai import agents
    from app.core.database import SessionLocal

    final = {"executive_summary": "Solid applicant.", "recommendation": "APPROVE_WITH_CONDITIONS", "risk_rating": "LOW",
             "applicant_profile": "p", "repayment_capacity": "r", "collateral_assessment": "none",
             "strengths": ["Stable job"], "risks": [], "missing_information": [],
             "policy_findings": [{"topic": "DBR", "status": "COMPLIANT", "detail": "ok", "citation": "KB-1#4"}],
             "suggested_conditions": ["Salary transfer"]}
    script = [
        ([_block("text", text="Reviewing."), _block("tool_use", id="t1", name="calculate_affordability", input={}),
          _block("tool_use", id="t2", name="search_credit_policy", input={"query": "maximum debt burden ratio"})], "tool_use"),
        ([_block("tool_use", id="t3", name="submit_credit_overview", input=final)], "tool_use"),
    ]
    fake = FakeMessages(script)
    provider = llm.AnthropicProvider.__new__(llm.AnthropicProvider)
    import anthropic
    provider._anthropic = anthropic
    provider.client = NS(messages=fake, beta=NS(messages=fake))
    monkeypatch.setattr(agents, "get_provider", lambda db: (provider, "claude-opus-5-5"))

    with SessionLocal() as db:
        app_id = _new_app(client, tokens)
        overview = agents.run_credit_overview(db, app_id)
    assert overview["mode"] == "llm" and overview["recommendation"] == "APPROVE_WITH_CONDITIONS"
    assert overview["citations"], "search_credit_policy results must be captured as citations"
    first = fake.calls[0]
    assert first["model"] == "claude-opus-5-5" and first["output_config"] == {"effort": "high"} or \
        first["output_config"]["effort"] in ("high", "xhigh")
    assert first["betas"] == [llm.FALLBACK_BETA] and first["fallbacks"] == "default"
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    # Tool results were sent back in one user message, matched by id
    second_msgs = fake.calls[1]["messages"]
    results = second_msgs[2]["content"]  # [user, assistant(tool_use), user(tool_results), ...]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert any(t["name"] == "submit_credit_overview" and t.get("strict") for t in first["tools"])


def test_refusal_falls_back_to_deterministic(client, tokens, monkeypatch):
    from app.ai import agents
    from app.core.database import SessionLocal

    fake = FakeMessages([([], "refusal")])
    provider = llm.AnthropicProvider.__new__(llm.AnthropicProvider)
    import anthropic
    provider._anthropic = anthropic
    provider.client = NS(messages=fake, beta=NS(messages=fake))
    monkeypatch.setattr(agents, "get_provider", lambda db: (provider, "claude-opus-5-5"))
    with SessionLocal() as db:
        app_id = _new_app(client, tokens)
        overview = agents.run_credit_overview(db, app_id)
    assert overview["mode"] == "fallback" and "declined" in overview["error"]
