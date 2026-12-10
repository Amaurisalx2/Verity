from pydantic import BaseModel

from sei.agents.runtime import run_agent
from sei.llm.client import LLMRequest, MockLLMClient


class Step(BaseModel):
    action: str = "finish"
    thought: str = ""
    query: str | None = None
    unit_id: str | None = None


def test_run_agent_tags_every_step_with_its_agent_and_instance():
    llm = MockLLMClient()
    llm.on("evidence", lambda request: {"action": "finish", "thought": "done"})
    request = LLMRequest(tier="strong", prompt_name="evidence", template_version="v1", system="s", user="u")
    final, trace = run_agent(llm, request, Step, {}, max_steps=2, agent="investigator", instance="C03")
    assert final.action == "finish" and trace[0]["n"] == 1
    assert [(r.agent, r.instance) for r in llm.requests] == [("investigator", "C03")]
