"""Identity-aware schema repair must not rewrite existing review decisions."""

import copy
import unittest

from discovery_contracts import changed_valid_fields, issues, obj, text


def finding(identity, status="unresolved", excerpt="registered_source_line"):
    return {"finding_id": identity, "status": status,
            "justification": "The recorded code still needs the specified repair.",
            "source_excerpt": excerpt}


def finding_schema(ids=("F1", "F2", "F3"), field="checks"):
    return obj({field: {"type": "array", "x-id-field": "finding_id",
                       "x-required-ids": list(ids), "items": obj({
                           "finding_id": text(enum=list(ids)),
                           "status": text(enum=["resolved", "unresolved"]),
                           "justification": text(20), "source_excerpt": text()})},
                "reason": text(10)})


def document(*rows, field="checks", reason="A sufficiently complete review reason."):
    return {field: list(rows), "reason": reason}


class TestIdentityRepairs(unittest.TestCase):
    def assert_repair(self, before, after, schema):
        self.assertTrue(issues(before, schema))
        self.assertEqual(issues(after, schema), [])
        self.assertEqual(changed_valid_fields(before, after, schema), [])

    def test_removing_malformed_entry_does_not_shift_valid_finding_decisions(self):
        schema = finding_schema()
        good = document(finding("F1"), finding("F2", "resolved"), finding("F3"))
        for index in range(4):
            with self.subTest(index=index):
                before = copy.deepcopy(good)
                before["checks"].insert(index, None)
                self.assert_repair(before, good, schema)

    def test_reordering_valid_collection_while_repairing_a_sibling_is_allowed(self):
        schema = finding_schema()
        before = document(finding("F1"), finding("F2", "resolved"), finding("F3"), reason="short")
        after = document(finding("F3"), finding("F1"), finding("F2", "resolved"))
        self.assert_repair(before, after, schema)
        # Identity semantics also apply when no fields of the earlier answer
        # were invalid; representation order is not a new decision.
        before["reason"] = after["reason"]
        self.assertEqual(changed_valid_fields(before, after, schema), [])

    def test_insert_missing_required_id_between_retained_records(self):
        schema = finding_schema()
        before = document(finding("F1"), finding("F3", "resolved"))
        after = document(finding("F3", "resolved"), finding("F2"), finding("F1"))
        self.assert_repair(before, after, schema)

    def test_missing_id_is_assigned_without_rewriting_valid_fields(self):
        schema = finding_schema()
        missing = finding("F2", "resolved")
        del missing["finding_id"]
        before = document(missing, finding("F3"), finding("F1"))
        after = document(finding("F1"), finding("F2", "resolved"), finding("F3"))
        self.assert_repair(before, after, schema)
        changed = copy.deepcopy(after)
        changed["checks"][1]["status"] = "unresolved"
        self.assertTrue(changed_valid_fields(before, changed, schema))

    def test_unknown_id_can_be_corrected_but_its_valid_answer_cannot_be_rewritten(self):
        for enum_on_field in (True, False):
            with self.subTest(enum_on_field=enum_on_field):
                schema = finding_schema()
                if not enum_on_field:
                    del schema["properties"]["checks"]["items"]["properties"]["finding_id"]["enum"]
                before = document(finding("F1"), finding("TYPO", "resolved"), finding("F3"))
                after = document(finding("F3"), finding("F2", "resolved"), finding("F1"))
                self.assert_repair(before, after, schema)
                changed = copy.deepcopy(after)
                changed["checks"][1]["source_excerpt"] = "a_different_operation"
                self.assertTrue(changed_valid_fields(before, changed, schema))

    def test_compatible_duplicates_can_collapse_without_losing_partial_fields(self):
        schema = finding_schema()
        incomplete = finding("F1")
        incomplete["justification"] = "short"
        before = document(incomplete, finding("F2"), finding("F1"), finding("F3"))
        after = document(finding("F1"), finding("F2"), finding("F3"))
        self.assert_repair(before, after, schema)

    def test_conflicting_duplicate_decisions_cannot_be_laundered_by_picking_one(self):
        schema = finding_schema()
        for order in (("resolved", "unresolved"), ("unresolved", "resolved")):
            before = document(finding("F1", order[0]), finding("F2"),
                              finding("F1", order[1]), finding("F3"))
            for selected in order:
                with self.subTest(order=order, selected=selected):
                    after = document(finding("F1", selected), finding("F2"), finding("F3"))
                    self.assertEqual(issues(after, schema), [])
                    self.assertTrue(changed_valid_fields(before, after, schema))

    def test_deleting_valid_identity_or_changing_its_values_remains_forbidden(self):
        schema = finding_schema()
        before = document(None, finding("F1"), finding("F2", "resolved"), finding("F3"))
        after = document(finding("F1", "resolved"), finding("F2", "resolved"), finding("F3"))
        self.assertIn("/checks/1/status", changed_valid_fields(before, after, schema))
        after = document(finding("F2", "resolved"), finding("F3"))
        self.assertIn("/checks/1/finding_id", changed_valid_fields(before, after, schema))

    def test_generated_hypothesis_identity_membership_and_science_stay_fixed(self):
        row_schema = obj({"id": text(pattern=r"H[1-9][0-9]*"), "falsifier": text(10),
                          "threshold": {"type": "number"}})
        schema = obj({"hypotheses": {"type": "array", "maxItems": 3,
                                     "x-id-field": "id", "items": row_schema}})
        h1 = {"id": "H1", "falsifier": "The registered falsifier remains fixed.", "threshold": 0}
        h2 = {**h1, "id": "H2"}
        before = {"hypotheses": [None, h1]}
        after = {"hypotheses": [h1, h2]}
        self.assert_repair(before, after, schema)
        for change in (
                {"hypotheses": [h1, h2, {**h1, "id": "H3"}]},
                {"hypotheses": [h1, {**h2, "id": "H3"}]},
                {"hypotheses": [{**h1, "threshold": -1}, h2]},
                {"hypotheses": [{**h1, "falsifier": "A different weaker falsifier."}, h2]}):
            anchor = after if change["hypotheses"][-1]["id"] == "H3" and len(change["hypotheses"]) == 2 else before
            with self.subTest(change=change):
                self.assertTrue(changed_valid_fields(anchor, change, schema))

    def test_one_new_row_cannot_discharge_two_invalid_id_records(self):
        schema = finding_schema()
        a, b = finding("F2"), finding("F3")
        del a["finding_id"]
        del b["finding_id"]
        b["source_excerpt"] = "different_frozen_source_line"
        before = document(finding("F1"), a, b)
        after = document(finding("F1"), finding("F2"), finding("F3"))
        self.assertTrue(changed_valid_fields(before, after, schema))
        after["checks"][2]["source_excerpt"] = b["source_excerpt"]
        self.assert_repair(before, after, schema)

    def test_invalid_id_matching_is_not_greedy(self):
        schema = finding_schema()
        flexible = finding("bad")
        flexible["source_excerpt"] = ""  # May match either replacement.
        constrained = finding("also_bad")
        before = document(finding("F1"), flexible, constrained)
        after = document(finding("F1"), finding("F2"), finding("F3", excerpt="second_source"))
        self.assert_repair(before, after, schema)

    def test_diagnostic_pointers_escape_schema_keys_and_keep_original_indices(self):
        field = "checks~/by/id"
        schema = finding_schema(field=field)
        before = document(None, finding("F1"), finding("F2"), finding("F3"), field=field)
        after = document(finding("F3"), finding("F2", "resolved"), finding("F1"), field=field)
        self.assertEqual(changed_valid_fields(before, after, schema),
                         ["/checks~0~1by~1id/2/status"])

    def test_nested_valid_numbers_do_not_change_type_through_parent_equality(self):
        schema = obj({"params": obj({"threshold": {"type": "number"}}), "reason": text(10)})
        before = {"params": {"threshold": 1}, "reason": "short"}
        after = {"params": {"threshold": True}, "reason": "A sufficiently long reason."}
        self.assertEqual(changed_valid_fields(before, after, schema), ["/params/threshold"])

    def test_maximum_text_length_is_repairable_without_changing_valid_neighbors(self):
        schema = obj({"reason": text(10, maxLength=24), "status": text(enum=["unresolved", "resolved"])})
        before = {"reason": "A long repetitive explanation. " * 10, "status": "unresolved"}
        after = {"reason": "A concise explanation.", "status": "unresolved"}
        self.assert_repair(before, after, schema)
        self.assertEqual(issues(before, schema)[0]["path"], "/reason")
        after["status"] = "resolved"
        self.assertEqual(changed_valid_fields(before, after, schema), ["/status"])

    def test_maximum_text_length_counts_whitespace_and_unicode_characters(self):
        schema = text(maxLength=4)
        self.assertEqual(issues("éééé", schema), [])
        self.assertTrue(issues("ééééé", schema))
        self.assertTrue(issues("x    ", schema))


if __name__ == "__main__":
    unittest.main()
