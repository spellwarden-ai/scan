"""The inputs `attest` and `save-attestations` (scanner 1.45.0), offline. The test (1) checks the inputs, their defaults, the
outputs, the pinned actions/attest with the files it takes, and the README; (2) runs the Validate step with good and bad
values; (3) runs the step that decides on signing in a real git repository, as a push, a scheduled run and a manual run of the
default branch, which sign, and as every other event, another branch, a tag, a checkout at another commit and a run whose
default branch is not known, which do not, with the notice attest_skipped_event; nor does a
checkout with a changed, removed or untracked file below the input path, a folder laid out like a git repository, or a check of
the files that crashes (test_attest_files.py has the cases of that check); and reads the notice attest_public_record,
which a public repository gets and a private one does not; (4) runs the Scan step with a stand-in for the scanner's Python:
without a signature the command is the one of before, byte for byte, with one it gains exactly the three attestation formats;
(5) runs the steps after the scan: the type is one of the two the scanner writes or nothing is signed, a missing file or a
failed signature is the error attest_failed with its cause, and the result keeps the scan's exit code in the output while the
job fails. Usage: python3 .github/scripts/test_attest_inputs.py [ACTION_FILE], with the
Python the pinned scanner is installed in (attest_files.py finds git with the scanner's code). Needs bash and git."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPLETE = "https://spellwarden.ai/attestations/scan/v1"
INCOMPLETE = "https://spellwarden.ai/attestations/scan-incomplete/v1"
PINNED = "uses: actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6  # v4.2.2"
DECIDE, READ, SIGN, FAILED = ("Decide whether to sign the attestation", "Read the attestation's type", "Sign the attestation",
                              "Report a failed signature")


def load_helpers():
    """The helpers of test_analyze_inputs.py: the steps of the action, their scripts, bash, and the Scan step's runner."""
    spec = importlib.util.spec_from_file_location("analyze_inputs", Path(__file__).resolve().parent / "test_analyze_inputs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def static_problems(text: str, readme: str, helpers) -> list[str]:
    problems: list[str] = []
    for name, default in (("attest", '"false"'), ("save-attestations", '""')):
        if not re.search(rf"^  {name}:\n    description: .+\n    required: false\n    default: {default}$", text, re.MULTILINE):
            problems.append(f"the input {name} is missing or its default is not {default}")
    for name in ("attestation-bundle", "attestation-url"):
        if f"    value: ${{{{ steps.result.outputs.{name} }}}}\n" not in text:
            problems.append(f"the output {name} is missing")
    steps = helpers.steps(text)
    names = list(steps)
    order = [DECIDE, "Scan", READ, SIGN, FAILED, "Result"]
    if [name for name in names if name in order] != order:
        problems.append(f"the steps are not in the order {order}")
    sign = steps.get(SIGN, "")
    for needle in (PINNED, "if: env.SW_SIGN == 'true' && env.SW_ATTEST_TYPE != ''", "continue-on-error: true", "id: attest",
                   "subject-checksums: ${{ runner.temp }}/spellwarden-scan.subjects.txt",
                   "predicate-type: ${{ env.SW_ATTEST_TYPE }}",
                   "predicate-path: ${{ runner.temp }}/spellwarden-scan.predicate.json", "show-summary: true"):
        if needle not in sign:
            problems.append(f"the step {SIGN!r} lacks {needle!r}")
    for name, condition in ((DECIDE, "if: env.SW_READY == 'true' && inputs.attest == 'true'"),
                            (READ, "if: env.SW_SIGN == 'true'"),
                            (FAILED, "if: env.SW_SIGN == 'true' && steps.attest.outcome != 'success'")):
        if condition not in steps.get(name, ""):
            problems.append(f"the step {name!r} lacks {condition!r}")
    flat = " ".join(readme.split())
    for needle in ("| `attest` | `false` |", "| `save-attestations` | empty |", "| `attestation-bundle` |",
                   "| `attestation-url` |", "## Signed attestations", "`attestations: write`",
                   "cannot be taken back", "gh attestation verify", "--source-ref refs/heads/main", "`v1.45.0` or later",
                   "GitHub Enterprise Cloud", "`default-branch`"):
        if needle not in flat:
            problems.append(f"README.md lacks {needle!r}")
    return problems


def validate_problems(text: str, temp: Path, helpers) -> list[str]:
    code = helpers.script(helpers.steps(text)["Validate inputs"])
    base = {**helpers.BOOLEANS, "SW_ANALYZE": "false", "SW_MODEL_ENDPOINT": "", "SW_MODEL": "", "SPELLWARDEN_MODEL_KEY": "",
            "SW_PRESET": ""}
    cases = [("SW_ATTEST", value, None) for value in ("true", "false")]
    cases += [("SW_ATTEST", value, "The input attest (expected true or false)") for value in ("", "yes", "True", "true\n", "1")]
    cases += [("SW_SAVE_ATTESTATIONS", value, None) for value in ("", "out", "out/attestations", "./out", "a b/c", "..out", "a\\b")]
    cases += [("SW_SAVE_ATTESTATIONS", value, "The input save-attestations (expected a relative directory")
              for value in ("/tmp/out", "../out", "a/../../b", "a/..", "..", "-x", "--fail-on=never", "~/out", "C:\\out", "C:out",
                            "\\\\host\\share", "a\\..\\..\\b", "a\nb", "a\n::error::x", "a\tb")]
    problems: list[str] = []
    for number, (name, value, error) in enumerate(cases):
        env_file = temp / f"validate-attest-{number}.env"
        result = helpers.bash(code, {**base, name: value, "GITHUB_ENV": str(env_file)})
        label = f"validate {name} {value!r}"
        if result.returncode != 0:
            problems.append(f"{label}: the step exited {result.returncode}: {result.stderr.strip()}")
            continue
        written = helpers.read_env(env_file)
        errors = [line for line in result.stdout.splitlines() if line.startswith("::error")]
        if error is None and (errors or written.get("SW_VALID") != "true"):
            problems.append(f"{label}: refused ({errors}), expected accepted")
        if error is not None:
            if len(errors) != 1 or not errors[0].startswith("::error title=Spellwarden::" + error):
                problems.append(f"{label}: the errors are {errors}, expected one starting {error!r}")
            if written.get("SW_VALID"):
                problems.append(f"{label}: refused, but SW_VALID is set, so the scan would run")
        # A second use of the Action in one job starts without the first one's decision.
        for state in ("SW_SIGN", "SW_ATTEST_TYPE", "SW_ATTEST_FAILED"):
            if written.get(state) != "":
                problems.append(f"{label}: {state} is not emptied at the start")
    return problems


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def decide_problems(text: str, temp: Path, helpers) -> list[str]:
    code = helpers.script(helpers.steps(text)[DECIDE])
    repo = temp / "repo with space"
    (repo / "sub").mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    old = git(repo, "rev-parse", "HEAD")
    (repo / "sub" / "a.md").write_text("a", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "two")
    head = git(repo, "rev-parse", "HEAD")
    unreadable = "git cannot read a checkout of this repository at the input path"
    dirty = {name: f"the input path holds files that are not the commit's: skills/{path} is {what}. Sign in a job that changes none{more}"
             for name, path, what, more in (
                 ("changed", "deploy/SKILL.md", "changed", "; a file .gitattributes rewrites at checkout counts as changed"),
                 ("untracked", "pr-content/SKILL.md", "untracked", ", or let git ignore the ones a build adds"),
                 ("removed", "deploy/SKILL.md", "removed", ""))}
    states: dict[str, dict[str, str | None]] = {  # a repository a state, each with its files changed after the commit
        "ignored": {"skills/node_modules/x.js": "x"}, "beside": {"other/new.txt": "x"},
        "changed": {"skills/deploy/SKILL.md": "another"}, "untracked": {"skills/pr-content/SKILL.md": "x"},
        "removed": {"skills/deploy/SKILL.md": None}}
    made: dict[str, tuple[str, str]] = {}
    for name, changes in states.items():
        place = temp / f"state {name}"
        for path, content in {"skills/deploy/SKILL.md": "one", ".gitignore": "node_modules/\n", "other/a.txt": "a"}.items():
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            (place / path).write_text(content, encoding="utf-8")
        git(temp, "init", "-q", str(place))
        git(place, "add", "-A")
        git(place, "commit", "-q", "-m", "one")
        for path, content in changes.items():
            if content is None:
                (place / path).unlink()
                continue
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            (place / path).write_text(content, encoding="utf-8")
        made[name] = (str(place / "skills"), git(place, "rev-parse", "HEAD"))
    # a folder with a git repository's files: git answers the commit written in it, which is not the checkout's
    planted, public = temp / "planted", "1" * 40
    for path, content in {"skills/HEAD": "ref: refs/heads/main\n", "skills/refs/heads/main": public + "\n", "skills/objects/.keep": "",
                          "skills/config": "[core]\n\tbare = false\n\tworktree = .\n", "skills/info/exclude": "*\n"}.items():
        (planted / path).parent.mkdir(parents=True, exist_ok=True)
        (planted / path).write_text(content, encoding="utf-8", newline="\n")
    git(temp, "init", "-q", str(planted))
    git(planted, "add", "-A")
    git(planted, "commit", "-q", "-m", "one")
    outside = temp / "no-repository"
    outside.mkdir()
    good = {"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main", "GITHUB_SHA": head, "SW_DEFAULT_BRANCH": "main",
            "SW_PATH": str(repo), "SW_PRIVATE": "false", "SW_PY": sys.executable, "GITHUB_ACTION_PATH": str(ROOT)}
    cases = [("a push", {}, None)]
    cases += [(f"a {event} run", {"GITHUB_EVENT_NAME": event}, None) for event in ("schedule", "workflow_dispatch")]
    cases += [("a subdirectory", {"SW_PATH": str(repo / "sub")}, None),
              ("a private repository", {"SW_PRIVATE": "true"}, None), ("an unknown visibility", {"SW_PRIVATE": ""}, None)]
    cases += [(f"the event {event}", {"GITHUB_EVENT_NAME": event}, "this run's event is another one")
              for event in ("pull_request", "pull_request_target", "workflow_run", "issue_comment", "merge_group", "release",
                            "repository_dispatch", "workflow_call", "", "push ")]
    cases += [("another branch", {"GITHUB_REF": "refs/heads/feature"}, "this run is not on the default branch"),
              ("a tag named like the branch", {"GITHUB_REF": "refs/tags/main"}, "this run is not on the default branch"),
              ("no default branch", {"SW_DEFAULT_BRANCH": ""}, "the default branch is not known; set the input default-branch"),
              ("another commit", {"GITHUB_SHA": old}, "the checkout is at another commit"),
              ("no repository", {"SW_PATH": str(outside)}, unreadable),
              ("no commit in the event", {"GITHUB_SHA": ""}, "the checkout is at another commit"),
              ("a folder laid out like a repository", {"SW_PATH": str(planted / "skills"), "GITHUB_SHA": public}, unreadable),
              ("a check that crashes", {"SW_PY": "false"}, "the files of the checkout could not be checked")]
    cases += [(f"files {name}", {"SW_PATH": path, "GITHUB_SHA": commit}, dirty.get(name))
              for name, (path, commit) in made.items()]
    problems: list[str] = []
    for number, (label, values, cause) in enumerate(cases):
        env_file, notes = temp / f"sign-{number}.env", temp / "spellwarden-annotations.txt"
        notes.unlink(missing_ok=True)
        result = helpers.bash(code, {**good, **values, "RUNNER_TEMP": str(temp), "GITHUB_ENV": str(env_file)})
        if result.returncode != 0:
            problems.append(f"decide, {label}: the step exited {result.returncode}: {result.stderr.strip()}")
            continue
        signs = helpers.read_env(env_file).get("SW_SIGN") == "true"
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        codes = notes.read_text(encoding="utf-8").split() if notes.is_file() else []
        if cause is not None:
            if signs:
                problems.append(f"decide, {label}: the run would sign")
            if codes != ["attest_skipped_event"] or len(lines) != 1 or not lines[0].endswith(f"Here {cause}."):
                problems.append(f"decide, {label}: the notices are {lines} {codes}, expected attest_skipped_event: {cause}")
            continue
        if not signs:
            problems.append(f"decide, {label}: the run would not sign: {lines}")
        private = {**good, **values}["SW_PRIVATE"]
        wanted = [] if private == "true" else ["attest_public_record"]
        if codes != wanted or len(lines) != len(wanted):
            problems.append(f"decide, {label}: the notices are {lines} {codes}, expected {wanted}")
        elif wanted and ("Unless this repository is private: " in lines[0]) != (private == ""):
            problems.append(f"decide, {label}: the notice says {lines[0]!r} for SW_PRIVATE {private!r}")
    return problems


def scan_problems(text: str, temp: Path, helpers) -> list[str]:
    problems: list[str] = []
    out = str(temp / "spellwarden")
    reports = ["--format", "sarif", "--output", f"{out}.sarif", "--format", "markdown", "--output", f"{out}.md",
               "--format", "json", "--output", f"{out}.json"]
    start = ["scan", str(temp / "project"), "--fail-on", "high", "--no-probe", "--no-probe-private", "--no-telemetry"]
    signed = ["--format", "attestation-predicate", "--output", f"{out}-scan.predicate.json", "--format", "attestation-type",
              "--output", f"{out}-scan.type.txt", "--format", "attestation-subjects", "--output", f"{out}-scan.subjects.txt"]
    off = {"SW_ANALYZE": "false", "SW_MODEL_ENDPOINT": "", "SW_MODEL": "", "SW_PRESET": "", "SW_FOLLOW_LINKS": "false",
           "SW_INVITE": "true"}
    cases = [("neither", {}, start + reports), ("not signing", {"SW_SIGN": ""}, start + reports),
             ("signing", {"SW_SIGN": "true"}, start + reports + signed),
             ("saving", {"SW_SAVE_ATTESTATIONS": "out dir"}, start + ["--save-attestations", "out dir"] + reports)]
    for label, values, wanted in cases:
        stale = [temp / f"spellwarden-scan.{name}" for name in ("predicate.json", "type.txt", "subjects.txt")]
        for path in stale:
            path.write_text("stale", encoding="utf-8")
        argv, _ = helpers.scan_args(text, temp, {**off, **values})
        if argv != wanted + ["--format", "text"]:
            problems.append(f"scan, {label}: the scanner got {argv}, expected {wanted + ['--format', 'text']}")
        if any(path.exists() for path in stale):
            problems.append(f"scan, {label}: a file of an earlier use of the Action is still there and could be signed")
    return problems


def after_problems(text: str, temp: Path, helpers) -> list[str]:
    steps = helpers.steps(text)
    read, failed, result_step = (helpers.script(steps[name]) for name in (READ, FAILED, "Result"))
    files = {name: temp / f"spellwarden-scan.{name}" for name in ("predicate.json", "subjects.txt", "type.txt", "log")}
    full = {"predicate.json": "{}", "subjects.txt": "ab  skill:x\n", "type.txt": COMPLETE + "\n", "log": ""}
    problems: list[str] = []

    def lay(contents: dict[str, str]) -> None:
        for name, path in files.items():
            path.unlink(missing_ok=True)
            if name in contents:
                path.write_bytes(contents[name].encode())

    reads = [("complete", full, COMPLETE), ("incomplete", {**full, "type.txt": INCOMPLETE + "\n"}, INCOMPLETE),
             ("Windows line end", {**full, "type.txt": COMPLETE + "\r\n"}, COMPLETE),
             ("another type", {**full, "type.txt": "https://spellwarden.ai/attestations/admission/v1\n"}, ""),
             ("a second variable", {**full, "type.txt": COMPLETE + "\nSW_EXIT=0\n"}, ""),
             ("an empty subjects file", {**full, "subjects.txt": ""}, "")]
    reads += [(f"no {name}", {k: v for k, v in full.items() if k != name}, "")
              for name in ("predicate.json", "subjects.txt", "type.txt")]
    for number, (label, contents, wanted) in enumerate(reads):
        lay(contents)
        env_file = temp / f"read-{number}.env"
        done = helpers.bash(read, {"RUNNER_TEMP": str(temp), "GITHUB_ENV": str(env_file)})
        written = helpers.read_env(env_file)
        if done.returncode != 0 or written != ({"SW_ATTEST_TYPE": wanted} if wanted else {}):
            problems.append(f"type, {label}: exit {done.returncode}, wrote {written}, expected {wanted!r}")

    causes = [("the signature failed", {"SW_ATTEST_TYPE": COMPLETE}, full,
               "The workflow needs the permissions id-token: write and attestations: write, and"),
              ("names too long", {"SW_ATTEST_TYPE": COMPLETE}, {**full, "subjects.txt": "a" * 524289},
               "the names and digests of the items take 524289 bytes"),
              ("names at the limit", {"SW_ATTEST_TYPE": COMPLETE}, {**full, "subjects.txt": "a" * 524288},
               "The workflow needs the permissions"),
              ("too many items", {}, {"log": "x\nspellwarden: attestation_too_many_subjects: This scan found 1001 items\n"},
               "the scan found more than 1,000 items"),
              ("nothing to sign", {}, {"log": "spellwarden: attestation_no_subjects: No item\n"}, "no item of the scan has a digest"),
              ("no reason in the log", {}, {"log": "traceback\n"}, "the scan wrote no attestation"),
              ("no log", {}, {}, "the scan wrote no attestation")]
    for number, (label, env, contents, wanted) in enumerate(causes):
        lay(contents)
        env_file, notes = temp / f"failed-{number}.env", temp / "spellwarden-annotations.txt"
        notes.unlink(missing_ok=True)
        done = helpers.bash(failed, {"RUNNER_TEMP": str(temp), "GITHUB_ENV": str(env_file), **env})
        start = "::error title=Spellwarden::attest_failed: Signing the attestation failed"
        if (done.returncode != 0 or not done.stdout.startswith(start) or wanted not in done.stdout
                or helpers.read_env(env_file) != {"SW_ATTEST_FAILED": "true"} or notes.read_text().split() != ["attest_failed"]):
            problems.append(f"failed, {label}: {done.returncode} {done.stdout!r} {done.stderr!r}")

    signed = {"SW_ATTESTED": "success", "SW_BUNDLE": "/tmp/a b/attestation.json", "SW_ATTESTATION_URL": "https://github.com/a/b/1"}
    url, bundle = signed["SW_ATTESTATION_URL"], signed["SW_BUNDLE"]
    results = [("not asked for", {"SW_EXIT": "0"}, 0, "0", "", ""), ("signed", {"SW_EXIT": "0", **signed}, 0, "0", bundle, url),
               ("signed with findings", {"SW_EXIT": "1", **signed}, 1, "1", bundle, url),
               ("signed, incomplete", {"SW_EXIT": "2", **signed}, 2, "2", bundle, url),
               ("failed after a pass", {"SW_EXIT": "0", "SW_ATTEST_FAILED": "true"}, 2, "0", "", ""),
               ("failed after findings", {"SW_EXIT": "1", "SW_ATTEST_FAILED": "true"}, 1, "1", "", ""),
               ("failed half way", {"SW_EXIT": "0", "SW_ATTEST_FAILED": "true", **signed, "SW_ATTESTED": "failure"}, 2, "0", "", "")]
    for number, (label, env, code, output, wanted_bundle, wanted_url) in enumerate(results):
        out_file = temp / f"result-{number}.out"
        done = helpers.bash(result_step, {**env, "GITHUB_OUTPUT": str(out_file)})
        written = helpers.read_env(out_file)
        got = (done.returncode, written.get("exit-code"), written.get("attestation-bundle"), written.get("attestation-url"))
        if got != (code, output, wanted_bundle, wanted_url):
            problems.append(f"result, {label}: {got}, expected {(code, output, wanted_bundle, wanted_url)}")
    return problems


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else ROOT / "action.yml"
    text = path.read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    helpers = load_helpers()
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        problems = static_problems(text, readme, helpers) + validate_problems(text, temp, helpers)
        problems += decide_problems(text, temp, helpers) + scan_problems(text, temp, helpers)
        problems += after_problems(text, temp, helpers)
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print("attest-inputs-ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
