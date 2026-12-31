"""Exercise the launcher with a fake Lima transport and a disposable Git checkout."""

import json
import os
import shutil
import subprocess
from pathlib import Path


def test_macos_launcher(tmp_path):
    launcher = tmp_path / "contrib/decoyrun-macos"
    launcher.parent.mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "contrib" / launcher.name, launcher)
    engine = tmp_path / "src/decoyrun"
    engine.mkdir(parents=True)
    (engine / "__init__.py").touch()
    (engine / "__main__.py").write_text(
        "import json, os, sys\nassert not os.listdir()\nprint(json.dumps(sys.argv[1:]))\nsys.exit(3)\n"
    )
    commands = [
        ["init", "-q"],
        ["add", "src"],
        ["-c", "user.name=test", "-c", "user.email=t@example.org", "commit", "--no-gpg-sign", "-qm", "fixture"],
    ]
    for args in commands:
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    lima = tmp_path / "limactl"
    lima.write_text('#!/bin/bash\n[[ "$1 $2 $3" == "shell --workdir=/tmp decoyrun" ]] || exit 9\nshift 3\nexec "$@"\n')
    lima.chmod(0o755)
    env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}")
    args = ["--format", "json", "--", "echo", "two words", "$(echo hello)", "--write"]
    result = subprocess.run([launcher, *args], check=False, env=env, capture_output=True, text=True)
    assert result.returncode == 3, result.stderr
    assert json.loads(result.stdout) == args
    for option in ("--write", "--ro=/", "--output", "--keep-trace"):
        assert subprocess.run([launcher, option, "demo"], check=False, env=env, capture_output=True).returncode == 2
