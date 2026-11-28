#!/usr/bin/env python3
"""Stand in for dsh: write the three files a proposer would write.

The suite needs an agent that is exactly as fast, as deterministic and as wrong as
a test requires, so this script is one switch per behaviour rather than one script
per test:

  FAKE_MODE      valid | unknown | abstain | derive | derive_bad | derive_self | review | extract
  FAKE_NEAREST   cite this prior-art id instead of the first one in the prompt
  FAKE_EVIDENCE  name this file as the claim's evidence (default t.csv)
  FAKE_SCOPE     rows | whole, the claim's scope (default rows)
  FAKE_DEP       the experiment a derivation depends on
  FAKE_ID        the experiment id the proposal claims for itself
  FAKE_PASS      0 makes the verifier fail the claim
  FAKE_EVAL      full | holdout, overriding what the verifier says it tested
  FAKE_BROKEN    derive (crash the code), verify_exit, verify_json
  FAKE_SLEEP     seconds to sleep before writing, for the lock test
  FAKE_CWD_LOG   write the cwd and whether a view folder was visible
  FAKE_PROMPT_LOG append a JSON receipt of prompt transport (never prompt content)
  FAKE_DUMP_LOG  append a line when the profile is queried
  FAKE_EMPTY_ONCE marker path: the first call writes no proposal files
  FAKE_EXTRACT_PAYLOAD JSON file copied to claims.json in extract mode
  FAKE_VIEW_PROBE relative file to hash in the prompt-transport receipt

The verifier counts the held-out rows it is actually given instead of inventing a
number: the harness checks that count against the split, so a fake that guessed
would be testing the fake.
"""
import json
import hashlib
import os
import re
import sys
import time

args = sys.argv[1:]
if "--dump-config" in args:
    if os.environ.get("FAKE_DUMP_LOG"):
        with open(os.environ["FAKE_DUMP_LOG"], "a") as handle:
            handle.write("profile queried\n")
    print("tools: []")          # no web search, so novelty stays unsupported
    sys.exit(0)
