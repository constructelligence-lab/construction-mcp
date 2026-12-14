import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

from construction_mcp import connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Connect(unittest.TestCase):
    def run_it(self, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "server.py"), *args], capture_output=True, text=True, timeout=60)

    def test_every_app_gets_the_full_path_and_the_folder(self):
        with tempfile.TemporaryDirectory() as parent:
            folder = os.path.join(parent, "Job 12")
            os.mkdir(folder)
            done = self.run_it("--connect", "--folder", folder)
            self.assertEqual(done.returncode, 0, done.stderr)
            for name in connect.APPS.values():
                self.assertIn("== " + name, done.stdout)
            self.assertIn("claude mcp add --transport stdio construction --", done.stdout)
            self.assertEqual(os.listdir(folder), [])

    def test_the_json_is_valid_and_starts_the_server(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            connect.show("cursor", [], "offline", "")
        text = out.getvalue()
        entry = json.loads(text[text.index("{"):text.rindex("}") + 1])["mcpServers"]["construction"]
        hello = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n"
        done = subprocess.run([entry["command"], *entry["args"]], input=hello, capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(done.stdout)["result"], {})

    def test_a_wrong_app_or_folder_is_said(self):
        self.assertEqual(self.run_it("--connect", "word").returncode, 2)
        self.assertEqual(self.run_it("--connect", "cursor", "--folder", os.path.expanduser("~")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
