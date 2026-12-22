# SPDX-License-Identifier: Apache-2.0
"""Check postcondition transport and its negative controls with AnTT."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    command = [os.environ.get("ANTT", "antt"), "check", "--no-cache", "--no-advice",
               "--step-limit", "10000000", "-j", "1"]
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        project = json.loads((HERE / "antt-project.json").read_text())
        project["mounts"] = {k: str((HERE / v).resolve()) for k, v in project["mounts"].items()}
        (work / "antt-project.json").write_text(json.dumps(project))
        src = work / "src/Lib.antt"
        src.parent.mkdir()
        source = (HERE / "src/Lib.antt").read_text()
        src.write_text(source)
        result = subprocess.run([*command, src], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode or "9 declaration(s) admitted, 0 rejected, 0 with holes" not in result.stdout:
            raise ValueError(result.stdout[:1800])
        controls = (HERE / "Reject.antt").read_text()
        names = re.findall(r"^  pub (wrong-[\w-]+) :", controls, re.M)
        combined = source + "\n" + controls
        src.write_text(combined)
        bad = subprocess.run([*command, src], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        wanted = {str(i) for i, line in enumerate(combined.splitlines(), 1)
                  if line.startswith("  wrong-") and "=" in line}
        refused = set(re.findall(r"Lib\.antt:(\d+):\d+: TypeMismatch:", bad.stdout))
        if (len(names) != 5 or bad.returncode != 1 or "5 rejected, 0 with holes" not in bad.stdout
                or len(wanted) != 5 or refused != wanted):
            raise ValueError(bad.stdout[:1800])
        print("Checked status transport from IsCorrect and IsVerified. Rejected", ", ".join(names))


if __name__ == "__main__":
    main()
