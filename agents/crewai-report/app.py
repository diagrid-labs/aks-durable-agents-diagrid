"""The report crew: a durable CrewAI agent on Diagrid.

CrewAI drives its own loop, so there is no graph here â€” the agent is its role,
its goal, its backstory and its tools. DaprWorkflowAgentRunner turns that loop
into a workflow with two activities: one model turn per call_llm_activity, one
tool call per execute_tool_activity. The grain is one checkpoint per tool call
however the model batches them.

Azure OpenAI is configured through litellm's own environment variables rather
than through LLM() arguments on purpose. call_llm_activity rebuilds the model
call inside the activity from the model name, the messages and the tool
definitions â€” arguments passed to the constructor here do not survive that
rebuild, but the environment does, because the activity runs in this process.
"""

from __future__ import annotations

import os
import sys
import threading

# Checked above the framework imports: crewai and litellm are slow to load, and
# a missing key would otherwise surface a minute into a run as a stack trace
# from deep inside an activity, which reads as a Diagrid fault and is not one.
_MISSING = [
    name
    for name in ("AZURE_API_KEY", "AZURE_API_BASE", "AZURE_OPENAI_DEPLOYMENT")
    if not os.environ.get(name)
]
if _MISSING:
    sys.exit(f"FATAL: {', '.join(_MISSING)} not set. The crew cannot reach a model.")

os.environ.setdefault("AZURE_API_VERSION", "2025-04-01-preview")

from crewai import LLM, Agent  # noqa: E402
from crewai.tools import tool as as_tool  # noqa: E402
from dapr.ext.workflow import DaprWorkflowClient  # noqa: E402
from diagrid.agent.crewai import DaprWorkflowAgentRunner  # noqa: E402

from readiness import Readiness, serve_readiness  # noqa: E402
from tools import TOOLS  # noqa: E402

AGENT_NAME = os.environ.get("AGENT_NAME", "report-crew")
APP_PORT = int(os.environ.get("APP_PORT", "5002"))
READINESS_PORT = int(os.environ.get("READINESS_PORT", "8081"))
# litellm routes on the "azure/" prefix; the rest is the deployment name, not
# the model name. They happen to match here, and will not always.
MODEL = f"azure/{os.environ['AZURE_OPENAI_DEPLOYMENT']}"

agent = Agent(
    role="Research writer",
    goal="Produce a short, sourced outline for the topic you are given.",
    backstory=(
        "You work through a topic in order: find the sources, read the "
        "background, then draft the outline. You use one tool at a time and "
        "build each step on the last one's answer."
    ),
    tools=[as_tool(function) for function in TOOLS],
    # provider="litellm" on purpose. Left alone, CrewAI routes an "azure/"
    # model to its own native Azure provider, which is a separate install and
    # a different service: it fails at import with "Azure AI Inference native
    # provider not available". is_litellm=True does NOT prevent that, and nor
    # does a deployment name that is not a known model id - both were tried.
    # Naming the provider is what makes the route fall through to litellm,
    # which is also what call_llm_activity uses once the run is durable, so
    # there is one model path rather than two.
    llm=LLM(model=MODEL, temperature=0, provider="litellm"),
    verbose=True,
)

runner = DaprWorkflowAgentRunner(agent=agent, name=AGENT_NAME)


def main() -> None:
    readiness = Readiness(runner.workflow_name)
    threading.Thread(
        target=serve_readiness, args=(readiness, READINESS_PORT), daemon=True
    ).start()
    threading.Thread(
        target=readiness.probe_until_ready, args=(DaprWorkflowClient(),), daemon=True
    ).start()

    print(f"STARTING: {AGENT_NAME} on port {APP_PORT}, readiness on {READINESS_PORT}", flush=True)
    runner.serve(port=APP_PORT)


if __name__ == "__main__":
    main()
