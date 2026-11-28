"""Read-only setup checks before a discovery round spends inference time.

The discovery runner validates packet bytes and model-output contracts. This
module checks the local execution prerequisites using the existing lab CLI, so
it cannot mistake a bootstrap configuration for an initialized study.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib


ROOT = Path(__file__).resolve().parent


class PreflightError(ValueError):
    pass


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PreflightError(f"cannot read setup record {path}: {exc}") from exc


def _lab(project, *arguments):
    command = [sys.executable, str(ROOT / "lab"), "--project", str(project), *arguments]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PreflightError(f"offline lab {' '.join(arguments)} check failed: {exc}") from exc
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip())[-6000:]
        raise PreflightError(f"lab {' '.join(arguments)} failed before inference: {detail}")
    return result.stdout.strip()


def _runtime(project, document):
    configured = document.get("execution") or {}
    requested = configured.get("python", sys.executable)
    packages = configured.get("packages", [])
    if not isinstance(requested, str) or not requested.strip():
        raise PreflightError("[execution].python must name an existing Python executable")
    if not isinstance(packages, list) or any(not isinstance(name, str) for name in packages):
        raise PreflightError("[execution].packages must be a list of distribution names")
    path = Path(requested).expanduser()
    if path.is_absolute():
        executable = str(path)
    elif os.sep in requested:
        executable = str((project / path).absolute())
    else:
        executable = shutil.which(requested) or requested
    if not Path(executable).is_file() or not os.access(executable, os.X_OK):
        raise PreflightError(f"execution interpreter does not exist or is not executable: {requested}")
    probe = '''import importlib.metadata, json, platform
versions, missing = {}, []
for name in json.loads(__import__("sys").argv[1]):
    try:
        versions[name] = importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        missing.append(name)
print(json.dumps({"python_version": platform.python_version(),
                  "packages": versions, "missing_packages": missing}))
'''
    try:
        result = subprocess.run([executable, "-c", probe, json.dumps(packages)],
                                capture_output=True, text=True, timeout=15)
        info = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        raise PreflightError(f"cannot inspect execution interpreter {requested}: {exc}") from exc
    if not isinstance(info, dict):
        raise PreflightError(f"cannot inspect execution interpreter {requested}")
    return {"python": executable, "declared_packages": list(dict.fromkeys(packages)), **info}


def _claims(project, document, lock):
    profile = document.get("profile") or {}
    path = project / ".lab" / "known_claims.jsonl"
    try:
        claims = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                  if line.strip()] if path.exists() else []
    except (OSError, json.JSONDecodeError) as exc:
        raise PreflightError(f"cannot read imported claims: {exc}") from exc
    if any(not isinstance(claim, dict) or not claim.get("id") for claim in claims):
        raise PreflightError("imported claims must be objects with claim IDs")
    summary = {"imported_count": len(claims), "unmapped_source_ids": []}
    if profile.get("prior") != "corpus":
        return summary
    if not claims:
        raise PreflightError(
            "the corpus was copied but no prior-art claims were imported; run lab --project "
            f"{project} claims add --file <L0-corpus>/curated_claims.json, then claims verify")
    if lock:
        l0 = (project / lock["l0"]).resolve()
        manifest = l0 / str(profile.get("corpus", "")) / "sources.json"
        if manifest.is_file():
            sources = _read_json(manifest)
            if not isinstance(sources, list) or any(not isinstance(source, dict) for source in sources):
                raise PreflightError("corpus sources.json must be a source-record array")
            for source in sources:
                mapped = any(
                    isinstance(claim.get("source"), dict)
                    and (claim["source"].get("id") == source.get("id")
                         or (source.get("doi") and claim["source"].get("doi") == source["doi"]))
                    for claim in claims)
                if not mapped:
                    summary["unmapped_source_ids"].append(source.get("id", "<missing id>"))
            if summary["unmapped_source_ids"]:
                raise PreflightError(
                    "corpus sources have no imported claim mapping: "
                    + ", ".join(summary["unmapped_source_ids"])
                    + "; import the supplied curated_claims.json and run claims verify")
    return summary


def _packet_summary(packet_path, warnings):
    if packet_path is None:
        return None
    packet = _read_json(packet_path)
    if not isinstance(packet, dict) or not isinstance(packet.get("samples"), list):
        raise PreflightError("packet.json must contain a samples array")
    samples = []
    for sample in packet["samples"]:
        if not isinstance(sample, dict):
            raise PreflightError("packet samples must be objects")
        sid = str(sample.get("sample_id", "<unnamed>"))
        sources = sample.get("sources") or {}
        graph = sample.get("graph_source") or {}
        missing = [kind for kind in ("raw", "mask", "overlay") if kind not in sources]
        binding = sample.get("graph_binding", "unavailable")
        if missing:
            warnings.append(f"packet sample {sid} lacks image layers: {', '.join(missing)}; "
                            "raw/mask QC or synthetic work may still be possible, "
                            "but the sample does not establish final-graph correspondence")
        if binding != "renderer_receipt_matches" or not graph.get("l0_path"):
            warnings.append(f"packet sample {sid} has graph_binding={binding} "
                            f"and l0_graph_path={graph.get('l0_path')!r}; "
                            "real-graph conclusions need the appropriate registered evidence")
        samples.append({"sample_id": sid, "layers": sorted(sources),
                        "graph_binding": binding, "l0_graph_path": graph.get("l0_path")})
    return {"path": str(Path(packet_path).resolve()), "samples": samples,
            "scope": "metadata_summary; runner validates image bytes separately"}


def check(project, config, packet_path=None, execute=False):
    """Return a setup summary without inference, installation or input mutation.

    Planning can proceed without a frozen study or execution dependencies. Those
    conditions are explicit warnings in planning mode and blockers with execute.
    Missing image/graph evidence is candidate-dependent, so this helper reports
    it rather than globally banning synthetic tests or measurement audits.
    """
    project = Path(project).resolve()
    if not project.is_dir():
        raise PreflightError(f"study project does not exist: {project}")
    warnings = []
    env_name = config.get("api_key_env", "")
    if env_name and not os.environ.get(env_name):
        raise PreflightError(f"configured API-key environment variable is empty: {env_name}")
    try:
        with (project / "problem.toml").open("rb") as handle:
            document = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        if execute:
            raise PreflightError(f"cannot read problem.toml before execution: {exc}") from exc
        warnings.append(f"problem.toml is unavailable or invalid: {exc}")
        document = {}
    lock_path = project / ".lab" / "l0.lock"
    lock = _read_json(lock_path) if lock_path.exists() else None
    if lock is not None and (not isinstance(lock, dict) or not isinstance(lock.get("l0"), str)
                             or not isinstance(lock.get("files"), dict)):
        raise PreflightError("invalid L0 lock; inspect the existing study before proceeding")
    if lock is None:
        message = ("study is not initialized: run lab --project " + str(project)
                   + " init --l0 l0 after preparing inputs, import claims, then lab check")
        if execute:
            raise PreflightError(message)
        warnings.append(message)
    checks = {"l0_initialized": lock is not None, "lab_check": False,
              "claims_verified": False, "api_key_env_configured": bool(env_name)}
    requested_dsh = os.environ.get("DSH_BIN") or "dsh"
    dsh = requested_dsh if os.sep in requested_dsh else shutil.which(requested_dsh)
    if not dsh or not Path(dsh).is_file() or not os.access(dsh, os.X_OK):
        dsh = None
    if execute:
        if not dsh:
            raise PreflightError(f"coding agent is missing or not executable: {requested_dsh}; "
                                 "set DSH_BIN or put dsh on PATH before --execute")
        _lab(project, "check")
        checks["lab_check"] = True
    runtime = None
    try:
        runtime = _runtime(project, document)
        if runtime["missing_packages"]:
            raise PreflightError("execution environment lacks declared distributions: "
                                 + ", ".join(runtime["missing_packages"]))
    except PreflightError as exc:
        if execute:
            raise
        warnings.append(str(exc))
    claims = None
    try:
        claims = _claims(project, document, lock)
    except PreflightError as exc:
        if execute:
            raise
        warnings.append(str(exc))
    if execute and claims and claims["imported_count"]:
        _lab(project, "claims", "verify")
        checks["claims_verified"] = True
    linked = []
    if lock:
        l0 = (project / lock["l0"]).resolve()
        for relative in lock["files"]:
            path = l0 / relative
            if path.is_file() and path.stat().st_nlink > 1:
                linked.append(relative)
        if linked:
            warnings.append(f"{len(linked)} frozen L0 files have multiple hard links; "
                            "writes through any linked name change the same input. "
                            "Hash checks detect changes but do not make originals read-only.")
    packet = _packet_summary(packet_path, warnings)
    if config.get("image_derived_graphs") and packet is None:
        warnings.append("no image packet supplied for image-derived graphs; "
                        "synthetic algorithm work may proceed, but this is not visual validation")
    return {"ready": True, "mode": "execute" if execute else "planning",
            "project": str(project), "checks": checks, "warnings": warnings,
            "execution": runtime, "dsh": dsh, "claims": claims,
            "packet": packet, "hardlinked_l0_files": len(linked),
            "scope": "offline setup checks; no endpoint request or scientific verdict"}
