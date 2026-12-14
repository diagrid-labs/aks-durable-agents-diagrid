"""The ticket agent: a LangGraph ReAct loop that survives losing its pod.

The graph is ordinary LangGraph. What makes it durable is the runner: every
node becomes a workflow activity, so a completed step is written to workflow
history before the next one starts. Kill the pod mid-run and the replacement
replays the history, skips the work already done, and carries on from the
step that was in flight.

Serving:
  POST /agent/run              on APP_PORT, from the Diagrid runner
  GET  /agent/run/{id}         on APP_PORT, from the Diagrid runner
  GET  /healthz/ready          on READINESS_PORT, from this file

Readiness is on its own port because the runner builds its own FastAPI app
inside serve() and does not expose it. A second tiny server is a smaller
price than reaching into the package's internals, which would break on any
version bump.
"""

from __future__ import annotations

import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from dapr.ext.workflow import DaprWorkflowClient
from diagrid.agent.langgraph import DaprWorkflowGraphRunner
from langchain_openai import AzureChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from readiness import Readiness
from tools import TOOLS

AGENT_NAME = os.environ.get("AGENT_NAME", "ticket-agent")
APP_PORT = int(os.environ.get("APP_PORT", "5001"))
READINESS_PORT = int(os.environ.get("READINESS_PORT", "8081"))

SYSTEM_PROMPT = (
    "You are a support agent. For the ticket you are given, classify it, look "
    "up the order, check the refund policy, and draft a reply, using the tools "
    "in that order. Call one tool at a time and use each tool's answer in the "
    "next step. When you have the draft, reply with its draft id and one "
    "sentence on what you decided."
)


def build_model() -> AzureChatOpenAI:
    """The Azure OpenAI model, configured from the environment.

    Fails loudly and specifically: a model misconfiguration otherwise shows up
    as a workflow that retries a failing activity forever, which looks like a
    Diagrid problem on stage and is not one.
    """
    missing = [
        name
        for name in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT")
        if not os.environ.get(name)
    ]
    if missing:
        sys.exit(f"FATAL: {', '.join(missing)} not set. The agent cannot reach a model.")

    return AzureChatOpenAI(
        azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
        azure_deployment=os.environ["AZURE_OPENAI_DEPLOYMENT"],
        api_version=os.environ.get("AZURE_OPENAI_API_VERSION", "2025-04-01-preview"),
        temperature=0,
    )


def build_graph() -> StateGraph:
    """A ReAct loop: the model picks a tool, the tools run, round again."""
    model = build_model().bind_tools(TOOLS)

    def officer(state: MessagesState) -> dict:
        messages = state["messages"]
        if not any(m.type == "system" for m in messages):
            messages = [("system", SYSTEM_PROMPT), *messages]
        return {"messages": [model.invoke(messages)]}

    graph = StateGraph(MessagesState)
    graph.add_node("officer", officer)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.add_edge(START, "officer")
    graph.add_conditional_edges("officer", tools_condition, {"tools": "tools", END: END})
    graph.add_edge("tools", "officer")
    return graph


def serve_readiness(readiness: Readiness, port: int) -> None:
    """Answer GET /healthz/ready on its own port, forever."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
            if self.path.rstrip("/") != "/healthz/ready":
                self.send_error(404)
                return
            code = readiness.status_code
            body = b"ready\n" if code == 200 else b"waiting for the workflow backend\n"
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            """Silence it: kubelet probes every few seconds and the demo
            audience reads this log."""

    HTTPServer(("0.0.0.0", port), Handler).serve_forever()


def main() -> None:
    runner = DaprWorkflowGraphRunner(graph=build_graph(), name=AGENT_NAME)
    readiness = Readiness(runner.workflow_name)

    threading.Thread(
        target=serve_readiness, args=(readiness, READINESS_PORT), daemon=True
    ).start()
    # Daemon, and started before serve(): the probe cannot succeed until this
    # app's own port is answering, so waiting for it inline would deadlock
    # against its own precondition.
    threading.Thread(
        target=readiness.probe_until_ready, args=(DaprWorkflowClient(),), daemon=True
    ).start()

    print(f"STARTING: {AGENT_NAME} on port {APP_PORT}, readiness on {READINESS_PORT}", flush=True)
    runner.serve(port=APP_PORT)


if __name__ == "__main__":
    main()
