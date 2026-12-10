"""Graph representation, validation and snapshotting.

Dependency direction
--------------------
A dependency row ``source -> target`` means **source depends on target**
("application requires database"). Failure therefore propagates along
``target -> source``. Requirement groups are the key abstraction: all
dependencies sharing ``(source_id, group_key)`` are evaluated together using
the group's policy.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable


class GraphValidationError(ValueError):
    def __init__(self, errors: list[dict[str, str]]):
        self.errors = errors
        super().__init__("; ".join(e["message"] for e in errors))


@dataclass(frozen=True)
class Node:
    id: str
    name: str
    type: str
    criticality: str
    status: str
    owner: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    environment_id: str = ""

    @property
    def is_operation(self) -> bool:
        return self.type == "business_operation"


@dataclass(frozen=True)
class Edge:
    id: str
    source_id: str
    target_id: str
    group_key: str
    policy: str
    threshold: int
    importance: str
    description: str = ""
    fallback_exists: bool = False


@dataclass
class RequirementGroup:
    source_id: str
    group_key: str
    policy: str
    threshold: int
    edges: list[Edge] = field(default_factory=list)

    @property
    def providers(self) -> list[Node]:
        return [e._target for e in self.edges]  # type: ignore[attr-defined]


@dataclass
class Graph:
    nodes: dict[str, Node]
    edges: list[Edge]
    groups: dict[tuple[str, str], RequirementGroup]
    providers: dict[str, list[str]]  # source -> target ids
    dependents: dict[str, list[str]]  # target -> source ids

    @property
    def version(self) -> str:
        payload = {
            "nodes": [
                [n.id, n.name, n.type, n.criticality, n.status, n.owner, list(n.tags)]
                for n in sorted(self.nodes.values(), key=lambda x: x.id)
            ],
            "edges": [
                [e.id, e.source_id, e.target_id, e.group_key, e.policy, e.threshold, e.fallback_exists]
                for e in sorted(self.edges, key=lambda x: (x.source_id, x.target_id, x.group_key))
            ],
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def operations(self) -> list[Node]:
        return sorted(
            [n for n in self.nodes.values() if n.is_operation], key=lambda n: (n.name, n.id)
        )

    def infrastructure_nodes(self) -> list[Node]:
        return sorted(
            [n for n in self.nodes.values() if not n.is_operation], key=lambda n: (n.name, n.id)
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "nodes": [
                {
                    "id": n.id,
                    "name": n.name,
                    "type": n.type,
                    "criticality": n.criticality,
                    "status": n.status,
                    "owner": n.owner,
                    "environment_id": n.environment_id,
                    "tags": list(n.tags),
                }
                for n in sorted(self.nodes.values(), key=lambda x: (x.name, x.id))
            ],
            "dependencies": [
                {
                    "id": e.id,
                    "source_id": e.source_id,
                    "source_name": self.nodes[e.source_id].name,
                    "target_id": e.target_id,
                    "target_name": self.nodes[e.target_id].name,
                    "group_key": e.group_key,
                    "policy": e.policy,
                    "threshold": e.threshold,
                    "importance": e.importance,
                    "fallback_exists": e.fallback_exists,
                }
                for e in sorted(self.edges, key=lambda x: (x.source_id, x.group_key, x.target_id))
            ],
        }


def build_graph(nodes: Iterable[Node], edges: Iterable[Edge]) -> Graph:
    node_map = {n.id: n for n in nodes}
    clean_edges: list[Edge] = []
    for e in edges:
        if e.source_id in node_map and e.target_id in node_map:
            clean_edges.append(e)
    providers: dict[str, list[str]] = {}
    dependents: dict[str, list[str]] = {}
    groups: dict[tuple[str, str], RequirementGroup] = {}
    for e in clean_edges:
        providers.setdefault(e.source_id, []).append(e.target_id)
        dependents.setdefault(e.target_id, []).append(e.source_id)
        key = (e.source_id, e.group_key)
        if key not in groups:
            groups[key] = RequirementGroup(e.source_id, e.group_key, e.policy, e.threshold)
        groups[key].edges.append(e)
    for group in groups.values():
        group.edges.sort(key=lambda x: (node_map[x.target_id].name, x.target_id))
        for e in group.edges:
            object.__setattr__(e, "_target", node_map[e.target_id])
    return Graph(
        nodes=node_map,
        edges=clean_edges,
        groups=groups,
        providers=providers,
        dependents=dependents,
    )


def validate_graph(graph: Graph) -> tuple[list[dict], list[dict]]:
    errors: list[dict] = []
    warnings: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    for e in graph.edges:
        if e.source_id == e.target_id:
            errors.append(
                {
                    "code": "self_dependency",
                    "component_id": e.source_id,
                    "message": f"{graph.nodes[e.source_id].name} cannot depend on itself.",
                }
            )
        if e.source_id not in graph.nodes or e.target_id not in graph.nodes:
            errors.append(
                {
                    "code": "missing_component",
                    "component_id": e.source_id,
                    "message": "Dependency references a component that does not exist.",
                }
            )
        key = (e.source_id, e.target_id, e.group_key)
        if key in seen:
            errors.append(
                {
                    "code": "duplicate_dependency",
                    "component_id": e.source_id,
                    "message": (
                        f"Duplicate dependency {graph.nodes[e.source_id].name} -> "
                        f"{graph.nodes[e.target_id].name} in group '{e.group_key}'."
                    ),
                }
            )
        seen.add(key)
        if e.policy == "CUSTOM_THRESHOLD" and e.threshold < 1:
            errors.append(
                {
                    "code": "invalid_threshold",
                    "component_id": e.source_id,
                    "message": f"Group '{e.group_key}' requires a threshold of at least 1.",
                }
            )
        if e.policy == "CUSTOM_THRESHOLD":
            group = graph.groups[(e.source_id, e.group_key)]
            if e.threshold > len(group.edges):
                errors.append(
                    {
                        "code": "unreachable_threshold",
                        "component_id": e.source_id,
                        "message": (
                            f"Group '{e.group_key}' needs {e.threshold} available providers "
                            f"but only declares {len(group.edges)}."
                        ),
                    }
                )

    for (source_id, group_key), group in graph.groups.items():
        policies = {e.policy for e in group.edges}
        thresholds = {e.threshold for e in group.edges}
        if len(policies) > 1:
            errors.append(
                {
                    "code": "conflicting_group_policy",
                    "component_id": source_id,
                    "message": (
                        f"Requirement group '{group_key}' declares multiple policies: "
                        f"{', '.join(sorted(policies))}."
                    ),
                }
            )
        if len(thresholds) > 1:
            errors.append(
                {
                    "code": "conflicting_group_threshold",
                    "component_id": source_id,
                    "message": f"Requirement group '{group_key}' declares multiple thresholds.",
                }
            )

    for node in graph.nodes.values():
        if node.is_operation:
            if not graph.providers.get(node.id):
                warnings.append(
                    {
                        "code": "operation_without_dependencies",
                        "component_id": node.id,
                        "message": (
                            f"Business operation '{node.name}' has no modelled supporting "
                            "dependencies, so no failure can affect it."
                        ),
                    }
                )
            if graph.dependents.get(node.id):
                warnings.append(
                    {
                        "code": "operation_used_as_provider",
                        "component_id": node.id,
                        "message": (
                            f"Business operation '{node.name}' is used as a dependency of "
                            "another component. Operations should normally be leaves."
                        ),
                    }
                )
        elif not graph.providers.get(node.id) and not graph.dependents.get(node.id):
            warnings.append(
                {
                    "code": "isolated_component",
                    "component_id": node.id,
                    "message": f"'{node.name}' has no dependencies in either direction.",
                }
            )
        elif not graph.providers.get(node.id):
            warnings.append(
                {
                    "code": "no_dependencies",
                    "component_id": node.id,
                    "message": (
                        f"'{node.name}' is a leaf with no declared dependencies. Failures of "
                        "upstream services will not propagate to it."
                    ),
                }
            )

    for component in find_cycles(graph):
        names = ", ".join(graph.nodes[cid].name for cid in component)
        warnings.append(
            {
                "code": "dependency_cycle",
                "component_id": component[0],
                "message": f"Dependency cycle detected: {names}. The engine evaluates cycles to a fixpoint deterministically.",
            }
        )

    return errors, warnings


def find_cycles(graph: Graph) -> list[list[str]]:
    """Tarjan strongly-connected components, restricted to real cycles."""
    index_counter = 0
    stack: list[str] = []
    lowlink: dict[str, int] = {}
    index: dict[str, int] = {}
    on_stack: set[str] = set()
    result: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        index[v] = lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph.providers.get(v, [])):
            if w not in index:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], index[w])
        if lowlink[v] == index[v]:
            component: list[str] = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                component.append(w)
                if w == v:
                    break
            if len(component) > 1:
                result.append(sorted(component))

    for node_id in sorted(graph.nodes):
        if node_id not in index:
            strongconnect(node_id)
    return result


def longest_dependency_depth(graph: Graph) -> int:
    """Longest acyclic dependency chain, computed on the SCC condensation."""
    cycles = find_cycles(graph)
    scc_of: dict[str, int] = {}
    for i, component in enumerate(cycles):
        for node_id in component:
            scc_of[node_id] = i
    depth_memo: dict[str, int] = {}

    def depth(node_id: str, seen: frozenset[str] = frozenset()) -> int:
        if node_id in depth_memo:
            return depth_memo[node_id]
        if node_id in seen:
            return 0
        best = 0
        for target in graph.providers.get(node_id, []):
            if scc_of.get(target) is not None and scc_of.get(target) == scc_of.get(node_id):
                continue
            best = max(best, 1 + depth(target, seen | {node_id}))
        if scc_of.get(node_id) is None and node_id in graph.nodes:
            depth_memo[node_id] = best
        return best

    return max((depth(n) for n in graph.nodes), default=0)
