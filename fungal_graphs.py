#!/usr/bin/env python3
"""Explicit fungal graph interchange and representation checks (stdlib only).

This tool does not extract, repair, or validate fungi from images. It collapses
only explicitly marked geometry nodes, retaining ordered source-edge provenance.
See docs/research/GRAPH_CONTRACT.md before adapting an existing export.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import heapq
import json
import math
from pathlib import Path

FORMAT = "fdsh-fungal-graph-v1"


def _number(value, label, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    value = float(value)
    if not math.isfinite(value) or (value <= 0 if positive else value < 0):
        raise ValueError(f"{label} must be finite and {'positive' if positive else 'nonnegative'}")
    return value


def _point(value, label):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{label} must be an [x, y] point")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
        raise ValueError(f"{label} coordinates must be finite numbers")
    return [float(v) for v in value]


def _same_point(a, b):
    return all(math.isclose(x, y, rel_tol=0, abs_tol=1e-9) for x, y in zip(a, b))


def normalize_graph(data):
    """Validate an explicit v1 graph; return a deep copy, never repair inputs."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError(f"graph format must be {FORMAT!r}")
    graph = copy.deepcopy(data)
    units = graph.get("units")
    if not isinstance(units, dict) or any(not isinstance(units.get(k), str) or not units[k].strip()
                                          for k in ("length", "resistance", "coordinates")):
        raise ValueError("units must declare length, resistance, and coordinates")
    if not isinstance(graph.get("nodes"), list) or not isinstance(graph.get("edges"), list):
        raise ValueError("nodes and edges must be lists")
    nodes = {}
    for node in graph["nodes"]:
        if not isinstance(node, dict) or not isinstance(node.get("id"), str) or not node["id"]:
            raise ValueError("every node needs a nonempty string id")
        if node["id"] in nodes:
            raise ValueError(f"duplicate node id: {node['id']}")
        if node.get("kind") not in ("biological", "geometry", "virtual_root"):
            raise ValueError(f"node {node['id']} needs an explicit kind")
        if "protected" in node and not isinstance(node["protected"], bool):
            raise ValueError("node protected must be boolean")
        if "position" in node:
            node["position"] = _point(node["position"], f"node {node['id']}")
        nodes[node["id"]] = node
    contacts = graph.get("root_contacts")
    if not isinstance(contacts, list) or any(not isinstance(c, str) for c in contacts):
        raise ValueError("root_contacts must be a list of node IDs, including [] if unknown")
    if len(set(contacts)) != len(contacts):
        raise ValueError("root_contacts contain duplicates")
    if any(c not in nodes or nodes[c]["kind"] == "virtual_root" for c in contacts):
        raise ValueError("every root contact must be a biological or geometry node")
    edge_ids = set()
    for edge in graph["edges"]:
        if not isinstance(edge, dict) or not isinstance(edge.get("id"), str) or not edge["id"]:
            raise ValueError("every edge needs a nonempty string id")
        if edge["id"] in edge_ids:
            raise ValueError(f"duplicate edge id: {edge['id']}")
        edge_ids.add(edge["id"])
        if edge.get("source") not in nodes or edge.get("target") not in nodes:
            raise ValueError(f"edge {edge['id']} has an unknown endpoint")
        if edge.get("kind") not in ("biological", "root_adapter"):
            raise ValueError(f"edge {edge['id']} needs an explicit kind")
        source, target = nodes[edge["source"]], nodes[edge["target"]]
        virtual_count = sum(n["kind"] == "virtual_root" for n in (source, target))
        if edge["kind"] == "biological" and virtual_count:
            raise ValueError("biological edges cannot touch a virtual root")
        if edge["kind"] == "root_adapter":
            if virtual_count != 1:
                raise ValueError("a root adapter must join one virtual root to one contact")
            contact = target if source["kind"] == "virtual_root" else source
            if contact["id"] not in contacts:
                raise ValueError("root adapter endpoint is absent from root_contacts")
        for field in ("length", "resistance"):
            edge[field] = _number(edge.get(field), f"edge {edge['id']} {field}", positive=True)
        if "volume" in edge:
            edge["volume"] = _number(edge["volume"], f"edge {edge['id']} volume")
            if not isinstance(units.get("volume"), str) or not units["volume"].strip():
                raise ValueError("a volume unit is required when volumes are provided")
        if "polyline" in edge:
            if not isinstance(edge["polyline"], list) or len(edge["polyline"]) < 2:
                raise ValueError("a polyline must have at least two ordered points")
            edge["polyline"] = [_point(p, f"edge {edge['id']} polyline") for p in edge["polyline"]]
            for node, point in ((source, edge["polyline"][0]), (target, edge["polyline"][-1])):
                if "position" in node and not _same_point(node["position"], point):
                    raise ValueError(f"edge {edge['id']} polyline does not match its endpoint")
        if "provenance" not in edge:
            edge["provenance"] = [{"edge_id": edge["id"], "forward": True}]
        if not isinstance(edge["provenance"], list) or not edge["provenance"]:
            raise ValueError("edge provenance must be a nonempty list")
        for item in edge["provenance"]:
            if (not isinstance(item, dict) or not isinstance(item.get("edge_id"), str)
                    or not item["edge_id"] or not isinstance(item.get("forward"), bool)):
                raise ValueError("invalid source-edge provenance")
    return graph


