"""What the Action hands to actions/attest when it signs, with the pinned scanner itself (1.45.0 or later). It runs the steps
Scan and "Read the attestation's type" of action.yml in the state of a run that signs, over a repository made here, and checks
the three files: the type is the one of a complete scan, and each line of the subjects file is a SHA-256 digest and a name, in
the form the input subject-checksums takes, one line for each item of the predicate. A folder with nothing to sign leaves no
file, and the scanner says why in the words the Action looks for. Nothing is signed. Usage: python3 .github/scripts/check_attest_files.py, with the scanner of
requirements.txt installed for this Python. Needs bash and git."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = ("---\nname: {name}\ndescription: Formats a weekly report for the team when someone asks for one.\n---\n"
         "# Report\n\nRead the notes.\n")
LINE = re.compile(r"([0-9a-f]{64})  (\S.*)")  # sha256sum's text form


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(text: str, temp: Path, project: Path, helpers, attest) -> dict[str, str]:
    """The variables the two steps set for the steps after them."""
    steps, env_file = helpers.steps(text), temp / "steps.env"
    env_file.unlink(missing_ok=True)
    env = {"SW_PY": sys.executable, "RUNNER_TEMP": str(temp), "GITHUB_ENV": str(env_file), "SW_PATH": str(project),
           "SW_FAIL_ON": "high", "SW_LOCKED": "auto", "SW_PROBE": "false", "SW_PROBE_PRIVATE": "false", "SW_TELEMETRY": "false",
           "SW_ORG": "", "SW_API_KEY": "", "SW_CONNECTED_UPLOAD": "true", "SW_DEFAULT_BRANCH": "", "SW_ANALYZE": "false",
           "SW_MODEL_ENDPOINT": "", "SW_MODEL": "", "SW_PRESET": "", "SW_FOLLOW_LINKS": "false", "SW_INVITE": "true",
           "SW_SIGN": "true"}
    for name in ("Scan", attest.READ):
        done = helpers.bash(helpers.script(steps[name]), env)
        if done.returncode != 0:
            raise SystemExit(f"FAIL the step {name!r} ended with {done.returncode}: {done.stderr.strip()}")
    return helpers.read_env(env_file)


def main() -> int:
    helpers, attest = load("test_analyze_inputs"), load("test_attest_inputs")
    theirs = importlib.util.find_spec("spellwarden_cli.attest_files")
    if theirs is None or Path(theirs.origin).read_text(encoding="utf-8") != (HERE.parents[1] / "attest_files.py").read_text(encoding="utf-8"):
        print("FAIL attest_files.py is not the file the pinned scanner carries as spellwarden_cli/attest_files.py")
        return 1
    text = (HERE.parents[1] / "action.yml").read_text(encoding="utf-8")
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        project, empty = temp / "project", temp / "empty"
        for name in ("deploy", "report"):
            (project / "skills" / name).mkdir(parents=True)
            (project / "skills" / name / "SKILL.md").write_text(SKILL.format(name=name), encoding="utf-8", newline="\n")
        empty.mkdir()
        (empty / "README.md").write_text("Nothing for an agent here.\n", encoding="utf-8")
        for repo in (project, empty):
            attest.git(temp, "init", "-q", str(repo))
            attest.git(repo, "add", "-A")
            attest.git(repo, "commit", "-q", "-m", "one")

        state = run(text, temp, project, helpers, attest)
        if (state.get("SW_EXIT"), state.get("SW_ATTEST_TYPE")) != ("0", attest.COMPLETE):
            problems.append(f"the scan of two skills gave {state}, expected exit 0 and the type {attest.COMPLETE}")
        else:
            predicate = json.loads((temp / "spellwarden-scan.predicate.json").read_text(encoding="utf-8"))
            lines = (temp / "spellwarden-scan.subjects.txt").read_text(encoding="utf-8").splitlines()
            found = [match[2] if (match := LINE.fullmatch(line)) else None for line in lines]
            if found != ["skill:skills/deploy", "skill:skills/report"] or len(predicate["items"]) != 2:
                problems.append(f"the subjects are {lines} for {len(predicate['items'])} items")

        state = run(text, temp, empty, helpers, attest)
        left = [name for name in ("predicate.json", "type.txt", "subjects.txt") if (temp / f"spellwarden-scan.{name}").exists()]
        said = (temp / "spellwarden-scan.log").read_text(encoding="utf-8")
        if state.get("SW_ATTEST_TYPE") or left or not re.search("^spellwarden: attestation_no_subjects: ", said, re.MULTILINE):
            problems.append(f"a folder with nothing to sign gave {state}, left {left} and said {said!r}")
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print("attest-files-ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
