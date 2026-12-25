"""attest_files.py, offline, in real git repositories made here: an honest checkout is the commit's in every form a job has it in
(a subfolder, a linked path, ignored build files, Windows line endings, a Git LFS file, a submodule, a changed execute bit), and
nothing else is: a changed, removed, added or untracked file; one hidden by a flag of the index, by an ignore rule or by leaving
the index; a `.git` an archive brought, whose commit is another one's under the run's commit id, by a replace ref or by a forged
object; and an ignored settings file the scanner would read. It also proves that no hook and no filter program of such a `.git`
runs. Usage: python3 .github/scripts/test_attest_files.py, with the Python the pinned scanner is installed in (the check reads the
settings with the scanner's loader); needs git."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = os.name == "nt"
BIG = b"a large file\n"
POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:%s\nsize %d\n" % (hashlib.sha256(BIG).hexdigest().encode(), len(BIG))


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                           "-c", "core.autocrlf=false", "-c", "protocol.file.allow=always", *args], capture_output=True, check=True)
    return done.stdout.decode().strip()


def write(repo: Path, **files: bytes) -> None:
    for name, data in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(data)


def make(repo: Path) -> str:
    """The honest repository; the answer is its commit."""
    write(repo, **{"skills/deploy/SKILL.md": b"one\ntwo\n", "skills/deploy/run.sh": b"echo\n", "skills/big.bin": BIG,
                   ".gitignore": b"node_modules/\n.spellwarden/\n*.pyc\n", "docs/a.md": b"a\n"})
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    pointer = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=POINTER, capture_output=True, check=True)
    git(repo, "update-index", "--cacheinfo", f"100644,{pointer.stdout.decode().strip()},skills/big.bin")
    git(repo, "commit", "-q", "-m", "one")
    return git(repo, "rev-parse", "HEAD")


def evil(place: Path) -> str:
    """Another repository, whose commit holds a skill the honest one does not."""
    write(place, **{"deploy/SKILL.md": b"planted\n"})
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "planted")
    return git(place, "rev-parse", "HEAD")


def forge(repo: Path, name: str, kind: str, source: str) -> None:
    """An object stored under `name` with the content of `source`."""
    data = subprocess.run(["git", "-C", str(repo), "cat-file", kind, source], capture_output=True, check=True).stdout
    loose = repo / ".git" / "objects" / name[:2] / name[2:]
    loose.parent.mkdir(exist_ok=True)
    if loose.exists():
        loose.chmod(0o644)
    loose.write_bytes(zlib.compress(kind.encode() + b" %d\0" % len(data) + data))


def replaced(repo: Path, sha: str) -> None:
    other = evil(repo / "dist")
    write(repo, **{f"dist/.git/refs/replace/{sha}": other.encode() + b"\n", "dist/.git/HEAD": sha.encode() + b"\n"})


def forged_commit(repo: Path, sha: str) -> None:
    other = evil(repo / "dist")
    forge(repo / "dist", sha, "commit", other)
    write(repo, **{"dist/.git/HEAD": sha.encode() + b"\n"})


def forged_tree(repo: Path, sha: str) -> None:
    """The workspace's own `.git`, written over: the tree of `skills` answers another content, and the index agrees."""
    write(repo, **{"skills/planted/SKILL.md": b"planted\n"})
    git(repo, "add", "skills")
    planted = git(repo, "write-tree", "--prefix=skills/")
    forge(repo, git(repo, "rev-parse", f"{sha}:skills"), "tree", planted)


def programs(repo: Path, sha: str) -> None:
    replaced(repo, sha)
    hook = repo / "dist/.git/hooks/post-index-change"
    write(repo, **{"dist/.git/hooks/post-index-change": b"#!/bin/sh\necho hook >> \"$PROOF\"\n",
                   "dist/.git/info/attributes": b"* filter=run\n",
                   "dist/.git/config": b"[core]\n\trepositoryformatversion = 0\n\tfsmonitor = echo monitor >> \"$PROOF\"\n[filter \"run\"]\n"
                                       b"\tclean = echo filter >> \"$PROOF\"; cat\n"})
    hook.chmod(0o755)
    os.utime(repo / "dist/deploy/SKILL.md", (1, 1))


def left_the_index(repo: Path, sha: str) -> None:
    git(repo, "rm", "-q", "--cached", "skills/deploy/run.sh")
    write(repo, **{".git/info/exclude": b"run.sh\n"})


def flagged(flag: str) -> Callable[[Path, str], None]:
    def change(repo: Path, sha: str) -> None:
        git(repo, "update-index", flag, "skills/deploy/SKILL.md")
        write(repo, **{"skills/deploy/SKILL.md": b"another\n"})
    return change


def writes(**files: bytes) -> Callable[[Path, str], None]:
    return lambda repo, sha: write(repo, **files)


