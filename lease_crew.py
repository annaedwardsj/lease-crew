"""Lease Review Crew: a durable CrewAI agent that won't quit.

A CrewAI agent reviews a residential lease in three durable steps:

  TOOL 1  Extract clauses     (instant)  -> saves Clause nodes to Relate
  TOOL 2  Research NY law     (slow ~10s, the crash window) -> saves VIOLATES links
  TOOL 3  Draft findings memo (instant)  -> writes memo_<run>.md, links it in Relate

Diagrid wraps the agent in a Dapr workflow, so every LLM call and every tool
call is a checkpoint. Kill the process during TOOL 2, restart it, and the run
resumes at TOOL 2: TOOL 1 is NOT re-executed and its tokens are not spent again.

Adapted from Diagrid's CrewAI crash-recovery quickstart
(github.com/diagridio/catalyst-quickstarts, agents/crewai/crash_test.py).

DEMO ONLY: sample lease, paraphrased rules, not legal advice.
"""

import asyncio
import json
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

import uvicorn
from crewai import Agent, Task
from crewai.tools import tool
from dapr.ext.workflow import DaprWorkflowClient
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from diagrid.agent.crewai import DaprWorkflowAgentRunner

import graph
from legal_data import LEASE_CLAUSES, NY_RULES, SAMPLE_LEASE_NAME

AGENT_NAME = os.environ.get("AGENT_NAME", "lease-crew")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")


# ── Tools (each becomes a durable Dapr workflow activity) ─────────────────────
# Order matters: TOOL 1 finishes instantly, so Diagrid has recorded its result
# before TOOL 2 starts. The crash lands inside TOOL 2, and after the restart
# TOOL 1's log lines must NOT appear again. That absence is the proof.

@tool("Step 1 - Extract lease clauses")
def step_one_extract(lease_name: str) -> str:
    """Extract the key clauses from the residential lease. This is the first step."""
    print(f">>> TOOL 1 (Clause Extractor): reading '{SAMPLE_LEASE_NAME}'...", flush=True)
    graph.save_clauses(SAMPLE_LEASE_NAME, LEASE_CLAUSES)
    lines = [f"{c['id']} [{c['heading']}]: {c['text']}" for c in LEASE_CLAUSES]
    print(f">>> TOOL 1 COMPLETE: extracted {len(LEASE_CLAUSES)} clauses", flush=True)
    return ("Extracted clauses:\n" + "\n".join(lines)
            + "\nNow call step_two___research_ny_law with these clauses.")


# Seconds into TOOL 2 at which this process kills itself, or None. Set per
# request; read-and-cleared by TOOL 2 so a resumed run never re-arms a kill.
_self_kill_seconds: Optional[int] = None


@tool("Step 2 - Research NY law")
def step_two_research(clauses: str) -> str:
    """Check each extracted clause against New York landlord-tenant law. This is the second step."""
    delay = int(os.environ.get("CRASH_DELAY_SECONDS", "10"))
    global _self_kill_seconds
    armed, _self_kill_seconds = _self_kill_seconds, None
    if armed:
        print(f">>> TOOL 2 (Legal Researcher): checking clauses against NY law over ~{delay}s. "
              f"This process will crash itself {armed}s in (kill_after_seconds). "
              "It resumes on restart.", flush=True)
        _arm_self_kill(armed)
    else:
        print(f">>> TOOL 2 (Legal Researcher): checking clauses against NY law over ~{delay}s. "
              "KILL THE APP NOW to test crash recovery (POST /crash/kill). "
              "It resumes on restart.", flush=True)

    findings = []
    per_clause = delay / max(len(LEASE_CLAUSES), 1)
    for c in LEASE_CLAUSES:
        time.sleep(per_clause)  # stands in for slow statute research
        rule = NY_RULES.get(c["id"])
        if rule:
            print(f">>> TOOL 2:   {c['id']} {c['heading']}: ISSUE ({rule['cite']})", flush=True)
            graph.save_violation(c["id"], rule["cite"], rule["rule"], rule["issue"])
            findings.append(f"{c['id']} [{c['heading']}] - {rule['issue']} ({rule['cite']})")
        else:
            print(f">>> TOOL 2:   {c['id']} {c['heading']}: OK", flush=True)

    print(f">>> TOOL 2 COMPLETE: {len(findings)} issues found", flush=True)
    return ("Findings:\n" + "\n".join(findings)
            + "\nNow call step_three___draft_findings_memo with these findings.")


# The workflow instance id of the current run, so the memo file is named after it.
_current_run_id: Optional[str] = None


