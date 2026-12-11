"""Relate by Neo4j: the crew's connected memory.

Stores (Lease)-[:HAS_CLAUSE]->(Clause)-[:VIOLATES]->(Statute) and
(Clause)-[:CITED_IN]->(Memo), so you can ask "why was this flagged?" and
follow the chain back to the exact clause and statute.

The graph lives in the ./lease_graph folder on disk, so it survives a crash
just like the workflow does. Every write uses MERGE, so re-running a step
never creates duplicates.

If Relate is missing or errors, the crew keeps running: graph writes are
best-effort so they can never break the durability demo.
"""

import os

GRAPH_PATH = os.environ.get("LEASE_GRAPH_PATH", "./lease_graph")

try:
    import relate  # pip package name: relate-db
except ImportError:  # pragma: no cover
    relate = None


def _run(statements):
    """Run a list of (cypher, params) in one short-lived connection."""
    if relate is None:
        print(">>> GRAPH: relate-db not installed, skipping graph write", flush=True)
        return
    try:
        db = relate.connect(GRAPH_PATH)
        try:
            for cypher, params in statements:
                db.execute(cypher, params)
        finally:
            db.close()
    except Exception as e:  # never let the graph break the demo
        print(f">>> GRAPH: write skipped ({e})", flush=True)


def save_clauses(lease_name, clauses):
    stmts = [("MERGE (l:Lease {name: $name})", {"name": lease_name})]
    for c in clauses:
        stmts.append((
            "MERGE (c:Clause {id: $id}) SET c.heading = $heading, c.text = $text",
            {"id": c["id"], "heading": c["heading"], "text": c["text"]},
        ))
        stmts.append((
            "MATCH (l:Lease {name: $name}), (c:Clause {id: $id}) MERGE (l)-[:HAS_CLAUSE]->(c)",
            {"name": lease_name, "id": c["id"]},
        ))
    _run(stmts)
    print(f">>> GRAPH: saved {len(clauses)} clauses", flush=True)


def save_violation(clause_id, cite, rule, issue):
    _run([
        ("MERGE (s:Statute {cite: $cite}) SET s.rule = $rule", {"cite": cite, "rule": rule}),
        (
            "MATCH (c:Clause {id: $id}), (s:Statute {cite: $cite}) "
            "MERGE (c)-[v:VIOLATES]->(s) SET v.issue = $issue",
            {"id": clause_id, "cite": cite, "issue": issue},
        ),
    ])
    print(f">>> GRAPH: {clause_id} -[:VIOLATES]-> {cite}", flush=True)


def save_memo(memo_id, clause_ids):
    stmts = [("MERGE (m:Memo {id: $id})", {"id": memo_id})]
    for cid in clause_ids:
        stmts.append((
            "MATCH (c:Clause {id: $cid}), (m:Memo {id: $mid}) MERGE (c)-[:CITED_IN]->(m)",
            {"cid": cid, "mid": memo_id},
        ))
    _run(stmts)
    print(f">>> GRAPH: memo {memo_id} linked to {len(clause_ids)} findings", flush=True)


def explain():
    """Print the 'why' chain for every flagged clause."""
    if relate is None:
        print("relate-db is not installed. Run: uv add relate-db")
        return
    db = relate.connect(GRAPH_PATH)
    try:
        rows = db.execute(
            "MATCH (c:Clause)-[v:VIOLATES]->(s:Statute) "
            "OPTIONAL MATCH (c)-[:CITED_IN]->(m:Memo) "
            "RETURN c.id AS clause, c.heading AS heading, v.issue AS issue, "
            "s.cite AS statute, m.id AS memo ORDER BY clause"
        )
        found = False
        for r in rows:
            found = True
            print(f"{r['clause']} ({r['heading']})")
            print(f"   issue:   {r['issue']}")
            print(f"   statute: {r['statute']}")
            print(f"   memo:    {r['memo'] or '(not drafted yet)'}")
        if not found:
            print("Graph is empty. Run the crew first.")
    finally:
        db.close()


if __name__ == "__main__":
    explain()