def biological_graph(data):
    """Exclude virtual adapters from both endpoints and actual routing edges."""
    graph = normalize_graph(data)
    source_edges = copy.deepcopy(graph.get("source_edges", graph["edges"]))
    source_nodes = copy.deepcopy(graph.get("source_nodes", graph["nodes"]))
    source_digest = graph.get("source_graph_sha256") or hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    excluded = set(graph.get("excluded_adapter_edge_ids", []))
    excluded.update(e["id"] for e in graph["edges"] if e["kind"] == "root_adapter")
    graph["nodes"] = [n for n in graph["nodes"] if n["kind"] != "virtual_root"]
    graph["edges"] = [e for e in graph["edges"] if e["kind"] == "biological"]
    graph["source_edges"] = source_edges
    graph["source_nodes"] = source_nodes
    graph["source_graph_sha256"] = source_digest
    graph["excluded_adapter_edge_ids"] = sorted(excluded)
    return graph


def _adjacency(graph):
    adjacency = {node["id"]: [] for node in graph["nodes"]}
    for index, edge in enumerate(graph["edges"]):
        adjacency[edge["source"]].append(index)
        adjacency[edge["target"]].append(index)  # loops contribute degree two
    for edges in adjacency.values():
        edges.sort(key=lambda i: graph["edges"][i]["id"])
    return adjacency


def _other(edge, node):
    return edge["target"] if edge["source"] == node else edge["source"]


def _components(graph, adjacency):
    unseen = set(adjacency)
    components = []
    while unseen:
        start = min(unseen)
        unseen.remove(start)
        component, queue = {start}, [start]
        while queue:
            node = queue.pop()
            for index in adjacency[node]:
                other = _other(graph["edges"][index], node)
                if other in unseen:
                    unseen.remove(other)
                    component.add(other)
                    queue.append(other)
        components.append(component)
    return components


