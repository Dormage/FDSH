"""Scientific representation regressions, independent of biological datasets."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fungal_graphs as fg


def node(name, kind="biological", **extra):
    return {"id": name, "kind": kind, **extra}


def edge(name, a, b, weight, **extra):
    return {"id": name, "source": a, "target": b, "kind": "biological",
            "length": weight, "resistance": weight, "volume": weight, **extra}


def graph(nodes, edges, roots=()):
    return {"format": fg.FORMAT, "units": {"length": "um", "resistance": "index",
            "coordinates": "px", "volume": "um^3"}, "nodes": nodes, "edges": edges,
            "root_contacts": list(roots)}


def triangle(split=False):
    nodes = [node("a"), node("b"), node("c")]
    edges = [edge("bc", "b", "c", 9), edge("ca", "c", "a", 8)]
    if split:
        nodes.append(node("x", "geometry"))
        edges.extend([edge("ax", "a", "x", 5), edge("xb", "x", "b", 5)])
    else:
        edges.append(edge("ab", "a", "b", 10))
    return graph(nodes, edges)


class GraphRepresentationTests(unittest.TestCase):
    def test_raw_msf_changes_after_subdivision_but_canonical_does_not(self):
        original, altered = triangle(), triangle(True)
        self.assertEqual(fg.summarize_graph(original)["msf"]["resistance"], 17)
        self.assertEqual(fg.summarize_graph(altered)["msf"]["resistance"], 18)
        result = fg.compare_subdivision_invariance(original, altered)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["after"]["msf"]["removed_volume"], 10)

    def test_reversed_polyline_and_original_ids_preserved(self):
        original = graph([node("a", position=[0, 0]), node("b", position=[2, 0]),
                          node("x", "geometry", position=[1, 0])],
                         [edge("xa", "x", "a", 1, polyline=[[1, 0], [0, 0]]),
                          edge("xb", "x", "b", 1, polyline=[[1, 0], [2, 0]])])
        output = fg.collapse_geometry_nodes(original)
        self.assertEqual(output["edges"][0]["polyline"], [[0, 0], [1, 0], [2, 0]])
        self.assertEqual(output["edges"][0]["provenance"],
                         [{"edge_id": "xa", "forward": False}, {"edge_id": "xb", "forward": True}])
        self.assertEqual(output["edges"][0]["collapsed_node_ids"], ["x"])
        again = fg.collapse_geometry_nodes(output)
        self.assertEqual(output["edges"], again["edges"])
        self.assertEqual(output["source_graph_sha256"], again["source_graph_sha256"])
        self.assertEqual(len(output["source_nodes"]), 3)

    def test_roots_and_protected_geometry_are_never_collapsed(self):
        for protect in ("root", "flag", "argument"):
            data = triangle(True)
            if protect == "root":
                data["root_contacts"] = ["x"]
            if protect == "flag":
                data["nodes"][-1]["protected"] = True
            result = fg.collapse_geometry_nodes(data, ["x"] if protect == "argument" else [])
            self.assertIn("x", [n["id"] for n in result["nodes"]])

    def test_biological_degree_two_nodes_are_not_implicitly_geometry(self):
        data = triangle(True)
        data["nodes"][-1]["kind"] = "biological"
        self.assertEqual(len(fg.collapse_geometry_nodes(data)["nodes"]), 4)

    def test_parallel_edges_and_isolated_nodes_preserve_cycle_rank(self):
        data = graph([node("a"), node("b"), node("isolated")],
                     [edge("route1", "a", "b", 3), edge("route2", "a", "b", 4)])
        result = fg.collapse_geometry_nodes(data)
        self.assertEqual(len(result["edges"]), 2)
        self.assertEqual(fg.summarize_graph(result)["cycle_rank"], 1)
        self.assertEqual(fg.summarize_graph(result)["components"], 2)

    def test_all_geometry_cycle_becomes_a_self_loop_not_nothing(self):
        data = graph([node("a", "geometry"), node("b", "geometry"), node("c", "geometry")],
                     [edge("ab", "a", "b", 2), edge("bc", "b", "c", 3), edge("ca", "c", "a", 4)])
        result = fg.collapse_geometry_nodes(data)
        self.assertEqual(len(result["nodes"]), 1)
        self.assertEqual(result["edges"][0]["source"], result["edges"][0]["target"])
        self.assertEqual(result["edges"][0]["resistance"], 9)
        self.assertEqual(fg.summarize_graph(result)["cycle_rank"], 1)
        self.assertEqual(fg.summarize_graph(result)["msf"]["removed_volume"], 9)

    def test_two_parallel_geometry_routes_form_one_retained_loop(self):
        data = graph([node("a", "geometry"), node("b", "geometry")],
                     [edge("ab1", "a", "b", 2), edge("ab2", "a", "b", 4)])
        result = fg.collapse_geometry_nodes(data)
        self.assertEqual(fg.summarize_graph(result)["cycle_rank"], 1)
        self.assertEqual(result["edges"][0]["resistance"], 6)

    def test_existing_self_loop_preserved_and_not_chosen_by_msf(self):
        data = graph([node("a")], [edge("loop", "a", "a", 7)])
        result = fg.summarize_graph(fg.collapse_geometry_nodes(data))
        self.assertEqual(result["cycle_rank"], 1)
        self.assertEqual(result["msf"]["edge_ids"], [])

    def test_root_adapters_cannot_create_a_shortcut_between_contacts(self):
        data = graph([node("a"), node("b"), node("virtual", "virtual_root")],
                     [edge("ab", "a", "b", 10),
                      edge("va", "virtual", "a", 1, kind="root_adapter", volume=0),
                      edge("vb", "virtual", "b", 1, kind="root_adapter", volume=0)], roots=["a", "b"])
        self.assertEqual(fg.terminal_distances(data, ["a", "b"])["a"]["b"], 10)
        summary = fg.summarize_graph(data)
        self.assertEqual(summary["total_volume"], 10)
        self.assertEqual(summary["excluded_adapter_edge_ids"], ["va", "vb"])

    def test_disconnected_distance_stays_missing_not_zero(self):
        data = graph([node("a"), node("b")], [])
        self.assertIsNone(fg.terminal_distances(data, ["a", "b"])["a"]["b"])
        self.assertTrue(fg.compare_subdivision_invariance(data, data)["passed"])

    def test_unknown_volume_stays_unknown(self):
        data = triangle(True)
        del data["edges"][-1]["volume"]
        collapsed = fg.collapse_geometry_nodes(data)
        self.assertIsNone(fg.summarize_graph(collapsed)["total_volume"])
        result = fg.compare_subdivision_invariance(data, data)
        self.assertIn("total_volume", result["unassessed"])

    def test_invalid_weights_duplicates_and_implicit_units_rejected(self):
        for weight in (0, -1, float("nan"), float("inf"), True, "1"):
            data = triangle()
            data["edges"][0]["resistance"] = weight
            with self.subTest(weight=weight), self.assertRaises(ValueError):
                fg.normalize_graph(data)
        for change in (lambda d: d["edges"].append(copy.deepcopy(d["edges"][0])),
                       lambda d: d.pop("units"), lambda d: d["edges"][0].update(target="missing")):
            data = triangle()
            change(data)
            with self.assertRaises(ValueError):
                fg.normalize_graph(data)

    def test_geometry_mismatch_is_not_silently_joined(self):
        data = graph([node("a"), node("b"), node("x", "geometry")],
                     [edge("ax", "a", "x", 1, polyline=[[0, 0], [1, 0]]),
                      edge("xb", "x", "b", 1, polyline=[[9, 0], [2, 0]])])
        with self.assertRaisesRegex(ValueError, "polylines disagree"):
            fg.collapse_geometry_nodes(data)

    def test_inputs_not_mutated(self):
        data = triangle(True)
        old = copy.deepcopy(data)
        fg.collapse_geometry_nodes(data)
        self.assertEqual(data, old)

    def test_changed_weight_fails_regression(self):
        before, after = triangle(), triangle(True)
        after["edges"][-1]["resistance"] = 100
        result = fg.compare_subdivision_invariance(before, after)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["distance:a:b"])

    def test_small_weights_are_not_excused_by_absolute_tolerance(self):
        before, after = triangle(), triangle(True)
        for data in (before, after):
            for item in data["edges"]:
                item["resistance"] *= 1e-20
        after["edges"][-1]["resistance"] *= 2
        self.assertFalse(fg.compare_subdivision_invariance(before, after)["passed"])

    def test_overflow_is_not_reported_as_disconnection(self):
        data = graph([node("a"), node("b"), node("c")],
                     [edge("ab", "a", "b", 1e308), edge("bc", "b", "c", 1e308)])
        with self.assertRaisesRegex(ValueError, "overflows"):
            fg.terminal_distances(data, ["a", "c"])

    def test_no_silent_root_terminal_or_unit_changes(self):
        before, after = triangle(), triangle(True)
        for change in (lambda d: d["root_contacts"].append("a"),
                       lambda d: d["units"].update(length="mm"),
                       lambda d: d["nodes"][-1].update(kind="biological")):
            data = copy.deepcopy(after)
            change(data)
            with self.assertRaises(ValueError):
                fg.compare_subdivision_invariance(before, data)
        with self.assertRaisesRegex(ValueError, "exceed"):
            fg.compare_subdivision_invariance(before, after, max_terminals=2)

    def test_cli_never_overwrites_existing_canonical_output(self):
        script = Path(fg.__file__)
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / "source.json", Path(directory) / "output.json"
            source.write_text(json.dumps(triangle(True)))
            output.write_text("previous artifact")
            result = subprocess.run([sys.executable, str(script), "audit", str(source),
                                     "--canonical-out", str(output)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(output.read_text(), "previous artifact")


if __name__ == "__main__":
    unittest.main()