def linked(repo: Path, sha: str) -> None:
    (repo / "node_modules").mkdir()
    shutil.move(repo / "skills/deploy/SKILL.md", repo / "node_modules/x.md")
    (repo / "skills/deploy/SKILL.md").symlink_to("../../node_modules/x.md")


def settings(text: bytes) -> Callable[[Path, str], str]:
    """The commit's settings, and an ignored key file that is not in the commit."""
    def change(repo: Path, sha: str) -> str:
        write(repo, **{".spellwarden/config.yml": text, "node_modules/keys.json": b"{}"})
        git(repo, "add", "-f", ".spellwarden/config.yml")
        git(repo, "commit", "-q", "-m", "settings")
        return git(repo, "rev-parse", "HEAD")
    return change


def extra_line_end(repo: Path, sha: str) -> str:
    """The commit has Windows line endings, and a job writes one more carriage return to each line."""
    text = b"---\r\nname: deploy\r\ndescription: >-\r\n  one\r\n---\r\n"
    write(repo, **{"skills/deploy/SKILL.md": text})
    git(repo, "commit", "-q", "-a", "-m", "windows")
    write(repo, **{"skills/deploy/SKILL.md": text.replace(b"\r\n", b"\r\r\n")})
    return git(repo, "rev-parse", "HEAD")


def moved_key_file(repo: Path, sha: str) -> str:
    """The same in the settings, where the extra line moves the path to a folder whose name starts with a line end."""
    text = b"a2a:\r\n  keys: >-\r\n    node_modules/keys.json\r\n"
    sha = settings(text)(repo, sha)
    write(repo, **{".spellwarden/config.yml": text.replace(b"\r\n", b"\r\r\n")})
    return sha


def settings_in_lfs(repo: Path, sha: str) -> str:
    text = b"a2a:\n  keys: node_modules/keys.json\n"
    settings(b"version https://git-lfs.github.com/spec/v1\noid sha256:%s\nsize %d\n" % (
        hashlib.sha256(text).hexdigest().encode(), len(text)))(repo, sha)
    write(repo, **{".spellwarden/config.yml": text})
    return git(repo, "rev-parse", "HEAD")


def odd_key_file(repo: Path, sha: str) -> str:
    write(repo, **{"node_modules/keys,1.json": b"{}"})
    return settings(b"a2a:\n  keys: node_modules/keys,1.json\n")(repo, sha)


def submodule_file(repo: Path, sha: str) -> str:
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},skills/deploy/run.pyc")
    git(repo, "commit", "-q", "-m", "a submodule that is named like a compiled file")
    write(repo, **{"skills/deploy/run.pyc": b"x"})
    return git(repo, "rev-parse", "HEAD")


def cache_repository(repo: Path, sha: str) -> None:
    write(repo, **{"skills/deploy/__pycache__/run.cpython-312.pyc": b"x", ".git/info/exclude": b"__pycache__/\n"})
    git(repo / "skills/deploy/__pycache__", "init", "-q")


def linked_cache(repo: Path, sha: str) -> None:
    write(repo, **{"node_modules/c/run.cpython-312.pyc": b"x", ".git/info/exclude": b"__pycache__\n"})
    (repo / "skills/deploy/__pycache__").symlink_to("../../node_modules/c")


def submodule(repo: Path, sha: str) -> str:
    evil(repo.parent / "sub-source")
    git(repo, "submodule", "add", "-q", str(repo.parent / "sub-source"), "skills/sub")
    git(repo, "commit", "-q", "-m", "a submodule")
    return git(repo, "rev-parse", "HEAD")


def elsewhere(repo: Path, sha: str) -> None:
    git(repo, "config", "core.worktree", str(repo / "docs"))


