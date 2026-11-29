"""Check literal briefs and workspace paths through the bare shell command names."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BRIEF = '---\n核对/路径/"原文" & $HOME `echo` 100% (a;b)'
FAKE_WORKER = """
def run_worker(agent_id, agent, model, level, task, workspace):
    ids = {"worker": "949e891a-8eab-4564-bd23-ec2eb01a7939", "browser": "2971440c-e10f-4074-9816-a7cdd4a5c098"}
    return {"status": "success", "summary": task["brief"], "workspace": str(workspace),
            "conversation_id": ids.get(task.get("role"))}
"""


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.skill = Path(temp.name).resolve() / "skill with spaces"
        shutil.copytree(ROOT / "bin", self.skill / "bin")
        scripts = self.skill / "scripts"
        scripts.mkdir()
        for name in ("launch.sh", "launch.ps1", "flow.py"):
            shutil.copy2(ROOT / "scripts" / name, scripts / name)
        (scripts / "workers.py").write_text(FAKE_WORKER, encoding="utf-8")
        shutil.copy2(ROOT / "config.json", self.skill)
        self.project = self.skill / "中文 project"
        self.project.mkdir()
        self.env = dict(os.environ, STEAM_PYTHON=sys.executable, STEAM_STATE_DIR=str(self.skill / "state"))

    def check_receipt(self, command):
        result = subprocess.run(command, cwd=self.skill, env=self.env, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, (result.stderr, result.stdout))
        report, consultant, browser = (json.loads(line) for line in result.stdout.splitlines())
        self.assertEqual(report["summary"], BRIEF)
        self.assertEqual(Path(report["workspace"]), self.project)
        self.assertEqual(report["route"], "implementation")
        self.assertEqual((report["model"], report["level"]), ("gpt-6.2-sol", "medium"))
        self.assertEqual((consultant["route"], consultant["summary"]), ("alternatives", "--咨询"))
        self.assertEqual((browser["route"], browser["summary"]), ("browser", "---\n核对"))
        self.assertEqual(Path(browser["workspace"]), self.project)

    def test_bash_bare_command(self):
        if os.name == "nt":
            bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"
            if not bash.is_file():
                self.skipTest("Git Bash is unavailable")
        else:
            bash = shutil.which("bash")
            if not bash:
                self.skipTest("Bash is unavailable")
        script = self.skill / "launch-test.sh"
        script.write_bytes(('set -e\nexport PATH="$PWD/bin:$PATH"\n'
                            f'codex-worker --model gpt-6.2-sol --level medium "$PWD/中文 project" \'{BRIEF}\'\n'
                            'agy-ask "$PWD/中文 project" \'--咨询\'\n'
                            'cd "中文 project"\ncodex-browser \'---\n核对\'\n').encode("utf-8"))
        self.check_receipt([str(bash), script.name])

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_windows_powershell_bare_command(self):
        script = self.skill / "launch-test.ps1"
        script.write_text(('$env:PATH = (Join-Path $PWD bin) + ";" + $env:PATH\n'
                           f'codex-worker --model gpt-6.2-sol --level medium (Join-Path $PWD "中文 project") \'{BRIEF}\'\n'
                           'agy-ask (Join-Path $PWD "中文 project") \'--咨询\'\n'
                           'Set-Location "中文 project"\ncodex-browser \'---\n核对\'\n'
                           'exit $LASTEXITCODE'), encoding="utf-8-sig", newline="\n")
        self.check_receipt(["powershell.exe", "-NoProfile", "-NonInteractive", "-File", script.name])
