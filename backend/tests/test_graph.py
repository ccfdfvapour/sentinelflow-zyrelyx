import pytest

from backend.engine.graph import ExecutionGraph
from backend.engine.orchestrator import DAG


def test_dependencies_cannot_be_skipped_and_feedback_invalidates_descendants():
    graph = ExecutionGraph(DAG)
    with pytest.raises(RuntimeError, match="dependency"):
        graph.enter("patch")
    for node in DAG["nodes"]:
        graph.enter(node)
        graph.finish(node, node != "verifier")
    graph.repair()
    assert graph.completed == {"triage", "auditor"}
    with pytest.raises(RuntimeError, match="dependency"):
        graph.enter("verifier")
    graph.enter("patch")
    graph.finish("patch", True)
    graph.enter("verifier")
    graph.finish("verifier", True)
    assert graph.completed == set(DAG["nodes"])