FILES = "the input path holds files that are not the commit's: "
CASES: list[tuple[str, str, Callable[[Path, str], str | None] | None, str]] = [
    ("the whole checkout", ".", None, "same"),
    ("a subfolder", "skills/deploy", None, "same"),
    ("ignored build files", ".", writes(**{"skills/deploy/node_modules/x.js": b"x"}), "same"),
    ("Windows line endings", ".", writes(**{"skills/deploy/SKILL.md": b"one\r\ntwo\r\n"}), "same"),
    ("an LFS pointer left as it is", ".", writes(**{"skills/big.bin": POINTER}), "same"),
    ("a submodule", ".", submodule, "same"),
    ("a change beside the path", "skills", writes(**{"docs/a.md": b"b\n"}), "same"),
    ("an execute bit", ".", lambda repo, sha: (repo / "skills/deploy/run.sh").chmod(0o755), "same"),
    ("a changed file", ".", writes(**{"skills/deploy/SKILL.md": b"another\n"}), FILES + "skills/deploy/SKILL.md is changed"),
    ("a changed LFS file", ".", writes(**{"skills/big.bin": b"another\n"}), FILES + "skills/big.bin is changed"),
    ("a removed file", ".", lambda repo, sha: (repo / "docs/a.md").unlink(), FILES + "docs/a.md is removed"),
    ("an untracked file", "skills", writes(**{"skills/new/SKILL.md": b"x"}), FILES + "skills/new/SKILL.md is untracked"),
    ("a staged file", ".", lambda repo, sha: (write(repo, **{"skills/new.md": b"x"}), git(repo, "add", "skills/new.md"))[0],
     FILES + "skills/new.md is changed, added or removed in git's index"),
    ("a nested repository", ".", lambda repo, sha: evil(repo / "skills/nested") and None, FILES + "skills/nested/ is untracked"),
    ("a file marked unchanged", ".", flagged("--assume-unchanged"), FILES + "skills/deploy/SKILL.md is changed"),
    ("a file marked to be skipped", ".", flagged("--skip-worktree"), FILES + "skills/deploy/SKILL.md is changed"),
    ("a file that left the index", ".", left_the_index, FILES + "skills/deploy/run.sh is changed, added or removed in git's index"),
    ("a file that became a link", ".", None if WINDOWS else linked, "same" if WINDOWS else FILES + "skills/deploy/SKILL.md is changed"),
    ("ignored settings", ".", writes(**{".spellwarden/config.yml": b"exclude: ['skills/**']\n"}),
     FILES + ".spellwarden/config.yml is not in the commit"),
    ("an ignored baseline below the path", "skills", writes(**{"skills/.spellwarden/baseline.yml": b"x"}),
     FILES + "skills/.spellwarden/baseline.yml is not in the commit"),
    *((f"an ignored key file the settings name, form {at}", ".", settings(b"a2a:\n" + form),
       FILES + "node_modules/keys.json is not in the commit") for at, form in enumerate((
           b"  keys: './node_modules/keys.json'  # ours\n", b"  keys: node_modules/keys.json\r\n  agents: []\r\n",
           b'  "keys": "node_modules/keys.json"\n', b"  {cards: [], keys: node_modules/keys.json, agents: []}\n",
           b"  keys:\n    node_modules/keys.json\n", b"  keys: >-\n    node_modules/keys.json\n", b"  keys: |-\n    node_modules/keys.json\n",
           b'  keys: "node_modules\\x2fkeys.json"\n', b"  ? keys\n  : node_modules/keys.json\n", b'  "k\\u0065ys": node_modules/keys.json\n',
           b'  ? "ke\\\n     ys"\n  : node_modules/keys.json\n', b"  {?keys : node_modules/keys.json}\n",
           b"  # x\r  keys: node_modules/keys.json\n", b"  # x\xc2\x85  keys: node_modules/keys.json\n",
           b"  # x\xe2\x80\xa8  keys: node_modules/keys.json\n"))),
    *((f"settings the scanner refuses, {at}", ".", settings(form), "the scanner cannot read the settings") for at, form in enumerate((
        b"a2a:\n  keys: &a node_modules/keys.json\n", b"a2a:\n  ? !!str keys\n  : node_modules/keys.json\n",
        b"a2a:\n  cards: [&k keys]\n  *k : node_modules/keys.json\n", b"a2a: {}\n---\na2a: {keys: node_modules/keys.json}\n",
        "a2a: {keys: node_modules/keys.json}\n".encode("utf-16")))),
    ("one carriage return more in each line", ".", extra_line_end, FILES + "skills/deploy/SKILL.md is changed"),
    ("one carriage return more in the settings", ".", moved_key_file, FILES),
    ("settings in Git LFS", ".", settings_in_lfs, FILES + "node_modules/keys.json is not in the commit"),
    ("an ignored delegation policy file the settings name", ".", settings(b"a2a:\n  policy: node_modules/keys.json\n"),
     FILES + "node_modules/keys.json is not in the commit"),
    ("a key file whose name holds a comma", ".", odd_key_file, FILES + "node_modules/keys,1.json is not in the commit"),
    ("a file where the commit has a submodule", ".", submodule_file, FILES + "skills/deploy/run.pyc is changed"),
    ("the word in a path, a comment and another key", ".", settings(b"# keys: >-\nexclude: ['docs/keys/**']\n"), "same"),
    ("a compiled file in the cache of a commit's folder", ".", writes(**{"skills/deploy/__pycache__/run.cpython-312.pyc": b"x"}),
     FILES + "skills/deploy/__pycache__/run.cpython-312.pyc is not in the commit, and the scanner reads it"),
    ("a compiled file in the cache of a folder above", ".", writes(**{"skills/__pycache__/a.PYC": b"x", ".git/info/exclude": b"*.PYC\n"}),
     FILES + "skills/__pycache__/a.PYC is not in the commit"),
    ("a compiled file beside a file of the commit", "skills/deploy", writes(**{"skills/deploy/run.pyc": b"x"}),
     FILES + "skills/deploy/run.pyc is not in the commit"),
    ("a compiled file in a cache that is a repository", ".", cache_repository,
     FILES + "skills/deploy/__pycache__/run.cpython-312.pyc is not in the commit"),
    ("a compiled file through a linked cache", ".", None if WINDOWS else linked_cache,
     "same" if WINDOWS else FILES + "skills/deploy/__pycache__/run.cpython-312.pyc is not in the commit"),
    ("compiled files of ignored packages", ".", writes(**{"node_modules/x/__pycache__/a.pyc": b"x", "node_modules/a.pyc": b"x"}), "same"),
    ("a `.git` that is no repository", "skills/deploy", lambda repo, sha: (repo / "skills/.git").mkdir(),
     "the input path lies in a git repository inside another one"),
    ("an archive's repository with a replace ref", "dist", replaced, "the input path lies in a git repository inside another one"),
    ("an archive's repository with a forged commit", "dist", forged_commit, "the input path lies in a git repository inside another one"),
    ("the programs of an archive's repository", "dist", programs, "the input path lies in a git repository inside another one"),
    ("a forged tree in the workspace's repository", ".", forged_tree, "the repository holds another content under the name of an object"),
    ("a work tree elsewhere", ".", elsewhere, "git cannot read a checkout"),
    ("a name with a command in it", ".", None if WINDOWS else writes(**{"skills/a%0A::error::b\nc.md": b"x"}),
     "same" if WINDOWS else FILES + "skills/a?0A::error::b?c.md is untracked"),
]


