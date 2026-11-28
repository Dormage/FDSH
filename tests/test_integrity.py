"""Regression tests for false passes, disclosure leaks, and adaptive holdout reuse."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_prior import lab, make_project, PAPER, PARAGRAPH, row, spec_of, facts

LAB = Path(__file__).resolve().parents[1] / 'lab'


class TestProtocolValidation(unittest.TestCase):
    def good(self):
        return {'passed': True, 'falsifier_triggered': False,
                'metrics': {'gap': 0.2, 'decisive': 'mean gap'}, 'diagnostics': {}}

    def test_truthy_strings_and_integers_are_not_boolean_verdicts(self):
        for value in ('false', 'true', 1, 0, [], None):
            with self.subTest(value=value):
                self.assertTrue(lab.verdict_problems({**self.good(), 'passed': value}))

    def test_nonfinite_or_boolean_numeric_evidence_is_refused(self):
        for value in (float('nan'), float('inf'), True, '0.2'):
            self.assertTrue(lab.verdict_problems({**self.good(), 'metrics': {'gap': value}}))
        self.assertTrue(lab.verdict_problems({**self.good(), 'diagnostics': {'p': float('nan')}}))

    def test_contradictory_or_incomplete_verdict_is_refused(self):
        self.assertTrue(lab.verdict_problems({**self.good(), 'falsifier_triggered': True}))
        self.assertTrue(lab.verdict_problems({'passed': True}))
        self.assertEqual(lab.verdict_problems(self.good()), [])

    def test_registered_numeric_rule_is_computed_by_the_harness(self):
        spec = {'decision': {'metric': 'gap', 'operator': 'gt', 'threshold': 0.3}}
        errors, decision = lab.registered_decision(spec, self.good())
        self.assertTrue(errors)
        self.assertFalse(decision['computed_passed'])
        honest = {**self.good(), 'passed': False, 'falsifier_triggered': True}
        self.assertEqual(lab.registered_decision(spec, honest)[0], [])

    def test_registered_rule_rejects_bad_thresholds_missing_metrics_and_booleans(self):
        for threshold in (True, '0.2', float('inf'), None):
            self.assertTrue(lab.decision_contract_errors({'decision': {
                'metric': 'gap', 'operator': 'gt', 'threshold': threshold}}))
        spec = {'decision': {'metric': 'gap', 'operator': 'gt', 'threshold': 0}}
        for value in (True, '1', None, float('nan')):
            self.assertTrue(lab.registered_decision(spec, {**self.good(), 'metrics': {'gap': value}})[0])
        self.assertTrue(lab.decision_contract_errors({'decision': {'operator': []}}))


class TestDisclosureIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = make_project(self.temp.name, prior='none', corpus='')
        self.addCleanup(lambda: lab.configure_project(LAB.parent))
        self.lock = {'l0': 'l0', 'files': lab.hash_tree(self.root / 'l0')}
        self.profile = lab.problem_profile()

    def test_sampled_copy_is_capped_without_a_usable_split(self):
        split = {**self.profile['split'], 'holdout': 0}
        view = self.root / 'view'
        manifest = lab.materialize_split(self.lock, split, view, profile=self.profile, limit=3)
        self.assertEqual(len((view / 't.csv').read_text().splitlines()), 4)
        self.assertEqual(manifest['files']['t.csv']['written'], 3)

    def test_missing_key_fallback_split_and_disclosure_agree(self):
        split = {**self.profile['split'], 'key': 'absent'}
        view, held = self.root / 'view', self.root / 'held'
        manifest = lab.materialize_split(self.lock, split, view, held, profile=self.profile)
        self.assertTrue(manifest['active'])
        visible = set((view / 't.csv').read_text().splitlines()[1:])
        holdout = set((held / 't.csv').read_text().splitlines()[1:])
        self.assertTrue(holdout)
        self.assertFalse(visible & holdout)
        text, disclosures = lab.disclose(self.lock, 'full', 5, split, self.profile, view)
        self.assertFalse(set(text.splitlines()) & holdout)
        self.assertEqual(disclosures['t.csv']['holdout'], len(holdout))

    def test_every_locked_file_can_be_evidence(self):
        for number in range(30):
            (self.root / 'l0' / f'z{number:02}.csv').write_text('x,y\n1,2\n')
        self.lock['files'] = lab.hash_tree(self.root / 'l0')
        _, disclosures = lab.disclose(self.lock, 'blind', 5, self.profile['split'], self.profile)
        self.assertEqual(set(disclosures), set(self.lock['files']))

    def test_plate_key_has_the_same_partition_across_files_and_tsv(self):
        split = {**self.profile['split'], 'key': 'plate_id'}
        for name, delimiter in [('edges.csv', ','), ('colonies.tsv', '\t')]:
            path = self.root / 'l0' / name
            path.write_text(delimiter.join(['plate_id', 'value']) + '\n' +
                            '\n'.join(delimiter.join([str(i), str(i * 3)]) for i in range(120)) + '\n')
        self.lock['files'] = lab.hash_tree(self.root / 'l0')
        lab.materialize_split(self.lock, split, self.root / 'view', self.root / 'held', profile=self.profile)
        a = {r.split(',')[0] for r in (self.root / 'held' / 'edges.csv').read_text().splitlines()[1:]}
        b = {r.split('\t')[0] for r in (self.root / 'held' / 'colonies.tsv').read_text().splitlines()[1:]}
        self.assertTrue(a)
        self.assertEqual(a, b)

    def test_multiline_csv_is_refused_instead_of_silently_split(self):
        path = self.root / 'l0' / 'multiline.csv'
        path.write_text('id,description\n1,"first line\nsecond line"\n')
        with self.assertRaises(SystemExit):
            lab.part_counts(path, path.name, self.profile['split'])

    def test_json_graph_is_one_object_not_line_records(self):
        path = self.root / 'l0' / 'graph.json'
        path.write_text(json.dumps({'nodes': [1, 2], 'edges': [[1, 2]]}, indent=2))
        counts = lab.part_counts(path, path.name, self.profile['split'])
        self.assertEqual(counts['kind'], 'opaque')
        self.assertEqual(counts['holdout'], 0)


class TestRunIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = make_project(self.temp.name, prior='none', corpus='')
        self.addCleanup(lambda: lab.configure_project(LAB.parent))
        self.exp = self.root / 'experiments' / 'one'
        self.exp.mkdir(parents=True)
        (self.exp / 'experiment.toml').write_text('''id = "one"
title = "Controlled fixture"
plan = "Evaluate the declared mean on unseen records using a reviewed checker."
code = "derive.py"
verifier = "verify.py"
produces = "results.csv"
timeout_s = 2
p_confirm = 0.6
[claim]
statement = "The held-out records have positive mean relative to a zero reference."
falsifier = "The held-out records have a mean at or below zero."
check = "metric"
against = "null"
scope = "rows"
evidence = ["t.csv"]
''')
        (self.exp / 'derive.py').write_text("import os\nfrom pathlib import Path\nPath(os.environ['OUT'], 'results.csv').write_text('value\\n1\\n')\n")
        (self.exp / 'verify.py').write_text('''import csv, json, sys
from pathlib import Path
payload = json.load(sys.stdin)
rows = list(csv.DictReader((Path(payload['holdout']) / 't.csv').open()))
gap = sum(float(row['v']) for row in rows) / len(rows)
print(json.dumps({'passed': gap > 0, 'falsifier_triggered': gap <= 0,
'evaluated_on': 'holdout', 'holdout_n': len(rows), 'metrics': {'gap': gap},
'diagnostics': {}, 'conclusion': 'Fixture measurement.'}))
''')
        self.command('init', '--l0', 'l0')

    def command(self, *args, ok=True):
        proc = subprocess.run([sys.executable, str(LAB), '--project', str(self.root), *args],
                              capture_output=True, text=True, timeout=15)
        lab.configure_project(self.root)
        if ok:
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc

    def pin(self):
        digest = hashlib.sha256((self.exp / 'verify.py').read_bytes()).hexdigest()
        with (self.root / 'problem.toml').open('a') as stream:
            stream.write('\n[verification]\ntrusted_verifier_sha256 = "' + digest + '"\n')

    def latest(self):
        return list(lab.index().values())[-1]['finished']

    def test_self_authored_verifier_cannot_claim_independent_confirmation(self):
        self.command('run', 'experiments/one')
        result = self.latest()
        self.assertEqual(result['status'], 'passed')
        self.assertFalse(result['confirmatory'])
        self.assertIn('verifier_not_independently_pinned', result['confirmation_limits'])

    def test_first_trusted_use_is_eligible_reuse_is_exploratory(self):
        self.pin()
        self.command('run', 'experiments/one')
        self.assertTrue(self.latest()['confirmatory'])
        self.command('run', 'experiments/one')
        self.assertFalse(self.latest()['confirmatory'])
        self.assertIn('holdout_previously_used', self.latest()['confirmation_limits'])
        self.assertEqual(self.latest()['holdout_previous_uses'], ['exp-0001'])

    def test_verifier_timeout_is_recorded_and_spends_holdout(self):
        (self.exp / 'verify.py').write_text('import time\ntime.sleep(2)\n')
        spec = self.exp / 'experiment.toml'
        spec.write_text(spec.read_text().replace('timeout_s = 2', 'timeout_s = 0.3'))
        proc = self.command('run', 'experiments/one', ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn('Traceback', proc.stderr)
        self.assertEqual(self.latest()['status'], 'verifier_error')
        receipts = [e for e in lab.events() if e['event'] == 'verifier_started']
        self.assertEqual(len(receipts), 1)
        identity, previous = lab.holdout_use_history(lab.require_lock(), lab.problem_profile()['split'], lab.problem_profile())
        self.assertEqual(previous, ['exp-0001'])

    def test_derive_cannot_replace_its_checker(self):
        with (self.exp / 'derive.py').open('a') as stream:
            stream.write("Path('verify.py').write_text(\"print('forged verdict')\\n\")\n")
        proc = self.command('run', 'experiments/one', ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(self.latest()['status'], 'crashed')
        self.assertIn('verifier/original', self.latest()['result']['changed'])
        self.assertFalse(any(e['event'] == 'verifier_started' for e in lab.events()))

    def test_snapshot_and_initial_hashes_survive_a_later_edit(self):
        self.command('run', 'experiments/one')
        source = self.root / '.lab' / 'runs' / 'exp-0001' / 'source'
        original = (source / 'verify.py').read_bytes()
        (self.exp / 'verify.py').write_text("print('changed after run')\n")
        self.assertEqual((source / 'verify.py').read_bytes(), original)
        self.assertEqual(self.latest()['reproduce']['hashes']['verifier'], hashlib.sha256(original).hexdigest())

    def test_verifier_string_false_is_infrastructure_error(self):
        (self.exp / 'verify.py').write_text("print('{\"passed\": \"false\", \"falsifier_triggered\": false, \"metrics\": {}}')\n")
        proc = self.command('run', 'experiments/one', ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(self.latest()['status'], 'verifier_error')

    def test_verifier_cannot_ignore_registered_threshold(self):
        with (self.exp / 'experiment.toml').open('a') as stream:
            stream.write('\n[decision]\nmetric = "gap"\noperator = "gt"\nthreshold = 1000000\n')
        self.command('run', 'experiments/one', ok=False)
        self.assertEqual(self.latest()['status'], 'verifier_error')
        self.assertIn('registered numeric decision', ' '.join(self.latest()['result']['problems']))

    def test_manual_run_rejects_nonfinite_forecast_before_ledger_write(self):
        path = self.exp / 'experiment.toml'
        path.write_text(path.read_text().replace('p_confirm = 0.6', 'p_confirm = nan'))
        proc = self.command('run', 'experiments/one', ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('p_confirm must be a finite number', proc.stderr)
        self.assertEqual(lab.index(), {})

    def test_inconclusive_measurements_remain_visible_without_becoming_falsification(self):
        (self.exp / 'verify.py').write_text('''import csv, json, sys
from pathlib import Path
payload = json.load(sys.stdin)
rows = list(csv.DictReader((Path(payload['holdout']) / 't.csv').open()))
print(json.dumps({'passed': False, 'falsifier_triggered': False,
'evaluated_on': 'holdout', 'holdout_n': len(rows),
'metrics': {'gap': 0.125, 'p_value': 0.4, 'decisive': 'gap=0.125'},
'diagnostics': {}}))
''')
        with (self.exp / 'experiment.toml').open('a') as stream:
            stream.write('\n[decision]\nmetric = "gap"\noperator = "gt"\nthreshold = 0.2\n')
        self.pin()
        proc = self.command('run', 'experiments/one')
        result = self.latest()
        self.assertIn('inconclusive', proc.stdout)
        self.assertEqual(result['status'], 'inconclusive')
        self.assertIsNone(result['brier'])
        self.assertFalse(result['confirmatory'])
        self.assertIn('inconclusive_result', result['confirmation_limits'])
        self.assertNotIn('no_valid_verdict', result['confirmation_limits'])
        self.assertEqual(result['result']['metrics']['gap'], 0.125)
        self.assertIsNone(lab.latest_passed('one'))
        brief = lab.own_results_brief()
        self.assertIn('INCONCLUSIVE', brief)
        self.assertIn('0.125', brief)
        self.assertNotIn('REJECTED:', brief)
        self.command('report')
        report = (self.root / 'reports' / 'report.md').read_text()
        self.assertIn('1 were inconclusive', report)
        self.assertIn('0 triggered their falsifier', report)
        digest = self.command('digest', '--stdout').stdout
        self.assertIn('What remains inconclusive', digest)
        self.assertIn('0.125', digest)
        self.assertNotIn('What failed, and why', digest)
        self.assertNotIn('mean Brier', digest)
        facts = lab.digest_facts(lab.problem_profile())
        self.assertEqual(len(facts['inconclusive']), 1)
        self.assertEqual(facts['failed'], [])

    def test_profile_changes_during_verification_invalidate_verdict(self):
        with (self.exp / 'verify.py').open('a') as stream:
            stream.write("Path('../../problem.toml').write_text('# changed')\n")
        self.command('run', 'experiments/one', ok=False)
        self.assertEqual(self.latest()['status'], 'crashed')
        self.assertIn('profile/original', self.latest()['result']['changed'])

    def test_missing_scientific_package_is_setup_failure_without_installing(self):
        with (self.root / 'problem.toml').open('a') as stream:
            stream.write('\n[execution]\npackages = ["fdsh-deliberately-nonexistent-package"]\n')
        proc = self.command('run', 'experiments/one', ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('no packages were installed', proc.stderr)
        self.assertEqual(lab.index(), {})

    def test_existing_scientific_environment_executes_and_records_versions(self):
        try:
            version = importlib.metadata.version('numpy')
        except importlib.metadata.PackageNotFoundError:
            self.skipTest('optional numpy is not preinstalled in this test environment')
        with (self.root / 'problem.toml').open('a') as stream:
            stream.write('\n[execution]\npython = ' + json.dumps(sys.executable) + '\npackages = ["numpy"]\n')
        (self.exp / 'derive.py').write_text("import os, numpy as np\nfrom pathlib import Path\nPath(os.environ['OUT'], 'results.csv').write_text(str(np.array([1, 1]).sum()))\n")
        self.command('run', 'experiments/one')
        runtime = self.latest()['reproduce']['runtime']
        self.assertEqual(runtime['packages']['numpy'], version)
        self.assertEqual(len(runtime['executable_sha256']), 64)
        source = self.root / '.lab' / 'runs' / 'exp-0001' / 'source'
        self.assertEqual(json.loads((source / 'runtime.json').read_text()), runtime)
        self.assertEqual((source.parent / 'out' / 'results.csv').read_text(), '2')


class TestOfflineCorpusIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = make_project(self.temp.name)
        self.addCleanup(lambda: lab.configure_project(LAB.parent))

    def test_required_novelty_can_only_mean_checked_against_frozen_corpus(self):
        lab.gate_claim.has_web = False
        profile = {**lab.problem_profile(), 'novelty': 'require'}
        problems, record = lab.gate_claim(spec_of(), facts(), profile, [row()])
        self.assertEqual(problems, [])
        self.assertEqual(record['novelty_status'], 'corpus_checked')
        self.assertEqual(record['novelty_scope'], 'offline_corpus')
        self.assertEqual(record['novelty_local_hits'], ['kc-0001'])

    def test_curated_cards_are_indexed_as_summaries(self):
        (self.root / 'l0' / 'papers' / 'note.md').write_text(PAPER)
        (self.root / 'l0' / 'papers' / 'sources.json').write_text(json.dumps([
            {'card': 'note.md', 'title': 'Curated source', 'year': 2025, 'authors': ['A']}]))
        profile = lab.problem_profile()
        meta = lab.corpus_metadata(profile)
        self.assertEqual(meta['papers/note.md']['quote_kind'], 'curator_summary')
        lock = {'files': lab.hash_tree(self.root / 'l0')}
        self.assertEqual(lab.corpus_papers(lock, profile), ['papers/note.md'])
        self.assertIn('note.md', lab.corpus_brief(profile, lock))

    def test_explicit_replication_is_not_mislabeled_a_new_discovery(self):
        proposed = spec_of(statement=PARAGRAPH,
                           predicate='degree centrality and citation count co-vary',
                           object='coauthorship networks')
        proposed['claim'].update({'purpose': 'replication', 'purpose_reason':
            'Independently check the published relationship on a new population with the same estimator.'})
        proposed['novelty']['verdict'] = 'already_tested'
        problems, record = lab.gate_claim(proposed, facts(), lab.problem_profile(), [row()])
        self.assertEqual(problems, [])
        self.assertEqual(record['purpose'], 'replication')
        self.assertFalse(record['confirmatory'])


if __name__ == '__main__':
    unittest.main()