@tool("Step 3 - Draft findings memo")
def step_three_draft(findings: str) -> str:
    """Draft a short findings memo for attorney review. This is the third and final step."""
    print(">>> TOOL 3 (Drafter): drafting findings memo...", flush=True)
    memo_id = _current_run_id or "latest"
    flagged = [c for c in LEASE_CLAUSES if c["id"] in NY_RULES]

    lines = [
        f"# Lease Review Memo ({memo_id})",
        "",
        f"**Lease:** {SAMPLE_LEASE_NAME}",
        "**Status:** DRAFT for attorney review. Demo data, not legal advice.",
        "",
        f"## Summary\n\n{len(flagged)} of {len(LEASE_CLAUSES)} clauses appear "
        "unenforceable or noncompliant under New York law.",
        "",
        "## Findings",
        "",
    ]
    for c in flagged:
        r = NY_RULES[c["id"]]
        lines += [
            f"### {c['id']}. {c['heading']}",
            f"- **Lease says:** {c['text']}",
            f"- **Issue:** {r['issue']}",
            f"- **Authority:** {r['cite']}: {r['rule']}",
            "",
        ]
    path = f"memo_{memo_id}.md"
    with open(path, "w") as f:
        f.write("\n".join(lines))
    graph.save_memo(memo_id, [c["id"] for c in flagged])

    print(f">>> TOOL 3 COMPLETE: memo written to {path}", flush=True)
    return f"Memo drafted ({path}) with {len(flagged)} findings. All steps complete!"


# ── Agent ─────────────────────────────────────────────────────────────────────
agent = Agent(
    role="Lease Review Crew",
    goal="Review a residential lease by executing exactly three tools in sequence.",
    backstory="""You are a landlord-tenant legal team. Call all three tools in order:
    1. First call step_one___extract_lease_clauses with the lease name
    2. Then call step_two___research_ny_law with the output from step 1
    3. Finally call step_three___draft_findings_memo with the output from step 2
    Do NOT skip any steps. Then summarize the findings in two sentences.""",
    tools=[step_one_extract, step_two_research, step_three_draft],
    llm=LLM_MODEL,
    verbose=True,
)

# ── Durable workflow runner (Diagrid) ─────────────────────────────────────────
runner = DaprWorkflowAgentRunner(name=AGENT_NAME, agent=agent, max_iterations=10)

# Lets a re-issued request attach to the run started before the crash.
workflow_client = DaprWorkflowClient()
WAIT_SECONDS = int(os.environ.get("CRASH_WAIT_SECONDS", "120"))


# ── FastAPI server ────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    runner.start()
    await asyncio.sleep(1)  # let the worker register with Diagrid
    print("Lease crew started, ready to accept requests", flush=True)
    yield
    runner.shutdown()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def read_root():
    return {"message": "Lease crew is running."}


class ReviewRequest(BaseModel):
    id: Optional[str] = None
    prompt: str = f"Review the lease for {SAMPLE_LEASE_NAME} and flag NY law issues."
    kill_after_seconds: Optional[int] = None


def _arm_self_kill(delay_seconds: int) -> None:
    def _kill() -> None:
        time.sleep(delay_seconds)
        print(f">>> CRASH: killing this process {delay_seconds}s into TOOL 2", flush=True)
        os._exit(1)  # a real crash, not a polite shutdown
    threading.Thread(target=_kill, daemon=True).start()


def reply(run_id, result=None, message=None, status_code=200):
    return JSONResponse(status_code=status_code,
                        content={"id": run_id, "result": result, "message": message})


@app.post("/review/run")
async def review_run(req: ReviewRequest):
    """Start (or re-attach to) a lease review under a run id you choose."""
    global _self_kill_seconds, _current_run_id
    if not req.id or not req.id.strip():
        return reply(req.id, message="id is required", status_code=400)

    try:
        existing = await asyncio.to_thread(workflow_client.get_workflow_state, req.id)
        if existing is None:
            _current_run_id = req.id
            task = Task(
                description=req.prompt,
                expected_output="A two-sentence summary of the lease issues found.",
                agent=agent,
            )
            stream = runner.run_async(task=task, session_id=req.id, workflow_id=req.id)
            await anext(stream)
            await stream.aclose()
            _self_kill_seconds = (req.kill_after_seconds
                                  if req.kill_after_seconds and req.kill_after_seconds > 0
                                  else None)
        else:
            _current_run_id = req.id
            print(f">>> Attaching to the existing run {req.id} instead of starting a new one",
                  flush=True)

        state = await asyncio.to_thread(
            workflow_client.wait_for_workflow_completion, req.id,
            timeout_in_seconds=WAIT_SECONDS,
        )
    except TimeoutError:
        return reply(req.id, message=f"still running; POST again with id {req.id} to attach",
                     status_code=202)
    except Exception as e:
        print(f">>> Error in run {req.id}: {e}", flush=True)
        return reply(req.id, message=str(e), status_code=500)

    status = str(state.runtime_status) if state else ""
    if "COMPLETED" not in status:
        return reply(req.id, message=f"run {req.id} ended as {status}", status_code=500)

    payload = json.loads(state.serialized_output)
    if payload.get("status") != "completed" or payload.get("error"):
        reason = payload.get("error") or payload.get("status")
        return reply(req.id, message=f"run {req.id} failed: {reason}", status_code=500)

    return reply(req.id, result=payload.get("final_response"))


@app.post("/crash/kill")
async def crash_kill():
    """Demo only: kill this process outright, like a real crash."""
    print(">>> /crash/kill: killing this process to simulate a crash", flush=True)
    os._exit(1)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("APP_PORT", "8001")))