stdin = sys.stdin.buffer.read() if args and args[-1] == "-" else b""
prompt = stdin.decode("utf-8") if args and args[-1] == "-" else args[-1]
if os.environ.get("FAKE_PROMPT_LOG"):
    encoded = prompt.encode("utf-8")
    record = {"argv_bytes": [len(value.encode("utf-8")) for value in args],
              "stdin_bytes": len(stdin), "prompt_bytes": len(encoded),
              "prompt_sha256": hashlib.sha256(encoded).hexdigest(),
              "stdin_marker": bool(args and args[-1] == "-")}
    probe = os.environ.get("FAKE_VIEW_PROBE")
    if probe:
        with open(probe, "rb") as source:
            content = source.read()
        record["view_probe"] = {"path": probe, "bytes": len(content),
                                "sha256": hashlib.sha256(content).hexdigest()}
    with open(os.environ["FAKE_PROMPT_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
if os.environ.get("FAKE_EMPTY_ONCE"):
    marker = os.environ["FAKE_EMPTY_ONCE"]
    if not os.path.exists(marker):
        with open(marker, "w") as handle:
            handle.write("first call completed without files\n")
        print("The fixture returned only a plan.")
        sys.exit(0)
mode = os.environ.get("FAKE_MODE", "valid")

if mode == "review":
    print(json.dumps({"verdict": "contribution", "reason": "The controlled fixture identifies a discriminating test."}))
    sys.exit(0)
if mode == "extract":
    with open(os.environ["FAKE_EXTRACT_PAYLOAD"], encoding="utf-8") as source:
        payload = json.load(source)
    with open("claims.json", "w", encoding="utf-8") as target:
        json.dump(payload, target)
    print("Wrote the supplied extraction fixture.")
    sys.exit(0)

if os.environ.get("FAKE_SLEEP"):
    time.sleep(float(os.environ["FAKE_SLEEP"]))

log = os.environ.get("FAKE_CWD_LOG")
if log:
    view = "view/t.csv"
    with open(log, "w") as fh:
        fh.write(os.getcwd() + "\n" + ("yes" if os.path.exists(view) else "no") + "\n")
        fh.write(str(len(open(view).read().splitlines()) - 1) if os.path.exists(view) else "-")

VERIFY = (
    "import sys\n"
    "sys.exit('deliberately noisy verifier')\n"
    if os.environ.get("FAKE_BROKEN") == "verify_exit" else
    "print('this is not json')\n"
    if os.environ.get("FAKE_BROKEN") == "verify_json" else
    "import json, os, sys\n"
    "payload = json.load(sys.stdin)\n"
    "n = 0\n"
    "for base, _dirs, files in os.walk(payload.get('holdout') or ''):\n"
    "    for name in files:\n"
    "        n += max(len(open(os.path.join(base, name)).read().splitlines()) - 1, 0)\n"
    "ok = os.environ.get('FAKE_PASS', '1') != '0'\n"
    "ev = os.environ.get('FAKE_EVAL') or ('holdout' if n else 'full')\n"
    "json.dump({'passed': ok, 'falsifier_triggered': not ok, 'evaluated_on': ev,\n"
    "           'holdout_n': n,\n"
    "           'metrics': {'gap': 1.0 if ok else -0.5, 'decisive': 'stub=1'},\n"
    "           'diagnostics': {}, 'conclusion': 'stub verifier'}, sys.stdout)\n"
)

BASE_DERIVE = (
    ("raise SystemExit('deliberately broken derive')\n"
     if os.environ.get("FAKE_BROKEN") == "derive" else "") +
    "import json, os\n"
    "rows = open(os.path.join(os.environ['L0'], 't.csv')).read().splitlines()[1:]\n"
    "v = [float(r.split(',')[1]) for r in rows]\n"
    "json.dump({'n': len(v), 'mean': sum(v) / max(len(v), 1)},\n"
    "          open(os.path.join(os.environ['OUT'], 'r.json'), 'w'))\n"
)

DERIVED_DERIVE = (
    "import json, os\n"
    "parent = json.load(open(os.path.join(os.environ['IN'], 'r.json')))\n"
    "json.dump({'parent_mean': parent['mean'], 'positive': parent['mean'] > 0},\n"
    "          open(os.path.join(os.environ['OUT'], 'r2.json'), 'w'))\n"
)


def write(experiment_toml, derive, verify=VERIFY, note="wrote three files"):
    with open("experiment.toml", "w") as fh:
        fh.write(experiment_toml)
    with open("derive.py", "w") as fh:
        fh.write(derive)
    with open("verify.py", "w") as fh:
        fh.write(verify)
    print(note)


if mode == "abstain":
    write(
        'id = "e001"\ntitle = "nothing left"\nplan = "stop"\ncode = "derive.py"\n'
        'verifier = "verify.py"\nproduces = "r.json"\np_confirm = 0.5\n\n'
        '[claim]\nabstain = true\n'
        'reason = "every claim I can see is already in the record"\n',
        "", "", "abstained")
    sys.exit(0)

if mode in ("derive", "derive_bad", "derive_self"):
    # A proposal that builds on an artifact. The variants name a dependency the
    # project cannot satisfy: one that does not exist, one that is itself, one that
    # has not passed (FAKE_DEP plus a FAKE_ID that is not the dependency).
    dep = os.environ.get("FAKE_DEP") or {
        "derive": "e001", "derive_bad": "e999", "derive_self": "e002"}[mode]
    exp_id = os.environ.get("FAKE_ID") or "e002"
    write(
        f"""id = "{exp_id}"
title = "parent mean signature"
plan = "Read the parent artifact and assert a relation about its mean."
code = "derive.py"
verifier = "verify.py"
produces = "r2.json"
timeout_s = 60
p_confirm = 0.6
depends_on = ["{dep}"]

[claim]
statement = "The mean recorded by the parent experiment is greater than zero."
falsifier = "The parent artifact records a mean at or below zero."
check = "statistical"
against = "null"
scope = "rows"
predicate = "parent mean is positive"
object = "the parent artifact"
evidence = ["t.csv"]

[prior]
nearest = []

[novelty]
queries = []
""", DERIVED_DERIVE, note="wrote a derivation")
    sys.exit(0)

ids = re.findall(r"kc-\d{4}", prompt)
evidence = os.environ.get("FAKE_EVIDENCE", "t.csv")
scope = os.environ.get("FAKE_SCOPE", "rows")
nearest = []
if os.environ.get("FAKE_NEAREST"):
    nearest = [os.environ["FAKE_NEAREST"]]
elif mode == "valid" and ids:
    nearest = [ids[0]]
elif mode == "unknown":
    nearest = ["kc-9999"]

write(
    f"""id = "e001"
title = "degree against citations"
plan = "Compare high-degree rows with a label permutation and recompute on held-out rows."
code = "derive.py"
verifier = "verify.py"
produces = "r.json"
timeout_s = 60
p_confirm = 0.6

[claim]
statement = "Rows above the median degree carry a larger citation mean than permuted labels produce."
falsifier = "The observed gap falls inside the permutation distribution on the held-out rows."
check = "statistical"
against = "null"
scope = "{scope}"
predicate = "degree and citations co-vary beyond a label permutation"
object = "the network table"
evidence = ["{evidence}"]

[prior]
nearest = {json.dumps(nearest)}
difference = "The cited work reports correlations in four bibliometric fields without a permutation null; this states a null and a held-out recomputation."

[novelty]
queries = []
sources = []
""", BASE_DERIVE)
