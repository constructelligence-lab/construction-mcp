"""Protections that are easy to lose in a later change."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_tools import Folder

from construction_mcp import __version__, connect, files, kit

ROOT = Path(__file__).resolve().parent.parent
SOURCE = re.compile(r"git\+https://github\.com/constructelligence-lab/construction-mcp(@[\w.]+)?")


class Pins(unittest.TestCase):
    def test_every_install_command_names_this_release(self):
        texts = [ROOT / "README.md", ROOT / "plugins/construction/.mcp.json", ROOT / "plugins/construction-max/.mcp.json"]
        for text in [p.read_text(encoding="utf-8") for p in texts] + [connect.SOURCE]:
            found = SOURCE.findall(text)
            self.assertTrue(found)
            self.assertEqual(set(found), {f"@v{__version__}"})


class Http(unittest.TestCase):
    def test_a_company_kit_is_not_served_without_a_token(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("CONSTRUCTION_MCP")}
        run = subprocess.run([sys.executable, str(ROOT / "server.py"), "--http", "--port", "0", "--company", str(ROOT / "company-kit-example")],
                             capture_output=True, text=True, timeout=30, env=env)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("--token", run.stderr)


class Kit(Folder):
    def test_a_project_folder_inside_the_kit_is_refused(self):
        with tempfile.TemporaryDirectory() as base:
            job = Path(base) / "job"
            job.mkdir()
            files.configure([str(job)])
            with self.assertRaises(ValueError):
                kit.load(base, "offline")


if __name__ == "__main__":
    unittest.main()
