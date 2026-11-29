"""Exercise actual multimodal HTTP calls and scientific handoff boundaries.

The server is local and deterministic. It supplies plans, never observations or
results; no model credentials, dataset or web access are required.
"""

import base64
import contextlib
import copy
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("discovery_test_subject", ROOT / "discovery.py")
discovery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(discovery)

REVIEW_ROLES = ("implementation_reviewer", "algorithm_reviewer", "verification_reviewer")


def hypothesis():
    return {
        "id": "H1", "purpose": "discovery",
        "statement": "Material allocation predicts a registered geometric accessibility endpoint.",
        "mechanism": "Local resource allocation changes the distribution of conductance.",
        "prediction": "The fixed endpoint exceeds the radial matched allocation baseline.",
        "falsifier": "The fixed endpoint fails to exceed the preregistered minimum effect.",
        "unit_of_analysis": "An independently cultured plate is the replication unit.",
        "required_data": ["Registered graphs and plate identifiers"],
        "available_now": True, "uses_images": True,
        "nearest_prior_ids": ["FNG-001"],
        "difference": "This tests transfer under explicit reconstruction uncertainty.",
        "primary_outcome": "The prespecified difference in geometric accessibility.",
        "baseline": "A radial matched, material-conserving permutation baseline.",
        "null_model": "Paired signs are exchangeable across independent plates.",
        "confounders": ["Graph reconstruction uncertainty"],
        "negative_controls": ["Uniform-width synthetic networks"],
        "robustness_checks": ["Prespecified alternate crossing assignments"],
        "minimum_effect": "A fixed one-percent improvement in geometric accessibility.",
        "stopping_rule": "Run exactly one prespecified comparison and retain failures.",
        "replication_plan": "Repeat on prospectively collected independent plates.",
        "algorithm_outline": "Compute the fixed endpoint for observed and null graph ensembles.",
        "computational_budget": "Use exactly 999 permutations and no adaptive metric search.",
        "execution_parameters": {"seed": 1729, "runtime_seconds": 30},
        "decision": {"metric": "gap", "operator": "gt", "threshold": 0.0},
    }


def audit():
    return {"fatal_risks": [], "required_controls": [],
            "cannot_infer": ["Static graphs cannot measure actual cytoplasmic flow."],
            "suggested_questions": ["Which geometric predictions survive crossing uncertainty?"]}


def vision_reply(packet, uncertain=False):
    return {"sample_reviews": [
        {"sample_id": sample["sample_id"],
         "view_ids_seen": [view["id"] for view in packet["views"]
                           if view["sample_id"] == sample["sample_id"]],
         "decision": "uncertain" if uncertain else "usable", "findings": [],
         "uncertainty": "This synthetic fixture cannot demonstrate biological fusion.",
         "requires_human": uncertain}
        for sample in packet["samples"]],
        "limitations": ["A sampled image packet cannot validate an entire dataset."]}


class EndpointState:
    def __init__(self, packet=None):
        self.packet = packet
        self.hypothesis = hypothesis()
        self.skeptic = audit()
        self.measurement = audit()
        self.uncertain = False
        self.high_severity = False
        self.missing_controls = []
        self.finish_reason = "stop"
        self.post_evidence = ["execution"]
        self.next_action = "algorithm_revision"
        self.lock = threading.Lock()
        self.requests = []
        self.active = 0
        self.max_active = 0
        self.initial_finished = set()
        self.out_of_order = False
        self.errors = []
        self.initial_barrier = threading.Barrier(3, timeout=5)
        self.review_barrier = None
        self.review_responses = {}
        self.review_finish_reasons = {}
        self.review_calls = {role: 0 for role in REVIEW_ROLES}
        self.active_reviews = 0
        self.max_active_reviews = 0
        self.release_probe = None
        self.three_entered = threading.Event()
        self.six_entered = threading.Event()

    def role(self, body):
        prompt = body["messages"][1]["content"][0]["text"]
        task = prompt.rsplit("# Your task\n", 1)[-1]
        if task.startswith("Propose at most"):
            return "proposer"
        if task.startswith("Audit whether"):
            return "skeptic"
        if task.startswith("Inspect ONLY"):
            return "vision"
        if task.startswith("No image evidence"):
            return "measurement"
        if task.startswith("Review the hypotheses"):
            return "adjudicator"
        if task.startswith("Interpret this recorded experiment"):
            return "postmortem"
        if task.startswith("Review these generated scripts BEFORE execution"):
            for role in REVIEW_ROLES:
                if "# Review role: " + role in task:
                    return role
            return "implementation_reviewer"
        return "probe"

    def response(self, role):
        if role == "proposer":
            return {"hypotheses": [copy.deepcopy(self.hypothesis)], "abstain_reason": ""}
        if role == "skeptic":
            return self.skeptic
        if role == "measurement":
            return self.measurement
        if role == "vision":
            result = vision_reply(self.packet, self.uncertain)
            if self.high_severity:
                # Contradictory positive overall label must not erase a concrete
                # high-severity finding at an actual supplied pixel region.
                view = self.packet["views"][0]
                row = next(r for r in result["sample_reviews"] if r["sample_id"] == view["sample_id"])
                row["findings"] = [{"view_id": view["id"], "bbox_pixels": view["bbox_pixels"],
                                    "severity": "high", "issue": "Ambiguous crossing",
                                    "reason": "The image does not establish a physical junction."}]
            return result
        if role == "adjudicator":
            return {"candidates": [{"hypothesis_id": "H1", "decision": "advance",
                                    "reasons": ["A bounded exploratory comparison is proposed."],
                                    "missing_controls": self.missing_controls}],
                    "next_experiment": "H1", "stop_reason": ""}
        if role == "postmortem":
            return {"assessment": "The recorded negative test remains unsupported, without proving equivalence.",
                    "evidence_ids": self.post_evidence, "implementation_problems": [],
                    "scientific_limits": ["A synthetic fixture does not establish fungal biology."],
                    "next_action": self.next_action,
                    "next_experiment": "Check the alternative predeclared reconstruction mechanism."}
        if role in REVIEW_ROLES:
            if role in self.review_responses:
                return copy.deepcopy(self.review_responses[role])
            return {"verdict": "aligned", "protocol_mismatches": [], "correctness_risks": [],
                    "verification_gaps": [],
                    "reason": "The fixture computes a paired contrast and recomputes it independently."}
        return {"acknowledged": True}


