# Lease Review Crew: an agent that won't quit

Built at **Durable Agents Hack Day** (AWS Builder Loft, SF, Dec 11 2026).

A CrewAI agent reviews a residential lease against New York landlord-tenant law and
drafts a findings memo for attorney review. Diagrid makes it **durable**: crash the
process halfway through and it picks up exactly where it left off, with no repeated work
and no repeated LLM spend.

> Demo only: the lease is invented and the legal rules are short paraphrases. Not legal advice.

## Stack

| Layer | Tool | Role |
|---|---|---|
| Agent | **CrewAI** | Lease review agent with three tools: Clause Extractor, Legal Researcher, Drafter |
| Durability | **Diagrid** (`diagrid[crewai]`, Catalyst cloud) | `DaprWorkflowAgentRunner` turns every LLM call and tool call into a checkpoint |
| Memory | **Relate by Neo4j** (`relate-db`) | Embedded graph: `Lease → Clause → VIOLATES → Statute`, `Clause → CITED_IN → Memo` |
| Tracing | **Nasiko** | Agent actions, tool calls and token usage before and after the crash |

## How it works

```
POST /review/run
      │
      ▼
 ┌──────────── Diagrid durable workflow (lease-crew) ─────────────┐
 │ LLM ─► TOOL 1 Extract ─► LLM ─► TOOL 2 Research ─► LLM ─► TOOL 3 Draft │
 │        (instant)               (~10s: crash here)        (memo_<id>.md) │
 └─────────┬──────────────────────────┬─────────────────────────┬────────┘
           ▼                          ▼                         ▼
      Relate: Clause nodes   Relate: VIOLATES → Statute   Relate: CITED_IN → Memo
```

## Run it

Requires Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), the
[Diagrid CLI](https://docs.diagrid.io/getting-started/install-cli) and an OpenAI API or Anthropic key.

```bash
uv sync
export OPENAI_API_KEY="your-key-here" #or:
export ANTHROPIC_API_KEY="..." and LLM_MODEL="anthropic/claude-haiku-5-5"
diagrid login
diagrid project create lease-crew --deploy-managed-kv --deploy-managed-pubsub --wait --use
diagrid agent create lease-crew --wait
uv run diagrid dev run -f dev-lease-crew.yaml --approve
```

## The crash demo

Terminal 2: start a review that crashes itself 6 seconds into the legal research step:

```bash
curl -X POST http://localhost:8001/review/run -H "Content-Type: application/json" \
  -d '{"id": "lease-1", "kill_after_seconds": 6}'
```

Terminal 1 shows TOOL 1 complete, TOOL 2 start, then the crash. Restart:

```bash
uv run diagrid dev run -f dev-lease-crew.yaml --approve
```

The run resumes **by itself** at TOOL 2. TOOL 1's lines do not appear again: Diagrid replayed
its recorded result instead of re-running it. Then collect the answer:

```bash
curl -X POST http://localhost:8001/review/run -H "Content-Type: application/json" \
  -d '{"id": "lease-1"}'
```

See *why* each clause was flagged (Relate graph):

```bash
uv run python graph.py
```

The workflow trace is in the Diagrid console (catalyst.diagrid.io → Workflows).

## What went wrong, what happened next

- **What we built:** a lease-review agent for landlord-tenant lawyers.
- **What went wrong:** the process was killed mid-research.
- **What happened next:** on restart, Diagrid resumed at the interrupted step. Completed
  steps were kept, nothing was repeated, and Nasiko's traces show the token use before and after.

Adapted from Diagrid's CrewAI crash-recovery quickstart
([diagridio/catalyst-quickstarts](https://github.com/diagridio/catalyst-quickstarts)).
