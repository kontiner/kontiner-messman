import subprocess
import unittest
from unittest.mock import patch, call

import disk_guard as guard


class GuardTests(unittest.TestCase):
    def simulate(self, readings, apply=True, failure=False):
        with (patch.dict(guard.os.environ, {"KONTINER_DATA_DIRS": ""}, clear=True),
              patch("sys.argv", ["guard"] + (["--apply"] if apply else [])),
              patch.object(guard, "usage", side_effect=readings),
              patch.object(guard, "steps", return_value=[("/", ["one"]), ("/", ["two"])]),
              patch("shutil.which", return_value=True),
              patch.object(guard, "run", return_value="") as run):
            if failure:
                run.side_effect = [subprocess.CalledProcessError(1, "one"), ""]
            return guard.main(), run.call_args_list

    def test_below_trigger(self):
        self.assertEqual(self.simulate([84]), (0, []))

    def test_stop_at_target(self):
        self.assertEqual(self.simulate([85, 75]), (0, [call(["one"])]))

    def test_preview(self):
        self.assertEqual(self.simulate([95], apply=False), (0, []))

    def test_continue_after_error(self):
        self.assertEqual(self.simulate([90, 80, 70], failure=True),
                         (1, [call(["one"]), call(["two"])]))

    def test_docker_scope(self):
        with (patch("os.path.exists", return_value=True),
              patch("shutil.which", return_value=True),
              patch.object(guard, "run", return_value="/")):
            commands = [cmd[2:] for _, cmd in guard.steps(False) if cmd[0] == "docker"]
            self.assertEqual(commands, [[kind, "prune", "--force", "--filter", "until=168h"]
                                        for kind in ("builder", "image")])


class WorkerTests(unittest.TestCase):
    def test_worker_scan(self):
        import tempfile
        import json
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, extra in (("unused", {}), ("mounted", {}), ("locked", {}),
                                ("new", {"unprepared": True}), ("moving", {"pendingMove": "m"})):
                volume = root / "volumes" / name
                (volume / "data").mkdir(parents=True)
                (volume / "volume.json").write_text(json.dumps({"name": name, **extra}))
            (root / "volumes/locked/writer.lock").touch()
            bundle = root / "instances/box/bundle"
            bundle.mkdir(parents=True)
            config = bundle / "config.json"
            source = str(root / "volumes/mounted/data")
            config.write_text(json.dumps({"mounts": [{"source": source}]}))
            with patch("builtins.print") as output:
                guard.scan_worker(root)
                for name, state in (("unused", "possibly unused (no local reference)"),
                                    ("mounted", "instance mount"), ("locked", "writer reserved"),
                                    ("moving", "pending move"), ("new", "pre-created")):
                    output.assert_any_call(f"  '{name}': {state}")
                config.write_text("{")
                output.reset_mock()
                guard.scan_worker(root)
                output.assert_any_call("  'unused': unknown (incomplete instance scan)")


class LogTests(unittest.TestCase):
    def test_retention_below_threshold(self):
        import os
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"KONTINER_DATA_DIRS": directory}, clear=True
        ), patch.object(guard, "usage", return_value=20), patch("time.time", return_value=10 * 86400):
            root = Path(directory) / "instances"
            logs = root / "active/logs"
            logs.mkdir(parents=True)
            (logs.parent / "instance.json").touch()
            old = root / "removed/logs/console.log"
            old.parent.mkdir(parents=True)
            expired = logs / "console.log.2"
            protected = [logs / "console.log", logs / "console.log.bak"]
            for file in [old, expired, *protected]:
                file.touch()
                os.utime(file, (1, 1))
            recent = logs / "console.log.1"
            recent.touch()
            os.utime(recent, (3 * 86400, 3 * 86400))
            link = logs / "console.log.3"
            link.symlink_to(protected[0])
            with patch("sys.argv", ["guard"]):
                self.assertEqual(guard.main(), 0)
            self.assertTrue(expired.exists() and old.exists())
            with patch("sys.argv", ["guard", "--apply"]):
                self.assertEqual(guard.main(), 0)
            self.assertFalse(expired.exists() or old.exists())
            self.assertTrue(all(f.exists() for f in [recent, link, *protected]))
