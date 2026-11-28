"""Visible-data profiling does not guess graph semantics or repair scientific rules."""

import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discovery_data as data


def contract(*colonies, widths=False):
    result = {
        "format": data.FORMAT,
        "graph_definition": {"status": "unresolved", "description": "Static exporter semantics have not been established."},
        "edge_fields": {"id": "id", "active": "active", "parent_edge_id": "parent_edge_id"},
        "denominator": {"kind": "all_declared_edges"},
        "colonies": [{"id": name, "split": "development", "edges": f"graphs/{name}/edges.jsonl"} for name in colonies],
    }
    if widths:
        result["width_fields"] = {"key": "topological_id", "value": "width_px", "unit": "pixel",
                                  "accepted": {"field": "accepted", "equals": "yes"}}
        result["mapping_fields"] = {"graph_id": "graph_id", "width_key": "topological_id"}
        for row in result["colonies"]:
            row.update(widths=f"tables/{row['id']}/widths.csv", mapping=f"tables/{row['id']}/mapping.csv")
    return result


def edges(*names, active=False):
    return [{"id": name, "active": active, "parent_edge_id": None} for name in names]


class TestDataContractProfile(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "visible"
        self.root.mkdir()
        self.view = {"files": {}, "holdout": 0.0, "scope": "rows", "mode": "content", "key": ""}

    def jsonl(self, name, rows):
        self.write(name, "".join(json.dumps(row) + "\n" for row in rows), len(rows), "lines")

    def table(self, name, header, rows):
        text = io.StringIO(newline="")
        writer = csv.writer(text)
        writer.writerow(header)
        writer.writerows(rows)
        self.write(name, text.getvalue(), len(rows), "rows")

    def write(self, name, content, rows, kind):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        self.view["files"][name] = {"kind": kind, "total": rows, "visible": rows, "holdout": 0, "written": rows, "split": "none"}

    def source(self, name, graph_edges, widths=(), mapping=()):
        self.jsonl(f"graphs/{name}/edges.jsonl", graph_edges)
        self.table(f"tables/{name}/widths.csv", ("topological_id", "width_px", "accepted"), widths)
        self.table(f"tables/{name}/mapping.csv", ("graph_id", "topological_id"), mapping)

    def profile(self, value):
        return data.profile_visible_view(self.root, self.view, value)

    def codes(self, report):
        return {row["code"] for row in report["issues"]}

    def test_all_false_is_an_observation_not_an_automatic_graph_redefinition(self):
        self.jsonl("graphs/c1/edges.jsonl", edges("e1", "e2", "e3"))
        document = contract("c1")
        original = copy.deepcopy(document)
        report = self.profile(document)
        self.assertEqual(document, original)
        self.assertEqual(report["colonies"][0]["active"]["counts"], {"boolean:false": 3})
        self.assertEqual(report["pooled"]["denominator_edges"], 3)
        self.assertIn("all_active_false", self.codes(report))
        self.assertIn("graph_semantics_unresolved", self.codes(report))
        self.assertTrue(report["validity"]["input_contract_satisfied"])
        self.assertIsNone(report["validity"]["scientific_verdict"])
        self.assertNotIn("widths", report["pooled"])

    def test_active_true_selector_records_empty_denominator_without_fallback(self):
        self.source("c1", edges("e1", "e2"), [("t1", 3, "yes")], [("e1", "t1")])
        document = contract("c1", widths=True)
        document["denominator"] = {"kind": "field_equals", "field": "active", "equals": True}
        report = self.profile(document)
        self.assertEqual(report["pooled"]["denominator_edges"], 0)
        self.assertIsNone(report["pooled"]["widths"]["fraction"])
        self.assertIn("empty_denominator", self.codes(report))
        self.assertFalse(report["validity"]["input_contract_satisfied"])

    def test_boolean_string_integer_and_null_are_not_conflated(self):
        rows = edges("a", "b", "c", "d", "e")
        for row, value in zip(rows, (False, "False", 0, None, True)):
            row["active"] = value
        self.jsonl("graphs/c1/edges.jsonl", rows)
        document = contract("c1")
        document["denominator"] = {"kind": "field_equals", "field": "active", "equals": False}
        report = self.profile(document)
        self.assertEqual(report["pooled"]["denominator_edges"], 1)
        distribution = report["colonies"][0]["active"]["counts"]
        self.assertEqual(distribution["boolean:false"], 1)
        self.assertEqual(distribution['str:"False"'], 1)
        self.assertEqual(distribution["int:0"], 1)
        self.assertEqual(distribution["null"], 1)

    def test_width_coverage_uses_unique_explicitly_mapped_edges_and_exact_denominator(self):
        self.source("a", edges("a1", "a2", "a3", "a4"),
                    [("t1", 3, "yes"), ("t1", 4, "yes"), ("t2", 5, "yes"),
                     ("t3", "nan", "yes"), ("t4", 9, "no")],
                    [("a1", "t1"), ("a2", "t2"), ("a3", "t3"), ("a4", "t4")])
        self.source("b", edges("b1", "b2", "b3"), [("u1", 6, "yes")], [("b1", "u1")])
        report = self.profile(contract("a", "b", widths=True))
        self.assertEqual([row["widths"]["fraction"] for row in report["colonies"]], [0.5, 1 / 3])
        self.assertEqual(report["pooled"]["widths"]["covered_denominator_edges"], 3)
        self.assertEqual(report["pooled"]["widths"]["denominator_edges"], 7)
        self.assertEqual(report["pooled"]["widths"]["fraction"], 3 / 7)
        self.assertEqual(report["colonies"][0]["widths"]["repeated_measurement_rows"], 1)
        self.assertEqual(report["colonies"][0]["widths"]["invalid_or_missing_value_rows"], 1)
        self.assertEqual(report["colonies"][0]["widths"]["unaccepted_rows"], 1)

    def test_equal_looking_ids_do_not_replace_the_declared_mapping(self):
        self.source("c1", edges("e1"), [("e1", 7, "yes")], [("e1", "different-namespace")])
        report = self.profile(contract("c1", widths=True))
        self.assertEqual(report["pooled"]["widths"]["fraction"], 0)
        self.assertEqual(report["colonies"][0]["widths"]["unmapped_denominator_edges"], 0)

    def test_ambiguous_join_blocks_coverage_and_shared_measurements_are_reported(self):
        self.source("c1", edges("e1", "e2", "e3"), [("t1", 4, "yes"), ("t2", 5, "yes")],
                    [("e1", "t1"), ("e1", "t2"), ("e2", "t1"), ("e3", "t1"), ("e3", "t1")])
        report = self.profile(contract("c1", widths=True))
        widths = report["colonies"][0]["widths"]
        self.assertEqual(widths["ambiguous_graph_ids"], 1)
        self.assertEqual(widths["shared_width_keys"], 1)
        self.assertEqual(widths["duplicate_mapping_rows"], 1)
        self.assertEqual(widths["covered_denominator_edges"], 2)
        self.assertIsNone(widths["fraction"])
        self.assertFalse(report["validity"]["input_contract_satisfied"])

    def test_unknown_mapping_rows_never_inflate_the_visible_graph(self):
        self.source("c1", edges(17), [("24", 4, "yes")], [(17, 24), (999, 24)])
        report = self.profile(contract("c1", widths=True))
        widths = report["colonies"][0]["widths"]
        self.assertEqual(widths["unknown_graph_mapping_rows"], 1)
        self.assertEqual(widths["covered_denominator_edges"], 1)
        self.assertEqual(widths["fraction"], 1)
        self.assertIn("mapping_outside_visible_graph", self.codes(report))

    def test_duplicate_or_missing_edge_ids_are_not_silently_deduplicated(self):
        self.source("c1", edges("e1", "e1", None), [("t1", 4, "yes")], [("e1", "t1")])
        report = self.profile(contract("c1", widths=True))
        row = report["colonies"][0]
        self.assertEqual(row["edge_rows"], 3)
        self.assertEqual(row["duplicate_edge_ids"], 1)
        self.assertEqual(row["invalid_edge_ids"], 1)
        self.assertFalse(row["denominator"]["valid"])
        self.assertIsNone(row["widths"]["fraction"])

    def test_missing_fields_are_reported_and_null_parent_is_not_invented(self):
        self.jsonl("graphs/c1/edges.jsonl", [{"id": "e1", "parent_edge_id": None}])
        report = self.profile(contract("c1"))
        row = report["colonies"][0]
        self.assertEqual(row["missing_fields"]["active"], 1)
        self.assertEqual(row["null_fields"]["parent_edge_id"], 1)
        self.assertEqual(row["missing_fields"]["parent_edge_id"], 0)
        self.assertNotIn("all_active_false", self.codes(report))
        self.assertIn("missing_declared_edge_field", self.codes(report))

    def test_holdout_and_unlisted_files_are_not_opened_or_fingerprinted(self):
        self.jsonl("graphs/dev/edges.jsonl", edges("e1"))
        self.write("graphs/unlisted/edges.jsonl", "malformed unused secret\n", 1, "lines")
        document = contract("dev", "held")
        document["colonies"][1]["split"] = "holdout"
        # The declared holdout file need not exist and must never be opened.
        original = Path.read_bytes
        seen = []

        def guarded(path):
            seen.append(path.relative_to(self.root).as_posix())
            return original(path)

        with patch.object(Path, "read_bytes", guarded):
            report = self.profile(document)
        self.assertEqual(seen, ["graphs/dev/edges.jsonl"])
        self.assertEqual(set(report["files"]), {"graphs/dev/edges.jsonl"})
        self.assertEqual(report["excluded_holdout_colonies"], ["held"])
        self.assertNotIn("secret", json.dumps(report))

    def test_unpermitted_or_symlink_inputs_are_not_followed(self):
        self.jsonl("graphs/c1/edges.jsonl", edges("e1"))
        document = contract("c1")
        self.view["files"].clear()
        with patch.object(Path, "read_bytes", side_effect=AssertionError("must not read unpermitted input")):
            report = self.profile(document)
        self.assertEqual(report["colonies"][0]["status"], "input_error")
        outside = Path(self.temporary.name) / "private.jsonl"
        outside.write_text("not supplied", encoding="utf-8")
        target = self.root / "graphs/c1/edges.jsonl"
        target.unlink()
        target.symlink_to(outside)
        self.view["files"]["graphs/c1/edges.jsonl"] = {"kind": "lines", "visible": 1, "holdout": 0}
        with patch.object(Path, "read_bytes", side_effect=AssertionError("must not follow symlink")):
            report = self.profile(document)
        self.assertIn("unreadable_declared_input", self.codes(report))

    def test_traversal_globs_and_colony_aliases_are_refused_before_reads(self):
        for value in ("../private.jsonl", "/private.jsonl", "graphs/*/edges.jsonl", "graphs/./edges.jsonl"):
            with self.subTest(path=value):
                document = contract("c1")
                document["colonies"][0]["edges"] = value
                with self.assertRaises(data.DataContractError):
                    self.profile(document)
        document = contract("a", "b")
        document["colonies"][1]["edges"] = document["colonies"][0]["edges"]
        document["colonies"][1]["split"] = "holdout"
        with self.assertRaisesRegex(data.DataContractError, "one declared colony"):
            self.profile(document)

    def test_partial_graph_view_has_counts_but_no_whole_colony_coverage(self):
        self.source("c1", edges("visible"), [("t1", 4, "yes")], [("visible", "t1")])
        self.view["files"]["graphs/c1/edges.jsonl"].update(holdout=9, total=10, split="ok")
        self.view["holdout"] = 0.9
        for name, entry in self.view["files"].items():
            if name != "graphs/c1/edges.jsonl":
                entry["split"] = "ok"
        report = self.profile(contract("c1", widths=True))
        self.assertEqual(report["pooled"]["edge_rows"], 1)
        self.assertIsNone(report["pooled"]["widths"]["fraction"])
        self.assertIn("partial_colony_view", self.codes(report))
        self.assertFalse(report["validity"]["input_contract_satisfied"])

    def test_failed_split_fallback_is_not_presented_as_hidden_confirmation(self):
        self.jsonl("graphs/c1/edges.jsonl", edges("e1"))
        self.view["holdout"] = 0.2
        self.view["files"]["graphs/c1/edges.jsonl"]["split"] = "too_small"
        report = self.profile(contract("c1"))
        self.assertIn("unavailable_row_split", self.codes(report))
        self.assertFalse(report["validity"]["input_contract_satisfied"])

    def test_malformed_data_and_duplicate_headers_fail_as_data_contract_issues(self):
        for raw in ('{"id":"e1","active":false,"active":true}\n', '[1,2]\n',
                    '{"id":"e1","active":NaN}\n', '{"id":"e1","active":1e999}\n'):
            with self.subTest(raw=raw):
                self.write("graphs/c1/edges.jsonl", raw, 1, "lines")
                report = self.profile(contract("c1"))
                self.assertEqual(report["colonies"][0]["status"], "input_error")
                self.assertIsNone(report["validity"]["scientific_verdict"])
        self.source("c1", edges("e1"), [("t1", 4, "yes")], [("e1", "t1")])
        self.write("tables/c1/mapping.csv", "graph_id,graph_id\ne1,t1\n", 1, "rows")
        report = self.profile(contract("c1", widths=True))
        self.assertEqual(report["colonies"][0]["status"], "input_error")

    def test_direct_join_requires_an_explicit_edge_key_and_preserves_pixel_values(self):
        document = contract("c1", widths=True)
        del document["mapping_fields"]
        del document["colonies"][0]["mapping"]
        with self.assertRaisesRegex(data.DataContractError, "explicit mapping"):
            self.profile(document)
        document["edge_fields"]["width_key"] = "topological_ref"
        rows = edges("e1", "e2")
        rows[0]["topological_ref"] = "t1"
        rows[1]["topological_ref"] = "t2"
        self.source("c1", rows, [("t1", 2.75, "yes")])
        report = self.profile(document)
        self.assertEqual(report["pooled"]["widths"]["unit"], "pixel")
        self.assertEqual(report["pooled"]["widths"]["fraction"], 0.5)
        self.assertIn("quantitative pixel-space", " ".join(report["limitations"]))

    def test_empty_tables_still_have_to_declare_the_correct_join_columns(self):
        self.source("c1", edges("e1"))
        self.table("tables/c1/widths.csv", ("unrelated",), [])
        self.table("tables/c1/mapping.csv", ("another_namespace",), [])
        report = self.profile(contract("c1", widths=True))
        self.assertIn("missing_width_column", self.codes(report))
        self.assertIn("missing_mapping_column", self.codes(report))
        self.assertIsNone(report["pooled"]["widths"]["fraction"])

    def test_report_and_summary_are_deterministic_and_bind_visible_bytes(self):
        for i in range(31):
            self.jsonl(f"graphs/c{i}/edges.jsonl", edges("e1", "e2"))
        document = contract(*(f"c{i}" for i in range(31)))
        report = self.profile(document)
        self.assertEqual(report, self.profile(document))
        path = self.root / "graphs/c0/edges.jsonl"
        self.assertEqual(report["files"]["graphs/c0/edges.jsonl"]["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        summary = data.bounded_summary(report, max_chars=8000)
        self.assertLessEqual(len(data._canonical(summary)), 8000)
        self.assertGreater(summary["omitted_colonies"], 0)
        self.assertEqual(summary["issue_counts"]["all_active_false"], 31)
        self.assertEqual(summary["report_sha256"], data._digest(report))
        self.jsonl("graphs/c0/edges.jsonl", edges("e1", "e2", "e3"))
        self.assertNotEqual(data._digest(self.profile(document)), data._digest(report))

    def test_load_contract_rejects_unknown_keys_nonfinite_selectors_and_duplicate_json_keys(self):
        document = contract("c1")
        for key, value in (("unregistered_threshold", 0.8), ("colonies", [])):
            amended = {**document, key: value}
            with self.assertRaises(data.DataContractError):
                data.validate_contract(amended)
        amended = {**document, "denominator": {"kind": "field_equals", "field": "x", "equals": float("nan")}}
        with self.assertRaises(data.DataContractError):
            data.validate_contract(amended)
        path = Path(self.temporary.name) / "contract.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        self.assertEqual(data.load_contract(path), document)
        path.write_text('{"format":"a","format":"b"}', encoding="utf-8")
        with self.assertRaisesRegex(data.DataContractError, "duplicate"):
            data.load_contract(path)


if __name__ == "__main__":
    unittest.main()
