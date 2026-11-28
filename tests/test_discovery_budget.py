"""Source budgets bind the complete UTF-8 bytes, never a truncated review slice."""

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discovery_budget as budget


class TestSourceBudget(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.spec = {"code": "derive.py", "verifier": "verify.py"}
        self.write("code", b"print('derive')\n")
        self.write("verifier", b"print('verify')\n")

    def write(self, key, content):
        (self.root / self.spec[key]).write_bytes(content)

    def inspect(self):
        return budget.inspect_sources(self.root, self.spec)

    def test_utf8_byte_boundary_and_prompt_use_the_same_limit(self):
        at_limit = ("# " + "é" * ((budget.SCRIPT_BYTE_LIMIT - 2) // 2)).encode()
        self.assertEqual(len(at_limit), budget.SCRIPT_BYTE_LIMIT)
        self.write("code", at_limit)
        report = self.inspect()
        self.assertTrue(report["within_budget"])
        self.assertEqual(budget.read_review_sources(report, self.root)["code"]["content"].encode(), at_limit)
        self.write("code", at_limit + b"\n")
        report = self.inspect()
        self.assertFalse(report["within_budget"])
        self.assertEqual(report["sources"]["code"]["over_budget_bytes"], 1)
        self.assertIn(f"at most {budget.SCRIPT_BYTE_LIMIT} UTF-8 bytes", budget.budget_prompt())
        with self.assertRaisesRegex(budget.SourceBudgetError, "exceeds"):
            budget.read_review_sources(report, self.root)

    def test_report_measures_and_retains_both_reported_oversized_files(self):
        code = b"# " + b"x" * (85_669 - 3) + b"\n"
        verifier = b"# " + b"y" * (109_368 - 3) + b"\n"
        self.write("code", code)
        self.write("verifier", verifier)
        report = self.inspect()
        self.assertFalse(report["within_budget"])
        self.assertTrue(report["repair_context_available"])
        for key, source, over in (("code", code, 25_669), ("verifier", verifier, 49_368)):
            row = report["sources"][key]
            self.assertEqual(row["bytes"], len(source))
            self.assertEqual(row["over_budget_bytes"], over)
            self.assertEqual(row["sha256"], hashlib.sha256(source).hexdigest())
            self.assertEqual((self.root / self.spec[key]).read_bytes(), source)
        instructions = budget.repair_prompt(report)
        self.assertIn("85669 bytes", instructions)
        self.assertIn("49368 bytes over", instructions)
        self.assertIn("not a scientific verdict", instructions)
        self.assertIn("Do not weaken the verifier", instructions)

    def test_lines_are_readability_advice_not_an_executable_limit(self):
        self.write("code", b"# short comment\n" * 500)
        self.write("verifier", b"# short comment\n" * 300)
        report = self.inspect()
        self.assertTrue(report["within_budget"])
        self.assertEqual(report["sources"]["code"]["lines"], 500)
        self.assertEqual(report["sources"]["verifier"]["lines"], 300)
        prompt = budget.budget_prompt()
        self.assertIn("soft readability targets", prompt)
        self.assertIn("Do not minify", prompt)
        self.assertIn("independent endpoint verification", prompt)

    def test_line_counts_handle_crlf_and_unterminated_final_lines(self):
        for source, lines in ((b"", 0), (b"a", 1), (b"a\n", 1),
                              (b"a\r\nb\rc\nlast", 4), (b"a" * 65535 + b"\r\nb", 2)):
            with self.subTest(source_length=len(source)):
                self.write("code", source)
                self.assertEqual(self.inspect()["sources"]["code"]["lines"], lines)

    def test_huge_source_has_full_hash_but_cannot_enter_revision_context(self):
        source = b"#" * (budget.REVISION_SOURCE_BYTE_LIMIT + 1)
        self.write("code", source)
        report = self.inspect()
        self.assertFalse(report["repair_context_available"])
        self.assertEqual(report["sources"]["code"]["sha256"], hashlib.sha256(source).hexdigest())

    def test_changed_source_never_reuses_an_earlier_review_body(self):
        report = self.inspect()
        self.write("code", b"print('mutate')\n")
        with self.assertRaisesRegex(budget.SourceBudgetError, "changed after"):
            budget.read_review_sources(report, self.root)

    def test_invalid_utf8_is_rejected_without_replacement_or_truncation(self):
        self.write("code", b"print('x')\n\xff")
        with self.assertRaisesRegex(budget.SourceBudgetError, "not valid UTF-8"):
            self.inspect()

    def test_sources_must_be_regular_contained_files(self):
        for relative in ("../derive.py", "/tmp/derive.py", "nested/../derive.py"):
            with self.subTest(relative=relative), self.assertRaises(budget.SourceBudgetError):
                budget.inspect_sources(self.root, {**self.spec, "code": relative})
        (self.root / "link.py").symlink_to(self.root / "derive.py")
        with self.assertRaises(budget.SourceBudgetError):
            budget.inspect_sources(self.root, {**self.spec, "code": "link.py"})
        with self.assertRaises(budget.SourceBudgetError):
            budget.inspect_sources(self.root, {**self.spec, "code": "."})


if __name__ == "__main__":
    unittest.main()
