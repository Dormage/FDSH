"""Observe the selected Python environment without installing or importing packages.

``execution.packages`` declares requirements. It is not an inventory or an
allowlist: an empty list does not mean that an existing scientific venv has no
third-party libraries. Both planning and lab execution use this same probe.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


class RuntimeInspectionError(ValueError):
    pass


PROBE = r'''import importlib.metadata, importlib.util, json, platform, sys
installed, warnings = {}, []
for distribution in importlib.metadata.distributions():
    try:
        name, version = distribution.metadata.get("Name"), distribution.version
        if name and version:
            installed[name] = version
    except Exception as error:
        warnings.append(type(error).__name__)
declared, missing = {}, []
for name in json.loads(sys.argv[1]):
    try:
        declared[name] = importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        missing.append(name)
modules = {}
for name in ("numpy", "scipy", "PIL", "skimage", "tifffile", "networkx"):
    try:
        modules[name] = importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        modules[name] = False
print(json.dumps({"python_version": platform.python_version(),
    "implementation": platform.python_implementation(),
    "packages": dict(sorted(installed.items())), "declared_versions": declared,
    "missing_packages": missing, "available_modules": modules,
    "inventory_complete": not warnings, "inventory_warnings": warnings,
    "observation": "distribution metadata and module discovery; no import or numerical test"}))
'''


def inspect_runtime(project, execution=None, *, timeout=30):
    """Return measured capabilities of the interpreter which will run the code.

    Missing declared distributions are facts in the returned manifest. The
    caller decides whether execution or only planning was requested.
    """
    execution = {} if execution is None else execution
    if not isinstance(execution, dict):
        raise RuntimeInspectionError("[execution] must be a table")
    requested = execution.get("python", sys.executable)
    packages = execution.get("packages", [])
    if not isinstance(requested, str) or not requested.strip():
        raise RuntimeInspectionError("[execution].python must name an existing Python executable")
    if (not isinstance(packages, list)
            or any(not isinstance(name, str) or not name.strip() for name in packages)):
        raise RuntimeInspectionError("[execution].packages must be a list of distribution names")
    packages = list(dict.fromkeys(packages))
    path = Path(requested).expanduser()
    if path.is_absolute():
        executable = str(path)
    elif os.sep in requested:
        executable = str((Path(project).resolve() / path).absolute())
    else:
        executable = shutil.which(requested) or requested
    if not Path(executable).is_file() or not os.access(executable, os.X_OK):
        raise RuntimeInspectionError(f"execution interpreter does not exist or is not executable: {requested}")
    try:
        result = subprocess.run([executable, "-c", PROBE, json.dumps(packages)],
                                capture_output=True, text=True, timeout=timeout)
        info = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        raise RuntimeInspectionError(f"cannot inspect execution interpreter {requested}: {exc}") from exc
    if (not isinstance(info, dict) or not isinstance(info.get("packages"), dict)
            or not isinstance(info.get("missing_packages"), list)):
        raise RuntimeInspectionError(f"cannot inspect execution interpreter {requested}")
    try:
        executable_sha256 = hashlib.sha256(Path(executable).read_bytes()).hexdigest()
    except OSError as exc:
        raise RuntimeInspectionError(f"cannot hash execution interpreter {requested}: {exc}") from exc
    return {"python": executable, "executable": executable,
            "executable_sha256": executable_sha256, "declared_packages": packages,
            **info, "missing": info["missing_packages"]}


def runtime_compatible(frozen, observed):
    """Compare measured commitments, without inventing an old empty inventory.

    Prior manifests inspected only declared requirements. Discovering other
    installed packages now must not strand their saved implementation. Modern
    manifests retain observed versions, but adding a distribution does not
    invalidate a pre-execution checkpoint. The resumed run records its newly
    observed environment; this check never authorizes replaying a numerical trial.
    """
    if frozen is None or observed is None:
        return frozen is observed
    if not isinstance(frozen, dict) or not isinstance(observed, dict):
        return False
    for key in ("python", "python_version", "declared_packages", "missing_packages",
                "executable_sha256", "implementation"):
        if key in frozen and frozen[key] != observed.get(key):
            return False
    frozen_packages = frozen.get("packages", {})
    if "inventory_complete" in frozen:
        current_packages = observed.get("packages", {})
        current_modules = observed.get("available_modules", {})
        return (all(current_packages.get(name) == version for name, version in frozen_packages.items())
                and all(not available or current_modules.get(name)
                        for name, available in frozen.get("available_modules", {}).items())
                and (not frozen["inventory_complete"] or observed.get("inventory_complete") is True))
    declared = observed.get("declared_versions", observed.get("packages", {}))
    return all(declared.get(name) == version for name, version in frozen_packages.items())