@contextlib.contextmanager
def endpoint(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            body = json.loads(raw)
            role = state.role(body)
            with state.lock:
                state.active += 1
                state.max_active = max(state.max_active, state.active)
                state.requests.append({"role": role, "body": body, "raw": raw,
                                       "authorization": self.headers.get("Authorization"),
                                       "path": self.path})
                review_ordinal = None
                if role in REVIEW_ROLES:
                    review_ordinal = state.review_calls[role]
                    state.review_calls[role] += 1
                    state.active_reviews += 1
                    state.max_active_reviews = max(state.max_active_reviews, state.active_reviews)
                if state.active >= 3:
                    state.three_entered.set()
                if state.active >= 6:
                    state.six_entered.set()
                if role == "adjudicator" and len(state.initial_finished) != 3:
                    state.out_of_order = True
            try:
                if role in ("proposer", "skeptic", "vision", "measurement"):
                    state.initial_barrier.wait()
                elif role in REVIEW_ROLES and state.review_barrier is not None and review_ordinal == 0:
                    state.review_barrier.wait()
                elif role == "probe" and state.release_probe is not None:
                    if not state.release_probe.wait(5):
                        raise TimeoutError("probe release not signaled")
                answer = state.response(role)
                payload = json.dumps({"choices": [{"finish_reason": state.review_finish_reasons.get(role, state.finish_reason),
                                                    "message": {"content": json.dumps(answer)}}]}).encode()
                with state.lock:
                    if role in ("proposer", "skeptic", "vision", "measurement"):
                        state.initial_finished.add(role)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except Exception as exc:
                with state.lock:
                    state.errors.append(str(exc))
                self.send_error(500)
            finally:
                with state.lock:
                    state.active -= 1
                    if role in REVIEW_ROLES:
                        state.active_reviews -= 1

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def write_json(path, value):
    Path(path).write_text(json.dumps(value), encoding="utf-8")


def config(project, url, require_graphs=True):
    path = project / "endpoint.toml"
    path.write_text(
        '[model]\nbase_url = ' + json.dumps(url) + '\nname = "fixture-vision"\n'
        'api_key_env = "FDSH_TEST_KEY"\nmax_parallel = 3\ntimeout_s = 10\n'
        'max_tokens = 4096\ntemperature = 0.2\n[research]\nplanning_mode = "legacy"\n'
        'implementation_review = "whole"\nimage_derived_graphs = '
        + str(require_graphs).lower() + '\n', encoding="utf-8")
    return path


def computation_agent(directory):
    """A real executable proposer that binds its spec to the incoming protocol.

    Its two small programs compute from CSV by different numeric paths. Neither
    returns a canned verdict, and the verifier does not use the produced mean.
    """
    directory = Path(directory)
    programs = {
        "derive": '''import csv, json, math, os, tomllib
from pathlib import Path
spec = tomllib.loads(Path("experiment.toml").read_text())
params = spec["params"]
with (Path(os.environ["L0"]) / params["data_file"]).open() as source:
    rows = list(csv.DictReader(source))
differences = [float(row[params["observed_column"]]) - float(row[params["baseline_column"]]) for row in rows]
mean = math.fsum(differences) / len(differences)
Path(os.environ["OUT"], "result.json").write_text(json.dumps({"mean_difference": mean, "rows": len(rows)}))
print("Computed paired difference:", mean, "from", len(rows), "rows")
''',
        "verify": '''import csv, json, sys
from decimal import Decimal
from pathlib import Path
payload = json.load(sys.stdin)
params = payload["params"]
with (Path(payload["l0"]) / params["data_file"]).open() as source:
    rows = list(csv.DictReader(source))
observed = sum(Decimal(row[params["observed_column"]]) for row in rows)
baseline = sum(Decimal(row[params["baseline_column"]]) for row in rows)
gap = float((observed - baseline) / len(rows))
json.dump({"passed": gap > 0, "falsifier_triggered": gap <= 0,
           "evaluated_on": "full", "holdout_n": 0,
           "metrics": {"gap": gap, "recomputed_rows": len(rows)},
           "diagnostics": {"artifact_used_for_verdict": False},
           "conclusion": "The prespecified paired contrast was recomputed from the registered CSV."}, sys.stdout)
''',
    }
    fixture = directory / "programs.json"
    write_json(fixture, programs)
    executable = directory / "fixture-dsh"
    executable.write_text("#!" + sys.executable + "\n" + '''import json, os, re, sys
from pathlib import Path
if "--dump-config" in sys.argv:
    print("tools: []")
    raise SystemExit(0)
prompt = sys.stdin.read() if sys.argv[-1] == "-" else sys.argv[-1]
if prompt.startswith("You are the reader who decides"):
    print(json.dumps({"verdict": "contribution", "reason": "An independent numeric fixture checks the scientific handoff."}))
    raise SystemExit(0)
line = next(line for line in prompt.splitlines() if line.startswith("spec_json = "))
frozen_json = json.loads(line.split(" = ", 1)[1])
hyp = json.loads(frozen_json)
round_id = re.search(r'^round = "([^"]+)"$', prompt, re.M).group(1)
protocol_sha = re.search(r'^sha256 = "([^"]+)"$', prompt, re.M).group(1)
known_ids = list(dict.fromkeys(re.findall(r"kc-\\d{4}", prompt)))
def table(name, values):
    return "\\n[" + name + "]\\n" + "".join(key + " = " + json.dumps(value) + "\\n" for key, value in values.items())
document = "".join(key + " = " + json.dumps(value) + "\\n" for key, value in {
    "id": "numeric-fixture", "title": "Registered paired contrast fixture",
    "plan": "Compute a paired contrast from a registered CSV and independently recompute it with decimal arithmetic.",
    "code": "derive.py", "verifier": "verify.py", "produces": "result.json",
    "timeout_s": hyp["execution_parameters"]["runtime_seconds"], "p_confirm": 0.6}.items())
document += table("claim", {
    "statement": hyp["statement"], "falsifier": hyp["falsifier"], "purpose": hyp["purpose"],
    "purpose_reason": "This synthetic measurement audit checks that the harness preserves and interprets an unfavorable numerical result.",
    "expectation": "A paired recomputation should agree with the registered arithmetic, regardless of whether the desired positive result occurs.",
    "check": "metric", "against": "reference", "scope": "whole",
    "predicate": "registered paired accessibility exceeds the baseline", "object": "synthetic numerical fixture",
    "evidence": [hyp["execution_parameters"]["data_file"]]})
document += table("params", hyp["execution_parameters"])
document += table("decision", hyp["decision"])
document += table("prior", {"nearest": known_ids[:1],
    "difference": "This is a synthetic measurement audit of a computation handoff, not evidence of fungal transport or a claim of new biological behavior."})
document += table("novelty", {"queries": [], "sources": []})
document += table("protocol", {"round": round_id, "hypothesis_id": hyp["id"],
    "sha256": protocol_sha, "spec_json": frozen_json})
Path("experiment.toml").write_text(document)
programs = json.loads(Path(os.environ["FDSH_TEST_PROGRAMS"]).read_text())
Path("derive.py").write_text(programs["derive"])
Path("verify.py").write_text(programs["verify"])
print("Wrote the registered computation and independent arithmetic check.")
''', encoding="utf-8")
    executable.chmod(0o755)
    return executable, fixture


@unittest.skipUnless(Image is not None, "Pillow is required for image integration tests")
class TestImageEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.project = discovery.bootstrap(self.root / "project")
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.rows = []
        for i in range(3):
            sid = f"c{i + 1}"
            raw = Image.new("RGB", (192, 160))
            raw.putdata([(x, y, (x + y + i) % 256) for y in range(160) for x in range(192)])
            raw.save(self.assets / f"{sid}.png")
            mask = Image.new("RGB", raw.size, "black")
            ImageDraw.Draw(mask).line((10, 10, 180, 145), fill="white", width=3)
            mask.save(self.assets / f"{sid}-mask.png")
            overlay = raw.copy()
            ImageDraw.Draw(overlay).line((10, 10, 180, 145), fill="red", width=1)
            overlay.save(self.assets / f"{sid}-overlay.png")
            graph = self.assets / f"{sid}.json"
            write_json(graph, {"nodes": [[10, 10], [180, 145]], "edges": [[0, 1]]})
            receipt = {"graph_sha256": discovery.file_hash(graph),
                       "raw_sha256": discovery.file_hash(self.assets / f"{sid}.png"),
                       "overlay_sha256": discovery.file_hash(self.assets / f"{sid}-overlay.png")}
            write_json(self.assets / f"{sid}-receipt.json", receipt)
            self.rows.append({"sample_id": sid, "unit_id": sid, "plate_id": f"p{i + 1}",
                              "split": "holdout" if i == 2 else "development",
                              "raw_image": f"{sid}.png", "mask_image": f"{sid}-mask.png",
                              "graph_overlay": f"{sid}-overlay.png", "graph_file": f"{sid}.json",
                              "l0_graph_path": f"graphs/{sid}.json",
                              "overlay_provenance": f"{sid}-receipt.json",
                              "human_reviewed_connections": ["accepted-repair-001"],
                              "regions": [{"bbox_pixels": [16, 24, 80, 88],
                                           "reason": "Prespecified test junction"}]})
            for pic in (raw, mask, overlay):
                pic.close()
        self.manifest = self.assets / "manifest.json"
        write_json(self.manifest, {"samples": self.rows})

    def tearDown(self):
        self.tmp.cleanup()

    def packet(self, name="packet"):
        return discovery.make_packet(self.manifest, self.root / name, count=2,
                                     seed=1729, crops=1, crop_size=64)

    def freeze_project(self):
        """Execution fixtures must satisfy the same early preflight as users."""
        graph_dir = self.project / "l0/graphs"
        graph_dir.mkdir(parents=True)
        for sample in self.rows:
            shutil.copy2(self.assets / sample["graph_file"], graph_dir / sample["graph_file"])
        for args in (("init", "--l0", "l0"),
                     ("claims", "add", "--file", str(self.project / "l0/papers/fungal_networks/curated_claims.json"))):
            proc = subprocess.run([sys.executable, str(ROOT / "lab"), "--project", str(self.project), *args],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def run_fixture_round(self, state, packet_path, url, *, execute=False, max_design_revisions=None):
        cfg = config(self.project, url)
        if max_design_revisions is not None:
            with cfg.open("a") as handle:
                handle.write(f"max_design_revisions = {max_design_revisions}\n")
        env = {"FDSH_TEST_KEY": "fixture-secret-do-not-log"}
        if execute:
            agent, programs = computation_agent(self.root)
            env.update(DSH_BIN=str(agent), FDSH_TEST_PROGRAMS=str(programs))
        with patch.dict(os.environ, env):
            return discovery.run_round(
                self.project, cfg, self.project / "l0/papers/fungal_networks",
                "Which radial material allocation efficiency claims survive uncertainty?",
                self.project / "development_brief.md", packet_path, execute=execute)

    def test_seeded_crop_registration_and_holdout_isolation(self):
        first = discovery.read_json(self.packet("one"))
        second = discovery.read_json(self.packet("two"))
        self.assertEqual(first["views"], second["views"])
        self.assertEqual({r["sample_id"] for r in first["samples"]}, {"c1", "c2"})
        self.assertNotIn("c3", first["eligible_sample_ids"])
        groups = {}
        for view in first["views"]:
            groups.setdefault((view["sample_id"], view["region"]), []).append(view)
            if view["kind"] == "raw" and view["region"] != "overview":
                with Image.open(self.root / "one" / view["image"]) as crop:
                    self.assertEqual(crop.getpixel((0, 0))[:2], tuple(view["bbox_pixels"][:2]))
        for views in groups.values():
            self.assertEqual({v["kind"] for v in views}, {"raw", "mask", "overlay"})
            self.assertEqual(len({tuple(v["bbox_pixels"]) for v in views}), 1)
        self.assertTrue(all(s["graph_binding"] == "renderer_receipt_matches" for s in first["samples"]))
        self.assertTrue(all(s["human_reviewed_connections"] == ["accepted-repair-001"]
                            for s in first["samples"]))

    def test_plate_overlap_and_all_holdout_are_rejected(self):
        self.rows[2]["plate_id"] = self.rows[0]["plate_id"]
        write_json(self.manifest, {"samples": self.rows})
        with self.assertRaisesRegex(discovery.ContractError, "both development and holdout"):
            self.packet()
        for row in self.rows:
            row["split"] = "holdout"
        write_json(self.manifest, {"samples": self.rows})
        with self.assertRaisesRegex(discovery.ContractError, "no development images"):
            self.packet("all-holdout")

    def test_changed_pixels_holdout_forgery_and_mismatched_receipt_rejected(self):
        path = self.packet()
        packet = discovery.read_json(path)
        image_path = path.parent / packet["views"][0]["image"]
        original = image_path.read_bytes()
        image_path.write_bytes(original + b"tampered")
        with self.assertRaisesRegex(discovery.ContractError, "changed"):
            discovery.validate_packet(path)
        image_path.write_bytes(original)
        packet["samples"][0]["split"] = "holdout"
        write_json(path, packet)
        with self.assertRaises(discovery.ContractError):
            discovery.validate_packet(path)
        write_json(self.assets / "c1-receipt.json", {"graph_sha256": "0" * 64})
        with self.assertRaisesRegex(discovery.ContractError, "provenance"):
            self.packet("bad-receipt")

    def test_vision_rejects_out_of_crop_coordinates_and_string_booleans(self):
        packet = discovery.read_json(self.packet())
        review = vision_reply(packet)
        discovery.validate_vision(review, packet)
        bad = copy.deepcopy(review)
        bad["sample_reviews"][0]["requires_human"] = "false"
        with self.assertRaises(discovery.ContractError):
            discovery.validate_vision(bad, packet)
        bad = copy.deepcopy(review)
        vid = bad["sample_reviews"][0]["view_ids_seen"][0]
        bad["sample_reviews"][0]["findings"] = [{"view_id": vid, "bbox_pixels": [-1, 0, 2, 2],
                                                "severity": "high", "issue": "False bridge",
                                                "reason": "Outside provided region"}]
        with self.assertRaisesRegex(discovery.ContractError, "outside"):
            discovery.validate_vision(bad, packet)

    def test_http_round_sends_pixels_records_provenance_and_serializes_adjudication(self):
        packet_path = self.packet()
        packet = discovery.read_json(packet_path)
        state = EndpointState(packet)
        with endpoint(state) as url:
            destination = self.run_fixture_round(state, packet_path, url)
        self.assertEqual(state.errors, [])
        self.assertEqual(state.max_active, 3)
        self.assertFalse(state.out_of_order)
        self.assertEqual([r["role"] for r in state.requests][-1], "adjudicator")
        self.assertEqual(len(state.requests), 4)
        self.assertTrue(all(r["path"] == "/v1/chat/completions" for r in state.requests))
        vision = next(r for r in state.requests if r["role"] == "vision")
        images = [part for part in vision["body"]["messages"][1]["content"] if part["type"] == "image_url"]
        self.assertEqual(len(images), len(packet["views"]))
        for part, view in zip(images, packet["views"]):
            prefix, encoded = part["image_url"]["url"].split(",", 1)
            self.assertEqual(prefix, "data:image/png;base64")
            self.assertEqual(base64.b64decode(encoded), (packet_path.parent / view["image"]).read_bytes())
        for request in state.requests:
            self.assertEqual(request["authorization"], "Bearer fixture-secret-do-not-log")
            if request["role"] != "vision":
                self.assertFalse(any(part["type"] == "image_url"
                                     for part in request["body"]["messages"][1]["content"]))
        for path in destination.rglob("*"):
            if path.suffix in (".json", ".jsonl", ".txt", ".md"):
                self.assertNotIn("fixture-secret-do-not-log", path.read_text())
        recorded = discovery.read_json(destination / "calls/measurement_auditor.request.json")
        recorded_images = [p for p in recorded["request"]["messages"][1]["content"] if p["type"] == "image_url"]
        self.assertTrue(all(p["image_url"]["url"].startswith("sha256:") for p in recorded_images))
        result = discovery.read_json(destination / "round.json")
        self.assertEqual(result["status"], "candidate_not_tested")
        self.assertFalse(result["confirmatory"])
        self.assertEqual(result["protocol_sha256"], discovery.digest(result["selected_hypothesis"]))
        self.assertTrue((destination / "lab_question.txt").is_file())

    def test_fatal_controls_and_qc_veto_an_advance_even_with_execute(self):
        packet_path = self.packet()
        packet = discovery.read_json(packet_path)
        cases = ("fatal", "controls", "vision", "high_severity", "missing_images")
        for index, case in enumerate(cases):
            with self.subTest(case=case):
                self.project = discovery.bootstrap(self.root / f"blocked-{index}")
                self.freeze_project()
                state = EndpointState(packet)
                if case == "fatal":
                    state.skeptic["fatal_risks"] = ["The declared outcome is absent."]
                elif case == "controls":
                    state.missing_controls = ["A prespecified negative control is missing."]
                elif case == "vision":
                    state.uncertain = True
                    state.hypothesis["uses_images"] = False
                elif case == "high_severity":
                    state.high_severity = True
                else:
                    state.hypothesis["uses_images"] = False
                with endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
                    destination = self.run_fixture_round(state, None if case == "missing_images" else packet_path,
                                                         url, execute=True, max_design_revisions=0)
                    execute.assert_not_called()
                row = discovery.read_json(destination / "round.json")
                self.assertEqual(row["status"], "needs_revision_or_data")
                self.assertTrue(row["blocking_reasons"])
                self.assertFalse((destination / "lab_question.txt").exists())

    def test_failed_execution_and_diagnostic_pixels_feed_the_next_round(self):
        packet_path = self.packet()
        self.freeze_project()
        packet = discovery.read_json(packet_path)
        run_dir = self.project / ".lab/runs/exp-fixture"
        out = run_dir / "out"
        out.mkdir(parents=True)
        (run_dir / "code.log").write_text("Fixture computation ended; effect = -0.2.\n")
        plot = Image.new("RGB", (40, 30), "white")
        ImageDraw.Draw(plot).line((0, 29, 39, 0), fill="blue")
        plot.save(out / "diagnostic.png")
        plot.close()
        write_json(out / "result.json", {"effect": -0.2, "visual_evidence": [
            {"path": "diagnostic.png", "sha256": discovery.file_hash(out / "diagnostic.png"),
             "description": "Computed synthetic diagnostic, not raw microscopy."}]})
        result = {"status": "failed", "tested": True, "attempt": "exp-fixture",
                  "verdict": {"status": "failed", "result": {"passed": False, "metrics": {"gap": -0.2}},
                              "artifacts": [{"name": "result.json", "sha256": discovery.file_hash(out / "result.json")}]}}
        state = EndpointState(packet)
        state.post_evidence = ["execution", "code.log", "diagnostic-1"]
        with endpoint(state) as url:
            # The test supplies a completed verifier result; numerical execution
            # is tested independently in test_reference_verifier.py.
            with patch.object(discovery, "execute_in_lab", return_value=result):
                first = self.run_fixture_round(state, packet_path, url, execute=True)
            self.assertEqual(discovery.read_json(first / "execution.json")["status"], "failed")
            post = discovery.read_json(first / "postmortem.json")
            self.assertEqual(post["status"], "model_interpretation_not_verification")
            request = next(r for r in state.requests if r["role"] == "postmortem")
            parts = request["body"]["messages"][1]["content"]
            image = next(part for part in parts if part["type"] == "image_url")
            self.assertEqual(base64.b64decode(image["image_url"]["url"].split(",", 1)[1]),
                             (out / "diagnostic.png").read_bytes())
            self.assertTrue(any("agent_generated_diagnostic" in part.get("text", "") for part in parts))
            history = discovery.research_history(self.project)
            self.assertEqual(history[0]["execution_status"], "failed")
            self.assertFalse(history[0]["result"]["passed"])
            self.assertIn("postmortem", history[0])
            second = self.run_fixture_round(state, packet_path, url)
            next_proposer = [r for r in state.requests if r["role"] == "proposer"][-1]
            prompt = next_proposer["body"]["messages"][1]["content"][0]["text"]
            self.assertIn('"execution_status":"failed"', prompt)
            self.assertIn('"passed":false', prompt)
            self.assertIn("postmortem", prompt)
            self.assertTrue(any("identical hypothesis" in reason
                                for reason in discovery.read_json(second / "round.json")["blocking_reasons"]))
        self.assertEqual(state.errors, [])

    def test_diagnostic_image_change_is_rejected(self):
        run_dir = self.root / "run"
        out = run_dir / "out"
        out.mkdir(parents=True)
        picture = Image.new("RGB", (16, 16), "blue")
        picture.save(out / "plot.png")
        picture.close()
        write_json(out / "result.json", {"visual_evidence": [
            {"path": "plot.png", "sha256": discovery.file_hash(out / "plot.png"),
             "description": "Generated plot"}]})
        verdict = {"artifacts": [{"name": "result.json", "sha256": discovery.file_hash(out / "result.json")}]}
        with (out / "plot.png").open("ab") as stream:
            stream.write(b"changed")
        with self.assertRaisesRegex(discovery.ContractError, "diagnostic image"):
            discovery.diagnostic_images(run_dir, verdict, self.root / "diagnostic-copy")

    def test_stale_visual_graph_cannot_enter_execution(self):
        packet_path = self.packet()
        destination = self.project / ".discovery/rounds/stale"
        destination.mkdir(parents=True)
        shutil.copytree(packet_path.parent, destination / "packet")
        labstate = self.project / ".lab"
        labstate.mkdir()
        packet = discovery.read_json(packet_path)
        files = {}
        for sample in packet["samples"]:
            rel = sample["graph_source"]["l0_path"]
            target = self.project / "l0" / rel
            target.parent.mkdir(exist_ok=True)
            target.write_text('{"different_graph": true}')
            files[rel] = discovery.file_hash(target)
        write_json(labstate / "l0.lock", {"l0": "l0", "files": files})
        with self.assertRaisesRegex(discovery.ContractError, "visually reviewed graph"):
            discovery.execute_in_lab(self.project, destination,
                                     {"image_derived_graphs": True, "selected_hypothesis": hypothesis()},
                                     "headless", 1)


class TestDiscoveryContracts(unittest.TestCase):
    def test_three_implementation_reviews_overlap_on_the_same_frozen_evidence(self):
        """The three available inferences inspect the same scripts concurrently."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            proposal = root / "proposal"
            proposal.mkdir()
            (proposal / "derive.py").write_text('print("fixture computation")\n')
            (proposal / "verify.py").write_text('print("fixture independent check")\n')
            spec = {"code": "derive.py", "verifier": "verify.py",
                    "params": {"seed": 1729, "runtime_seconds": 30},
                    "decision": {"metric": "gap", "operator": "gt", "threshold": 0.0}}
            record = {"round": "parallel-review-fixture", "selected_hypothesis": hypothesis()}
            state = EndpointState()
            state.review_barrier = threading.Barrier(3, timeout=5)
            with endpoint(state) as url:
                cfg = discovery.model_config(config(root, url, require_graphs=False))
                cfg["api_key_env"] = ""
                client = discovery.ModelClient(cfg, root / "calls")
                result = discovery.review_implementation(client, proposal, spec, record)
            self.assertEqual(state.max_active_reviews, 3)
            self.assertEqual(state.max_active, 3)
            self.assertEqual(state.review_calls, {role: 1 for role in REVIEW_ROLES})
            self.assertEqual(len(state.requests), 3)
            self.assertEqual(result["verdict"], "aligned")
            self.assertEqual(set(result["reviews"]), set(REVIEW_ROLES))
            self.assertEqual(result["status"], "model_review_not_trusted_verification")
            self.assertEqual(result["reviewed_sources"], {
                "code": discovery.file_hash(proposal / "derive.py"),
                "verifier": discovery.file_hash(proposal / "verify.py")})
            shared_evidence = []
            for request in state.requests:
                prompt = request["body"]["messages"][1]["content"][0]["text"]
                evidence = prompt.split("\n# Protocol\n", 1)[1].split("\n# Exact response contract\n", 1)[0]
                shared_evidence.append(evidence)
                role = request["role"]
                self.assertIn("# Review role: " + role, prompt)
                self.assertTrue((root / "calls" / f"{role}.response.json").exists())
                self.assertTrue((root / "calls" / f"{role}.accepted.json").exists())
            self.assertEqual(len(set(shared_evidence)), 1)
            self.assertIn(discovery.canonical(record), shared_evidence[0])
            self.assertIn(discovery.canonical(spec), shared_evidence[0])
            self.assertEqual(state.errors, [])

    def test_one_implementation_reviewer_veto_or_error_prevents_adoption_and_execution(self):
        """Two positive opinions cannot overrule a third review or missing answer."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            agent, programs = computation_agent(root)
            for case in ("veto", "finding", "error"):
                with self.subTest(case=case):
                    project = discovery.bootstrap(root / case)
                    (project / "l0/pairs.csv").write_text(
                        "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n")
                    for args in (("init", "--l0", "l0"),
                                 ("claims", "add", "--file", str(project / "l0/papers/fungal_networks/curated_claims.json"))):
                        proc = subprocess.run([sys.executable, str(ROOT / "lab"), "--project", str(project), *args],
                                              capture_output=True, text=True, timeout=30)
                        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                    state = EndpointState()
                    state.review_barrier = threading.Barrier(3, timeout=5)
                    state.hypothesis.update({
                        "purpose": "measurement_audit", "data_scope": "synthetic_only", "uses_images": False,
                        "execution_parameters": {"seed": 1729, "runtime_seconds": 30,
                                                 "data_file": "pairs.csv", "observed_column": "observed",
                                                 "baseline_column": "baseline"}})
                    if case == "veto":
                        reply = state.response("verification_reviewer")
                        reply.update(verdict="reject", verification_gaps=[
                            "Fixture veto: an independently specified negative control is missing."])
                        state.review_responses["verification_reviewer"] = reply
                    elif case == "finding":
                        reply = state.response("algorithm_reviewer")
                        reply["correctness_risks"] = [
                            "Fixture finding: the reference arithmetic does not cover a zero-denominator case."]
                        state.review_responses["algorithm_reviewer"] = reply
                    else:
                        state.review_finish_reasons["algorithm_reviewer"] = "length"
                    env = {"DSH_BIN": str(agent), "FDSH_TEST_PROGRAMS": str(programs),
                           "FDSH_TEST_KEY": "fixture-secret-do-not-log"}
                    with endpoint(state) as url, patch.dict(os.environ, env):
                        cfg = config(project, url, require_graphs=False)
                        with cfg.open("a") as handle:
                            handle.write("max_implementation_revisions = 0\n")
                            if case == "error":
                                # This fixture truncates forever. Pause locally
                                # so we can inspect the no-adoption invariant;
                                # finite continuation chains have their own tests.
                                handle.write("task_continuation_limit = 0\n")
                        args = (project, cfg, project / "l0/papers/fungal_networks",
                                "Which material allocation efficiency comparisons survive a numeric reconstruction audit?",
                                project / "development_brief.md")
                        if case == "error":
                            with self.assertRaisesRegex(discovery.ContractError, "implementation review incomplete"):
                                discovery.run_round(*args, execute=True, timeout=20)
                            rounds = list((project / ".discovery/rounds").iterdir())
                            self.assertEqual(len(rounds), 1)
                            destination = rounds[0]
                        else:
                            destination = discovery.run_round(*args, execute=True, timeout=20)
                    ledger = [json.loads(line) for line in (project / ".lab/ledger.jsonl").read_text().splitlines()]
                    events = [row["event"] for row in ledger]
                    self.assertEqual(events.count("proposal_started"), 1)
                    self.assertEqual(events.count("proposal_finished"), 1)
                    self.assertEqual(events.count("proposal_adopted"), 0)
                    self.assertEqual(events.count("attempt_started"), 0)
                    self.assertFalse((destination / "lab-adopt.json").exists())
                    self.assertFalse((destination / "lab-run.json").exists())
                    self.assertEqual(state.review_calls, {role: 1 for role in REVIEW_ROLES})
                    self.assertEqual(state.max_active_reviews, 3)
                    self.assertEqual(state.max_active, 3)
                    for role in REVIEW_ROLES:
                        self.assertTrue((destination / "calls" / f"{role}.response.json").exists())
                    if case == "error":
                        self.assertTrue((destination / "calls/algorithm_reviewer.error.json").exists())
                        self.assertFalse((destination / "execution.json").exists())
                        self.assertFalse((destination / "implementation_review.json").exists())
                    else:
                        result = discovery.read_json(destination / "execution.json")
                        self.assertEqual(result["status"], "implementation_needs_revision")
                        self.assertFalse(result["tested"])
                        review = discovery.read_json(destination / "implementation_review.json")
                        self.assertEqual(set(review["reviews"]), set(REVIEW_ROLES))
                        self.assertEqual(review["verdict"], "reject" if case == "veto" else "revise")
                    self.assertEqual(state.errors, [])

    def test_executable_campaign_records_a_real_negative_run_and_refuses_recycled_trial(self):
        """Real HTTP, executable DSH handoff, lab CLI, and both numeric programs.

        The scripted model deliberately proposes the same trial again. The next
        context must contain its measured negative result, and the duplicate
        must not acquire another attempt or become confirmatory.
        """
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = discovery.bootstrap(root / "project")
            (project / "l0/pairs.csv").write_text(
                "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n")
            for args in (("init", "--l0", "l0"),
                         ("claims", "add", "--file", str(project / "l0/papers/fungal_networks/curated_claims.json"))):
                proc = subprocess.run([sys.executable, str(ROOT / "lab"), "--project", str(project), *args],
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            agent, programs = computation_agent(root)
            state = EndpointState()
            state.review_barrier = threading.Barrier(3, timeout=5)
            state.hypothesis.update({
                "purpose": "measurement_audit", "data_scope": "synthetic_only", "uses_images": False,
                "statement": "The registered paired material allocation efficiency exceeds its numerical baseline in this synthetic fixture.",
                "falsifier": "The independently recomputed paired mean difference is at or below the fixed zero threshold.",
                "required_data": ["The registered pairs.csv synthetic numeric fixture"],
                "primary_outcome": "The arithmetic mean of observed minus baseline values in pairs.csv.",
                "baseline": "The predeclared paired baseline column of the synthetic numeric fixture.",
                "minimum_effect": "The paired mean difference must be strictly above zero.",
                "algorithm_outline": "Compute paired differences and independently recompute the difference of sums using decimal arithmetic.",
                "computational_budget": "One pass through the three registered rows and no parameter search.",
                "execution_parameters": {"seed": 1729, "runtime_seconds": 30,
                                         "data_file": "pairs.csv", "observed_column": "observed",
                                         "baseline_column": "baseline"},
            })
            state.post_evidence = ["execution", "code.log", "verifier.log", "artifact:result.json"]
            env = {"DSH_BIN": str(agent), "FDSH_TEST_PROGRAMS": str(programs),
                   "FDSH_TEST_KEY": "fixture-secret-do-not-log"}
            with endpoint(state) as url, patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
                campaign_dir = discovery.run_campaign(
                    project, config(project, url, require_graphs=False), project / "l0/papers/fungal_networks",
                    "Which material allocation efficiency comparisons survive a numeric reconstruction audit?",
                    project / "development_brief.md", cycles=3, max_stalled=1, execute=True, timeout=20)
            campaign = discovery.read_json(campaign_dir / "finished.json")
            self.assertEqual(campaign["status"], "stalled_needs_input_or_protocol_revision")
            self.assertEqual(len(campaign["rounds"]), 2)
            self.assertEqual(campaign["rounds"][0]["execution_status"], "rejected")
            self.assertTrue(campaign["rounds"][0]["tested"])
            self.assertFalse(campaign["rounds"][1]["tested"])
            self.assertFalse(campaign["confirmation"])
            first = project / ".discovery/rounds" / campaign["rounds"][0]["round"]
            second = project / ".discovery/rounds" / campaign["rounds"][1]["round"]
            execution = discovery.read_json(first / "execution.json")
            verdict = execution["verdict"]
            self.assertEqual(verdict["result"]["metrics"]["gap"], -0.5)
            self.assertFalse(verdict["result"]["decision"]["computed_passed"])
            self.assertTrue(verdict["result"]["falsifier_triggered"])
            self.assertFalse(verdict["confirmatory"])
            run = project / ".lab/runs" / execution["attempt"]
            self.assertEqual(discovery.read_json(run / "out/result.json"), {"mean_difference": -0.5, "rows": 3})
            self.assertIn("Computed paired difference: -0.5 from 3 rows", (run / "code.log").read_text())
            self.assertIn('"artifact_used_for_verdict": false', (run / "verifier.log").read_text())
            review = discovery.read_json(first / "implementation_review.json")
            proposal = project / ".lab/proposals" / execution["proposal"]
            with (proposal / "experiment.toml").open("rb") as source:
                executed_spec = discovery.tomllib.load(source)
            self.assertEqual(executed_spec["params"], state.hypothesis["execution_parameters"])
            self.assertEqual(executed_spec["params"]["seed"], 1729)
            self.assertEqual(executed_spec["timeout_s"], state.hypothesis["execution_parameters"]["runtime_seconds"])
            self.assertEqual(executed_spec["decision"], state.hypothesis["decision"])
            self.assertEqual(review["reviewed_sources"]["code"], discovery.file_hash(proposal / "derive.py"))
            self.assertEqual(review["reviewed_sources"]["verifier"], discovery.file_hash(proposal / "verify.py"))
            self.assertEqual(review["status"], "model_review_not_trusted_verification")
            self.assertEqual(set(review["reviews"]), set(REVIEW_ROLES))
            self.assertEqual(state.max_active_reviews, 3)
            self.assertTrue(any("identical hypothesis" in reason for reason in
                                discovery.read_json(second / "round.json")["blocking_reasons"]))
            ledger = [json.loads(line) for line in (project / ".lab/ledger.jsonl").read_text().splitlines()]
            self.assertEqual(sum(row["event"] == "attempt_started" for row in ledger), 1)
            self.assertEqual(sum(row["event"] == "proposal_started" for row in ledger), 1)
            roles = [request["role"] for request in state.requests]
            for role in REVIEW_ROLES:
                self.assertEqual(roles.count(role), 1)
                self.assertLess(roles.index("adjudicator"), roles.index(role))
                self.assertLess(roles.index(role), roles.index("postmortem"))
            self.assertEqual(roles.count("postmortem"), 1)
            next_prompt = [r for r in state.requests if r["role"] == "proposer"][-1]["body"]["messages"][1]["content"][0]["text"]
            self.assertIn('"execution_status":"rejected"', next_prompt)
            self.assertIn('"gap":-0.5', next_prompt)
            self.assertIn("postmortem", next_prompt)
            for path in (project / ".discovery").rglob("*"):
                if path.is_file():
                    self.assertNotIn(b"fixture-secret-do-not-log", path.read_bytes())
            self.assertEqual(state.max_active, 3)
            self.assertFalse(state.out_of_order)
            self.assertEqual(state.errors, [])

    def test_failed_handoff_cannot_reuse_an_old_or_unrelated_completed_attempt(self):
        """An experiment ID is not an execution identity.

        The ledger deliberately contains an old positive e001 result. A failed
        new run, an unrelated same-ID run, or multiple apparent runs must never
        return that result as new tested evidence. Events from adoption are also
        old by the time the actual run starts.
        """
        for case in ("no_new_attempt", "unrelated_path", "multiple_new_attempts", "during_adoption"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                project = Path(directory)
                lab = project / ".lab"
                proposal = lab / "proposals/p-new"
                proposal.mkdir(parents=True)
                write_json(lab / "l0.lock", {"l0": "l0", "files": {}})
                destination = project / ".discovery/rounds/r-new"
                destination.mkdir(parents=True)
                (destination / "lab_question.txt").write_text("Execute the frozen numeric fixture.")
                ledger = lab / "ledger.jsonl"

                def append(*events):
                    with ledger.open("a") as stream:
                        for event in events:
                            stream.write(json.dumps(event) + "\n")

                def completed(attempt, path):
                    append({"event": "attempt_started", "attempt": attempt,
                            "experiment_id": "e001", "experiment_path": path},
                           {"event": "attempt_finished", "attempt": attempt,
                            "experiment_id": "e001", "status": "passed", "confirmatory": True,
                            "result": {"metrics": {"gap": 999}}})

                completed("old-positive", "experiments/old")
                hyp = hypothesis()
                hyp["execution_parameters"]["runtime_seconds"] = 300
                record = {"round": "r-new", "selected_hypothesis": hyp,
                          "protocol_sha256": discovery.digest(hyp), "image_derived_graphs": False}
                document = 'id = "e001"\ncode = "derive.py"\nverifier = "verify.py"\ntimeout_s = 300\n'
                tables = {
                    "claim": {key: hyp[key] for key in ("statement", "falsifier", "purpose")},
                    "params": hyp["execution_parameters"], "decision": hyp["decision"],
                    "protocol": {"round": record["round"], "hypothesis_id": hyp["id"],
                                 "sha256": record["protocol_sha256"], "spec_json": discovery.canonical(hyp)},
                }
                for name, table in tables.items():
                    document += "\n[" + name + "]\n" + "".join(
                        key + " = " + json.dumps(value) + "\n" for key, value in table.items())
                (proposal / "experiment.toml").write_text(document)
                for name in ("derive.py", "verify.py"):
                    (proposal / name).write_text("# This preflight regression must never execute numeric code.\n")
                review = {"verdict": "aligned", "protocol_mismatches": [], "correctness_risks": [],
                          "verification_gaps": [], "reviewed_sources": {
                              "code": discovery.file_hash(proposal / "derive.py"),
                              "verifier": discovery.file_hash(proposal / "verify.py")}}
                adopted_path = "experiments/discovery-r-new"
                invocations = []

                def handoff(command, timeout):
                    action = command[4]
                    invocations.append((action, timeout))
                    if action == "propose":
                        append({"event": "proposal_started", "proposal": "p-new"},
                               {"event": "proposal_finished", "proposal": "p-new", "status": "valid"})
                    elif action == "adopt":
                        shutil.copytree(proposal, project / adopted_path)
                        if case == "during_adoption":
                            completed("earlier-adoption-event", adopted_path)
                    elif action == "run":
                        if case == "unrelated_path":
                            completed("unrelated-new-event", "experiments/unrelated")
                        elif case == "multiple_new_attempts":
                            completed("ambiguous-new-one", adopted_path)
                            completed("ambiguous-new-two", adopted_path)
                        return subprocess.CompletedProcess(command, 1, "", "A preflight failure prevented the intended run.")
                    else:
                        raise AssertionError("Unexpected lab action: " + action)
                    return subprocess.CompletedProcess(command, 0, "", "")

                cfg = discovery.model_config(config(project, "http://127.0.0.1:1/v1", require_graphs=False))
                client = discovery.ModelClient(cfg, destination / "calls")
                with patch.object(discovery, "run_process", side_effect=handoff), \
                        patch.object(discovery, "review_implementation", return_value=review):
                    with self.assertRaisesRegex(discovery.ContractError, "exactly one new attempt"):
                        discovery.execute_in_lab(project, destination, record, "headless", 1, client)
                self.assertEqual([name for name, _ in invocations], ["propose", "adopt", "run"])
                self.assertEqual(dict(invocations)["propose"], 124)
                self.assertGreaterEqual(dict(invocations)["run"], 2 * 300 + 120)
                self.assertFalse((destination / "execution.json").exists())

    def test_forged_booleans_unknown_sources_and_nonfinite_json_rejected(self):
        good = hypothesis()
        discovery.validate_hypotheses({"hypotheses": [good]}, {"FNG-001"})
        for field in ("available_now", "uses_images"):
            bad = copy.deepcopy(good)
            bad[field] = "false"
            with self.assertRaises(discovery.ContractError):
                discovery.validate_hypotheses({"hypotheses": [bad]}, {"FNG-001"})
        bad = copy.deepcopy(good)
        bad["nearest_prior_ids"] = ["FNG-999"]
        with self.assertRaisesRegex(discovery.ContractError, "not retrieved"):
            discovery.validate_hypotheses({"hypotheses": [bad]}, {"FNG-001"})
        for value in ('{"result": NaN}', '{"result": Infinity}', '{"result": 1} trailing', '[]'):
            with self.subTest(value=value), self.assertRaises(discovery.ContractError):
                discovery.parse_model_json(value)

    def test_full_protocol_changes_and_claim_changes_rejected(self):
        hyp = hypothesis()
        record = {"round": "r-test", "selected_hypothesis": hyp, "protocol_sha256": discovery.digest(hyp)}
        spec = {"protocol": {"round": "r-test", "hypothesis_id": "H1", "sha256": discovery.digest(hyp),
                             "spec_json": discovery.canonical(hyp)},
                "claim": {"statement": hyp["statement"], "falsifier": hyp["falsifier"], "purpose": hyp["purpose"]},
                "params": copy.deepcopy(hyp["execution_parameters"]),
                "timeout_s": hyp["execution_parameters"]["runtime_seconds"],
                "decision": copy.deepcopy(hyp["decision"])}
        discovery.check_binding(spec, record)
        for field in ("baseline", "primary_outcome", "minimum_effect", "stopping_rule", "null_model"):
            altered = copy.deepcopy(spec)
            plan = copy.deepcopy(hyp)
            plan[field] = "Changed after seeing the experiment outcome."
            altered["protocol"]["spec_json"] = discovery.canonical(plan)
            with self.subTest(field=field), self.assertRaises(discovery.ContractError):
                discovery.check_binding(altered, record)
        altered = copy.deepcopy(spec)
        altered["claim"]["falsifier"] = "An easier falsifier chosen after failure."
        with self.assertRaises(discovery.ContractError):
            discovery.check_binding(altered, record)
        for table, key, value in (("params", "seed", 99), ("params", "extra_budget", 100),
                                   ("decision", "operator", "ge"), ("decision", "threshold", -10)):
            altered = copy.deepcopy(spec)
            altered[table][key] = value
            with self.subTest(table=table, key=key), self.assertRaises(discovery.ContractError):
                discovery.check_binding(altered, record)
        altered = copy.deepcopy(spec)
        altered["timeout_s"] += 1
        with self.assertRaisesRegex(discovery.ContractError, "compute budget"):
            discovery.check_binding(altered, record)

    def test_two_clients_share_three_endpoint_slots(self):
        state = EndpointState()
        state.release_probe = threading.Event()
        with tempfile.TemporaryDirectory() as directory, endpoint(state) as url:
            root = Path(directory)
            cfgpath = config(root, url, require_graphs=False)
            cfg = discovery.model_config(cfgpath)
            cfg["api_key_env"] = ""
            clients = [discovery.ModelClient(cfg, root / f"client-{i}") for i in range(2)]
            with ThreadPoolExecutor(max_workers=6) as executor:
                futures = [executor.submit(clients[i % 2].call, f"probe-{i}", f"Concurrency probe {i}")
                           for i in range(6)]
                try:
                    self.assertTrue(state.three_entered.wait(5), state.errors)
                    self.assertFalse(state.six_entered.wait(0.2), "Independent clients exceeded endpoint capacity")
                    self.assertEqual(state.max_active, 3)
                finally:
                    state.release_probe.set()
                self.assertTrue(all(future.result(timeout=5)["acknowledged"] for future in futures))
        self.assertEqual(len(state.requests), 6)
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])

    def test_truncated_response_is_saved_but_never_accepted(self):
        state = EndpointState()
        state.finish_reason = "length"
        with tempfile.TemporaryDirectory() as directory, endpoint(state) as url:
            root = Path(directory)
            cfg = discovery.model_config(config(root, url, require_graphs=False))
            cfg["api_key_env"] = ""
            client = discovery.ModelClient(cfg, root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "incomplete"):
                client.call("probe", "A bounded response test")
            self.assertTrue((root / "calls/probe.response.json").is_file())
            self.assertTrue((root / "calls/probe.error.json").is_file())

    def test_postmortem_cannot_cite_unrecorded_evidence(self):
        state = EndpointState()
        state.post_evidence = ["imaginary-experiment"]
        with tempfile.TemporaryDirectory() as directory, endpoint(state) as url:
            root = Path(directory)
            cfg = discovery.model_config(config(root, url, require_graphs=False))
            cfg["api_key_env"] = ""
            client = discovery.ModelClient(cfg, root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "nonexistent execution evidence"):
                discovery.interpret_execution(client, root, {"selected_hypothesis": hypothesis()},
                                              {"tested": False, "status": "blocked"})

    def test_campaign_keeps_failed_tests_and_stops_when_new_data_are_needed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = discovery.bootstrap(root / "project")
            dirs = []
            for index, action in enumerate(("algorithm_revision", "new_data")):
                dest = project / ".discovery/rounds" / f"r{index}"
                dest.mkdir(parents=True)
                write_json(dest / "round.json", {"round": f"r{index}", "status": "candidate_not_tested"})
                write_json(dest / "execution.json", {"tested": True, "status": "failed"})
                write_json(dest / "postmortem.json", {"interpretation": {"next_action": action}})
                dirs.append(dest)
            with patch.object(discovery, "run_round", side_effect=dirs) as run, contextlib.redirect_stdout(io.StringIO()):
                dest = discovery.run_campaign(project, project / "discovery.toml",
                                              project / "l0/papers/fungal_networks", "a question",
                                              project / "development_brief.md", cycles=5, max_stalled=1,
                                              execute=True)
            self.assertEqual(run.call_count, 2, "A negative scientific test should not consume the stall budget")
            result = discovery.read_json(dest / "finished.json")
            self.assertEqual(result["status"], "needs_new_data")
            self.assertEqual([r["execution_status"] for r in result["rounds"]], ["failed", "failed"])
            self.assertFalse(result["confirmation"])

    def test_bootstrap_does_not_overwrite_an_existing_brief(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            brief = project / "development_brief.md"
            brief.write_text("Existing research notes must survive.")
            with self.assertRaises(discovery.ContractError):
                discovery.bootstrap(project)
            self.assertEqual(brief.read_text(), "Existing research notes must survive.")


if __name__ == "__main__":
    unittest.main()