def collapse_geometry_nodes(data, protected_nodes=()):
    """Collapse geometry-only degree-two nodes; preserve roots, loops and routes.

    Summed resistance is series resistance, not resistance from an averaged
    diameter. Unknown material remains unknown. Original edge records survive
    in source_edges; provenance records their traversal order and orientation.
    """
    graph = biological_graph(data)
    adjacency = _adjacency(graph)
    protected = set(protected_nodes) | set(graph["root_contacts"])
    if not protected.issubset(adjacency):
        raise ValueError("a protected node is absent from the biological graph")
    anchors = {n["id"] for n in graph["nodes"] if n["kind"] != "geometry"
               or n.get("protected", False) or n["id"] in protected or len(adjacency[n["id"]]) != 2}
    # An all-geometry cycle needs one explicit anchor so that it remains a loop.
    cycle_anchors = []
    for component in _components(graph, adjacency):
        if not component & anchors:
            anchor = min(component)
            anchors.add(anchor)
            cycle_anchors.append(anchor)
    visited, chains = set(), []
    for start in sorted(anchors):
        for first in adjacency[start]:
            if first in visited:
                continue
            current, index, parts, inner = start, first, [], []
            while True:
                edge = graph["edges"][index]
                forward = edge["source"] == current
                visited.add(index)
                parts.append((edge, forward))
                current = _other(edge, current)
                if current in anchors:
                    break
                inner.append(current)
                candidates = [i for i in adjacency[current] if i not in visited]
                if len(candidates) != 1:
                    raise ValueError("invalid degree-two chain traversal")
                index = candidates[0]
            provenance, collapsed_ids = [], []
            for edge, forward in parts:
                records = copy.deepcopy(edge["provenance"])
                if not forward:
                    records = [{"edge_id": p["edge_id"], "forward": not p["forward"]}
                               for p in reversed(records)]
                provenance.extend(records)
                previous_inner = list(edge.get("collapsed_node_ids", []))
                collapsed_ids.extend(previous_inner if forward else reversed(previous_inner))
                arrival = edge["target"] if forward else edge["source"]
                if arrival in inner:
                    collapsed_ids.append(arrival)
            identity = hashlib.sha256(json.dumps(provenance, sort_keys=True).encode()).hexdigest()[:24]
            chain = {"id": parts[0][0]["id"] if len(parts) == 1 else f"chain:{identity}",
                     "source": start, "target": current, "kind": "biological",
                     "length": math.fsum(e["length"] for e, _ in parts),
                     "resistance": math.fsum(e["resistance"] for e, _ in parts),
                     "provenance": provenance, "collapsed_node_ids": collapsed_ids}
            if all("volume" in e for e, _ in parts):
                chain["volume"] = math.fsum(e["volume"] for e, _ in parts)
            if all("polyline" in e for e, _ in parts):
                points = []
                for edge, forward in parts:
                    polyline = edge["polyline"] if forward else list(reversed(edge["polyline"]))
                    if points and not _same_point(points[-1], polyline[0]):
                        raise ValueError("source polylines disagree at a shared geometry node")
                    points.extend(copy.deepcopy(polyline if not points else polyline[1:]))
                chain["polyline"] = points
            chains.append(chain)
    if len(visited) != len(graph["edges"]):
        raise ValueError("unvisited biological edges remain")
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] in anchors]
    graph["edges"] = chains
    graph["cycle_anchor_node_ids"] = cycle_anchors
    return normalize_graph(graph)


def _total(edges, field):
    return math.fsum(edge[field] for edge in edges) if all(field in e for e in edges) else None


def _msf(graph):
    parent = {node["id"]: node["id"] for node in graph["nodes"]}

    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def key(edge):
        # Prefer physical attributes over an ID that changes under subdivision.
        return (edge["resistance"], tuple(sorted((edge["source"], edge["target"]))),
                edge["length"], edge.get("volume", -1), edge["id"])

    selected, removed = [], []
    for edge in sorted(graph["edges"], key=key):
        a, b = find(edge["source"]), find(edge["target"])
        if a != b:
            parent[a] = b
            selected.append(edge)
        else:
            removed.append(edge)
    return {"edge_ids": [e["id"] for e in selected], "resistance": _total(selected, "resistance"),
            "length": _total(selected, "length"), "volume": _total(selected, "volume"),
            "removed_volume": _total(removed, "volume")}


def summarize_graph(data):
    graph = biological_graph(data)
    components = _components(graph, _adjacency(graph))
    return {"nodes": len(graph["nodes"]), "edges": len(graph["edges"]), "components": len(components),
            "cycle_rank": len(graph["edges"]) - len(graph["nodes"]) + len(components),
            "total_length": _total(graph["edges"], "length"),
            "total_resistance": _total(graph["edges"], "resistance"),
            "total_volume": _total(graph["edges"], "volume"), "msf": _msf(graph),
            "root_contacts": sorted(graph["root_contacts"]),
            "excluded_adapter_edge_ids": graph["excluded_adapter_edge_ids"]}


def terminal_distances(data, terminals):
    """Return fixed-terminal resistance distances; None means disconnected."""
    graph = biological_graph(data)
    adjacency = _adjacency(graph)
    if any(t not in adjacency for t in terminals):
        raise ValueError("unknown biological terminal")
    result = {}
    for source in terminals:
        distances, queue = {source: 0.0}, [(0.0, source)]
        while queue:
            distance, node = heapq.heappop(queue)
            if distance != distances[node]:
                continue
            for index in adjacency[node]:
                edge = graph["edges"][index]
                other = _other(edge, node)
                value = distance + edge["resistance"]
                if not math.isfinite(value):
                    raise ValueError("path resistance overflows finite arithmetic")
                if value < distances.get(other, math.inf):
                    distances[other] = value
                    heapq.heappush(queue, (value, other))
        result[source] = {target: distances.get(target) for target in terminals}
    return result


