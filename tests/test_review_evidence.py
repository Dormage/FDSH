"""Source grounding tolerates presentation drift without changing code evidence."""

import hashlib
import unittest

from discovery_evidence import (EvidenceError, EvidenceReport, match_excerpt,
                                physical_lines, validate_evidence)


class TestReviewEvidence(unittest.TestCase):
    def match(self, source, excerpt, **options):
        return match_excerpt(source, excerpt, source_file=options.pop("source_file", "verifier"),
                             item_path="/checks/0", item_id="decision_binding", **options)

    def test_legacy_exact_substrings_keep_raw_hashes_and_repeated_match_compatibility(self):
        source = "x = 1\ny = 1\n"
        receipt = self.match(source, "= 1")
        self.assertEqual(receipt["method"], "exact_substring")
        self.assertEqual(receipt["candidate_count"], 2)
        self.assertEqual(receipt["source_line_start"], 1)
        self.assertEqual(receipt["source_column_start"], 3)
        self.assertEqual(receipt["raw_excerpt"], "= 1")
        self.assertEqual(receipt["source_sha256"], hashlib.sha256(source.encode()).hexdigest())

    def test_crlf_drift_maps_back_to_original_raw_lines_and_bytes(self):
        source = "def check():\r\n    return 1\r\n"
        receipt = self.match(source, "def check():\n    return 1")
        self.assertEqual(receipt["method"], "line_endings")
        self.assertEqual(receipt["raw_excerpt"], "def check():\r\n    return 1")
        self.assertEqual((receipt["source_line_start"], receipt["source_line_end"]), (1, 2))
        self.assertEqual(receipt["source_sha256"], hashlib.sha256(source.encode()).hexdigest())

    def test_uniform_margin_and_trailing_whitespace_are_recorded(self):
        source = "def check(x):\n    if x:  \n        return 1 \n    return 0\n"
        receipt = self.match(source, "if x:\n    return 1")
        self.assertEqual(receipt["method"], "outer_whitespace")
        self.assertEqual(receipt["normalizations"], ["common_space_margin", "trailing_outer_whitespace"])
        self.assertEqual(receipt["raw_excerpt"], "    if x:  \n        return 1 ")
        self.assertEqual((receipt["source_line_start"], receipt["source_line_end"]), (2, 3))

    def test_per_line_dedent_cannot_erase_block_membership(self):
        source = "def check(x):\n    if x:\n        return 1\n    return 0\n"
        with self.assertRaises(EvidenceError):
            self.match(source, "if x:\nreturn 1\nreturn 0")

    def test_internal_whitespace_and_string_content_are_never_collapsed(self):
        cases = [
            ("x = 'a  b'\n", "x = 'a b'"),
            ("x  = 1\n", "x = 1"),
            ("x = 'a\\tb'\n", "x = 'a b'"),
            ("x = 1.00 + y\n", "x = 1.0 + y"),
            ("x >= 1\n", "x > 1"),
        ]
        for source, excerpt in cases:
            with self.subTest(excerpt=excerpt), self.assertRaises(EvidenceError):
                self.match(source, excerpt)

    def test_triple_quoted_literal_margins_and_trailing_spaces_are_protected(self):
        source = 'def check():\n    text = """first\n    second  \n    third"""\n    return text\n'
        quotes = [
            'text = """first\nsecond  \nthird"""',
            '    text = """first\n    second\n    third"""',
        ]
        for excerpt in quotes:
            with self.subTest(excerpt=excerpt), self.assertRaises(EvidenceError):
                self.match(source, excerpt)

    def test_added_trailing_spaces_inside_a_multiline_literal_are_rejected(self):
        source = 'text = """first\nsecond\nthird"""\n'
        with self.assertRaises(EvidenceError):
            self.match(source, 'text = """first\nsecond \nthird"""')

    def test_trailing_spaces_after_line_continuation_are_not_presentation_only(self):
        source = "value = 1 + \\\n    2\n"
        with self.assertRaises(EvidenceError):
            self.match(source, "value = 1 + \\  \n    2")

    def test_normalized_match_must_be_unique_without_a_line_anchor(self):
        source = "def a(x):\n    if x:\n        return 1\ndef b(x):\n    if x:\n        return 1\n"
        with self.assertRaises(EvidenceError) as raised:
            self.match(source, "if x:\n    return 1")
        self.assertIn("ambiguous", str(raised.exception))
        receipt = self.match(source, "if x:\n    return 1", source_line=5)
        self.assertEqual(receipt["source_line_start"], 5)

    def test_changed_tabs_are_not_guessed_as_spaces(self):
        source = "def a(x):\n\tif x:\n\t\treturn 1\n"
        with self.assertRaises(EvidenceError):
            self.match(source, "if x:\n    return 1")

    def test_skipped_reordered_or_paraphrased_lines_do_not_match(self):
        source = "def check():\n    x = 1\n    y = 2\n    return x + y\n"
        quotes = ["    x = 1\n    return x + y", "    y = 2\n    x = 1",
                  "    x = 1\n    ...\n    return x + y", "    return the sum of x and y"]
        for excerpt in quotes:
            with self.subTest(excerpt=excerpt), self.assertRaises(EvidenceError):
                self.match(source, excerpt)

    def test_new_anchor_accepts_complete_line_with_safe_outer_whitespace(self):
        source = "def check():\n    return 'a  b'  \n"
        receipt = self.match(source, "return 'a  b'", source_line=2, require_line=True)
        self.assertEqual(receipt["source_line_start"], 2)
        self.assertEqual(receipt["raw_excerpt"], "    return 'a  b'  ")
        self.assertEqual(receipt["source_line_sha256"], hashlib.sha256(b"    return 'a  b'  \n").hexdigest())

    def test_new_anchor_requires_complete_line_when_within_budget(self):
        source = "result = observed >= baseline\n"
        for excerpt in ("result", "observed", "result = observed >"):
            with self.subTest(excerpt=excerpt), self.assertRaises(EvidenceError):
                self.match(source, excerpt, source_line=1, require_line=True)

    def test_new_anchor_requires_exact_line_number_and_a_single_nonblank_line(self):
        source = "x = 1\ny = 2\n\n"
        cases = [dict(source_line=None), dict(source_line=2), dict(source_line=0), dict(source_line=5),
                 dict(source_line=True)]
        for options in cases:
            with self.subTest(options=options), self.assertRaises(EvidenceError):
                self.match(source, "x = 1", require_line=True, **options)
        for quote in ("x = 1\ny = 2", "x = 1\n", "  ", ""):
            with self.subTest(quote=quote), self.assertRaises(EvidenceError):
                self.match(source, quote, source_line=1, require_line=True)

    def test_long_line_allows_an_exact_token_aligned_fragment(self):
        source = 'payload = "' + "x" * 1600 + '"; result = 10\n'
        receipt = self.match(source, "result = 10", source_line=1, require_line=True)
        self.assertEqual(receipt["raw_excerpt"], "result = 10")
        self.assertEqual(receipt["source_column_start"], source.index("result") + 1)
        self.assertEqual(receipt["source_line_sha256"], hashlib.sha256(source.encode()).hexdigest())

    def test_long_line_fragments_cannot_cut_an_operator_number_name_or_literal(self):
        source = 'payload = "' + "x" * 1600 + '"; verdict = observed >= 10\n'
        for quote in ("verdict = observed >", "observed >= 1", "ver", "xxxxx"):
            with self.subTest(quote=quote), self.assertRaises(EvidenceError):
                self.match(source, quote, source_line=1, require_line=True)

    def test_unicode_and_nonphysical_line_separators_keep_correct_anchors(self):
        source = 'label = "é\u2028雪"\r\nresult = 1\n'
        self.assertEqual(physical_lines(source), ['label = "é\u2028雪"', 'result = 1'])
        receipt = self.match(source, "result = 1", source_line=2, require_line=True)
        self.assertEqual(receipt["source_line_start"], 2)

    def test_diagnostics_identify_item_file_line_and_first_character(self):
        source = "first = 0\nverdict = gap >= 1\n"
        with self.assertRaises(EvidenceError) as raised:
            self.match(source, "verdict = gap > 1", source_line=2, source_name="verify.py")
        error = raised.exception
        self.assertEqual(error.invalid_paths, ["/checks/0/source_file", "/checks/0/source_excerpt", "/checks/0/source_line"])
        diagnostic = error.issues[0]["diagnostic"]
        self.assertEqual(diagnostic["source_name"], "verify.py")
        self.assertEqual(diagnostic["item_id"], "decision_binding")
        self.assertEqual(diagnostic["candidate_lines"], [2, 2])
        mismatch = diagnostic["first_difference"]
        self.assertEqual(mismatch["submitted"], {"repr": "' '", "codepoint": "U+0020"})
        self.assertEqual(mismatch["source"], {"repr": "'='", "codepoint": "U+003D"})
        self.assertEqual(source[mismatch["source_character_offset"]], "=")
        self.assertEqual(mismatch["source_utf8_byte_offset"], source.index("=" , source.index(">")))

    def test_json_literal_content_is_protected_and_pretty_spec_lines_work(self):
        source = '{\n  "label": "a  b",\n  "threshold": 1.0\n}'
        receipt = self.match(source, '"threshold": 1.0', source_file="spec", source_line=3, require_line=True)
        self.assertEqual(receipt["source_line_start"], 3)
        with self.assertRaises(EvidenceError):
            self.match(source, '"label": "a b",', source_file="spec", source_line=2, require_line=True)

    def test_bad_syntax_still_allows_exact_evidence_without_unsafe_format_inference(self):
        source = 'x = "unterminated\n'
        self.assertEqual(self.match(source, 'x = "unterminated')["method"], "exact_substring")
        with self.assertRaises(EvidenceError):
            self.match(source, '  x = "unterminated')

    def test_partial_document_checks_valid_tuples_and_retains_neighbour_receipts(self):
        source = "x = 1\ny = 2\n"
        document = {"checks": [None, {"check_id": "good", "source_file": "code", "source_excerpt": "x = 1"},
                               {"check_id": "bad", "source_file": "code", "source_excerpt": "y = 3"}],
                    "findings": "schema owns this type", "carried_finding_checks": []}
        with self.assertRaises(EvidenceError) as raised:
            validate_evidence(document, {"code": source})
        self.assertIsInstance(raised.exception.matches, EvidenceReport)
        self.assertEqual(len(raised.exception.matches), 1)
        self.assertEqual(raised.exception.matches[0]["item_id"], "good")
        self.assertEqual(raised.exception.invalid_paths, ["/checks/2/source_file", "/checks/2/source_excerpt", "/checks/2/source_line"])

    def test_malformed_optional_line_cannot_bypass_legacy_grounding(self):
        for value in ("1", True, None, []):
            document = {"checks": [{"source_file": "code", "source_excerpt": "not present", "source_line": value}]}
            with self.subTest(value=value), self.assertRaises(EvidenceError):
                validate_evidence(document, {"code": "x = 1\n"})

    def test_legacy_raw_exact_quote_ignores_uncontracted_extra_line_metadata(self):
        for value in (2, 100, 0, True, "1", None, []):
            document = {"checks": [{"source_file": "code", "source_excerpt": "x = 1", "source_line": value}]}
            with self.subTest(value=value):
                result = validate_evidence(document, {"code": "x = 1\ny = 2\n"})
                self.assertEqual(result[0]["anchor_contract"], "legacy_substring")
                self.assertEqual(result[0]["source_line_start"], 1)
                with self.assertRaises(EvidenceError):
                    validate_evidence(document, {"code": "x = 1\ny = 2\n"}, require_line=True)

    def test_unknown_source_and_every_citation_group_report_leaf_paths(self):
        document = {group: [{"source_file": "missing", "source_excerpt": "x = 1"}]
                    for group in ("checks", "findings", "carried_finding_checks")}
        with self.assertRaises(EvidenceError) as raised:
            validate_evidence(document, {"code": "x = 1\n"})
        self.assertEqual(len(raised.exception.issues), 9)
        self.assertIn("/carried_finding_checks/0/source_excerpt", raised.exception.invalid_paths)

    def test_partial_schema_only_document_returns_typed_empty_report(self):
        self.assertIsInstance(validate_evidence({"checks": [None, []]}, {"code": "x = 1\n"}), EvidenceReport)
        self.assertEqual(validate_evidence(None, {"code": "x = 1\n"}), [])

    def test_partial_citation_invalidates_the_whole_citation_tuple(self):
        for item in ({"source_file": "verifier"}, {"source_excerpt": "wrong"},
                     {"source_file": None, "source_excerpt": "wrong"}):
            with self.subTest(item=item), self.assertRaises(EvidenceError) as raised:
                validate_evidence({"checks": [item]}, {"code": "x = 1\n", "verifier": "y = 2\n"})
            self.assertEqual(raised.exception.invalid_paths,
                             ["/checks/0/source_file", "/checks/0/source_excerpt", "/checks/0/source_line"])

    def test_diagnostic_offsets_index_original_crlf_and_utf8_bytes(self):
        source = 'label = "é"\r\nverdict = gap >= 1\r\n'
        excerpt = 'label = "é"\r\nverdict = gap > 1'
        with self.assertRaises(EvidenceError) as raised:
            self.match(source, excerpt)
        difference = raised.exception.issues[0]["diagnostic"]["first_difference"]
        self.assertEqual(excerpt[difference["excerpt_character_offset"]], " ")
        self.assertEqual(excerpt.encode()[difference["excerpt_utf8_byte_offset"]], ord(" "))
        self.assertEqual(difference["excerpt_character_offset"], excerpt.index(">") + 1)
        self.assertEqual(difference["excerpt_character_offset"], difference["normalized_excerpt_character_offset"] + 1)
        self.assertEqual(source[difference["source_character_offset"]], "=")
        self.assertEqual(source.encode()[difference["source_utf8_byte_offset"]], ord("="))


if __name__ == "__main__":
    unittest.main()
