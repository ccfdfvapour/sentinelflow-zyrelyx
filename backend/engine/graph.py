"""Enforce dependencies and invalidate descendants on verifier feedback."""

from graphlib import TopologicalSorter


class ExecutionGraph:
    def __init__(self, dag):
        self.dependencies = {node: set() for node in dag["nodes"]}
        for source, target in dag["edges"]:
            self.dependencies[target].add(source)
        # A malformed or cyclic execution graph fails at construction.
        tuple(TopologicalSorter(self.dependencies).static_order())
        self.completed = set()
        self.active = None

    def enter(self, node):
        if self.active is not None or not self.dependencies[node] <= self.completed:
            raise RuntimeError(f"DAG dependency violation before {node}")
        self.active = node

    def finish(self, node, passed):
        if self.active != node:
            raise RuntimeError(f"DAG node {node} is not active")
        self.active = None
        if passed:
            self.completed.add(node)

    def repair(self):
        self.completed.difference_update({"patch", "verifier"})
