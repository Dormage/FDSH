"""The per-project lock.

Two loops in one project do not corrupt the ledger — a line append is atomic — but
they interleave proposals, race for the next id, and adopt each other's work. The
record that comes out is not wrong in any single line and not explicable as a whole,
which is the worst kind. The lock turns that into a refusal with a message.

The tests use the real `flock` through the module directly, because the thing being
tested is the operating system's behaviour under a second process, and a mock would
test the mock.
"""

import json
import os
import select
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"


class TestProjectLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp, prior="none", corpus="")
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True, env=None):
        e = dict(os.environ)
        e["DSH_BIN"] = str(self.bin)
        e.update(env or {})
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root), env=e)
        lab.configure_project(self.root)
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def test_a_second_propose_in_a_busy_project_is_refused(self):
        lab.configure_project(self.root)
        with lab.project_lock():
            proc = self.run_lab("propose", "--problem", "does v grow with n", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("another lab process", proc.stderr)
        self.assertIn(f"pid {os.getpid()}", proc.stderr)

    def test_a_second_run_in_a_busy_project_is_refused(self):
        prop = self.run_lab("propose", "--problem", "does v grow with n").stdout
        self.run_lab("adopt", prop.split()[0], "--name", "base")
        lab.configure_project(self.root)
        with lab.project_lock():
            proc = self.run_lab("run", "experiments/base", ok=False)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("another lab process", proc.stderr)

    def test_the_lock_is_released_when_the_process_exits(self):
        self.run_lab("propose", "--problem", "does v grow with n")
        # A second, sequential propose finds the lock free: the first process's
        # flock died with it.
        proc = self.run_lab("propose", "--problem", "does v grow with n", ok=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_a_crashed_holder_releases_the_lock_without_deleting_its_file(self):
        script = (
            "import runpy, sys, time\n"
            "from pathlib import Path\n"
            "namespace = runpy.run_path(sys.argv[1])\n"
            "namespace['configure_project'](Path(sys.argv[2]))\n"
            "with namespace['project_lock']():\n"
            "    print('locked', flush=True)\n"
            "    time.sleep(60)\n"
        )
        process = subprocess.Popen([sys.executable, "-c", script, str(LAB), str(self.root)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        path = self.root / ".lab" / "busy.lock"
        try:
            self.assertTrue(select.select([process.stdout], [], [], 5)[0], "holder did not start")
            self.assertEqual(process.stdout.readline().strip(), "locked")
            inode = path.stat().st_ino
            process.kill()
            process.communicate(timeout=5)
            self.assertTrue(path.exists())
            self.assertIn(f"pid {process.pid}", path.read_text())
            with lab.project_lock():
                self.assertEqual(path.stat().st_ino, inode)
                self.assertIn(f"pid {os.getpid()}", path.read_text())
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

    def test_stale_pid_text_cannot_override_a_live_kernel_lock(self):
        with lab.project_lock():
            (self.root / ".lab" / "busy.lock").write_text("pid 2147483647 since unknown\n")
            process = self.run_lab("propose", "--problem", "does v grow with n", ok=False)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("another lab process", process.stderr)
        self.assertIn("Do not delete a locked file", process.stderr)

    def test_nesting_the_lock_once_is_not_a_deadlock(self):
        # The loop holds the lock and calls the runner, which also takes it. A naive
        # flock on a second descriptor inside one process would block or fail here.
        lab.configure_project(self.root)
        with lab.project_lock():
            with lab.project_lock():
                pass
        with lab.project_lock():
            pass