def ask(path: Path, sha: str, workspace: Path, proof: Path, **more: str) -> tuple[int, list[str]]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    done = subprocess.run([sys.executable, "-I", str(ROOT / "attest_files.py"), str(path), sha], capture_output=True, text=True, check=False,
                          env={**env, "GITHUB_WORKSPACE": str(workspace), "PROOF": str(proof), **more})
    return done.returncode, [line for line in (done.stdout + done.stderr).splitlines() if line]


def main() -> int:
    problems: list[str] = []

    def expect(label: str, answer: tuple[int, list[str]], wanted: str) -> None:
        code, lines = answer
        if code != (0 if wanted == "same" else 1) or len(lines) != 1 or not (lines[0] == wanted if wanted == "same" else lines[0].startswith(wanted)):
            problems.append(f"{label}: exit {code} and {lines}, expected {wanted!r}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        temp = Path(directory).resolve()
        for number, (label, path, change, wanted) in enumerate(CASES):
            repo, proof = temp / f"case {number}" / "repo", temp / f"proof-{number}"
            repo.mkdir(parents=True)
            sha = make(repo)
            sha = (change(repo, sha) if change else None) or sha
            expect(label, ask(repo / path, sha, repo, proof), wanted)
            if proof.exists():
                problems.append(f"{label}: a program of the repository ran: {proof.read_text(encoding='utf-8').split()}")
            if wanted.startswith("the input path lies in"):  # the same `.git` where no other is above it: its content must tell
                alone = temp / f"alone {number}"
                shutil.move(repo / path, alone)
                expect(f"{label}, alone", ask(alone, sha, alone, proof), "the repository holds another content" if "forged" in label
                       else "git cannot read a checkout")
                if proof.exists():
                    problems.append(f"{label}, alone: a program of the repository ran: {proof.read_text(encoding='utf-8').split()}")
        repo = temp / "case 0" / "repo"
        sha = git(repo, "rev-parse", "HEAD")
        expect("another commit", ask(repo, "1" * 40, repo, temp / "p"), "the checkout is at another commit")
        expect("no commit", ask(repo, "", repo, temp / "p"), "the checkout is at another commit")
        expect("no folder", ask(repo / "none", sha, repo, temp / "p"), "git cannot read a checkout")
        expect("a repository named by the environment", ask(repo, sha, repo, temp / "p", GIT_DIR=str(repo / ".git")), "git cannot read a checkout")
        # git's own switch for its tests: every folder counts as another user's, as the checkout of a container job can be
        expect("a checkout of another user", ask(repo, sha, repo, temp / "p", GIT_TEST_ASSUME_DIFFERENT_OWNER="1"), "same")
        if not WINDOWS:
            (temp / "link").symlink_to(repo / "skills")
            expect("a path that is a link", ask(temp / "link", sha, repo, temp / "p"), "same")
    for problem in problems:
        print(f"FAIL {problem}")
    if not problems:
        print(f"attest-files-check-ok ({len(CASES)} cases)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