def compare_subdivision_invariance(original, altered, terminals=None, max_terminals=64):
    """Compare canonical totals/backbones and fixed-terminal paths, not biology.

    This is a regression comparison, not graph isomorphism or image validation.
    Keep terminal IDs identical across representations. No implicit subsampling.
    """
    before, after = biological_graph(original), biological_graph(altered)
    if before["units"] != after["units"]:
        raise ValueError("cannot compare graphs with different declared units")
    if sorted(before["root_contacts"]) != sorted(after["root_contacts"]):
        raise ValueError("root contact identities changed")
    if terminals is None:
        def marked(graph):
            return {n["id"] for n in graph["nodes"] if n["kind"] == "biological" or n.get("protected")}
        a, b = marked(before) | set(before["root_contacts"]), marked(after) | set(after["root_contacts"])
        if a != b:
            raise ValueError("biological/protected terminal identities changed; supply an explicit mapping upstream")
        terminals = sorted(a)
    if not isinstance(terminals, (list, tuple)) or not terminals or len(set(terminals)) != len(terminals):
        raise ValueError("provide a nonempty unique list of fixed terminal IDs")
    if len(terminals) > max_terminals:
        raise ValueError(f"{len(terminals)} terminals exceed max_terminals={max_terminals}; explicitly choose landmarks")
    before = collapse_geometry_nodes(before, terminals)
    after = collapse_geometry_nodes(after, terminals)
    summaries = [summarize_graph(g) for g in (before, after)]
    checks, unassessed = {}, []

    def compare(label, a, b, allow_missing=False):
        if a is None or b is None:
            if allow_missing and a is b:
                unassessed.append(label)
            else:
                checks[label] = a is b
        else:
            # A fixed absolute tolerance would forgive arbitrary changes to
            # legitimately small resistance indices merely because of units.
            checks[label] = math.isclose(a, b, rel_tol=1e-9, abs_tol=0)

    for name in ("nodes", "edges", "components", "cycle_rank", "total_length", "total_resistance", "total_volume"):
        compare(name, summaries[0][name], summaries[1][name], allow_missing=name == "total_volume")
    for name in ("resistance", "length", "volume", "removed_volume"):
        compare(f"msf.{name}", summaries[0]["msf"][name], summaries[1]["msf"][name],
                allow_missing="volume" in name)
    paths = [terminal_distances(g, terminals) for g in (before, after)]
    for source in terminals:
        for target in terminals:
            compare(f"distance:{source}:{target}", paths[0][source][target], paths[1][source][target])
    return {"purpose": "representation_regression_only", "passed": all(checks.values()),
            "checks": checks, "unassessed": unassessed, "terminals": list(terminals),
            "before": summaries[0], "after": summaries[1]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", help="report raw/canonical biological summaries")
    audit.add_argument("graph", type=Path)
    audit.add_argument("--canonical-out", type=Path, help="create a NEW canonical graph file; never overwrite")
    compare = commands.add_parser("compare", help="check two representations at fixed biological terminals")
    compare.add_argument("original", type=Path)
    compare.add_argument("altered", type=Path)
    compare.add_argument("--terminals", nargs="+")
    compare.add_argument("--max-terminals", type=int, default=64)
    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            data = json.loads(args.graph.read_text())
            canonical = collapse_geometry_nodes(data)
            result = {"purpose": "representation_audit_only", "original": summarize_graph(data),
                      "canonical": summarize_graph(canonical)}
            if args.canonical_out:
                with args.canonical_out.open("x") as output:
                    json.dump(canonical, output, indent=2, allow_nan=False)
                    output.write("\n")
        else:
            result = compare_subdivision_invariance(json.loads(args.original.read_text()),
                                                    json.loads(args.altered.read_text()),
                                                    args.terminals, args.max_terminals)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result.get("passed", True) else 1
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as error:
        print(json.dumps({"error": str(error), "status": "invalid_input"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
