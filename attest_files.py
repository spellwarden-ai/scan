"""Are the files the scanner reads below PATH exactly those of the commit SHA? The step that decides on signing asks this
(input `attest`): python -I attest_files.py PATH SHA. It prints `same` when they are, and why
not when they are not; anything else, a crash included, signs nothing.

Only the commit id, which GitHub gave the run, is trusted. A job may have unpacked an archive or applied a patch into the
workspace, and an archive can bring a whole `.git` of its own. So the repository is a store whose every answer is hashed again:
the commit, each tree on the way to PATH, and each tree below it. The index must hold what those trees hold, no more and no
less, and each file is read from the disk and hashed here. Replace refs, index flags, hooks and filter programs of the
repository take no part, and no git command that could start one is run.

Two forms of a file count as the commit's although its bytes differ: with Windows line endings, and a Git LFS file whose
pointer the commit holds. The scanner lists the index and the untracked files git does not ignore; its own files in
`.spellwarden` it reads whether git ignores them or not, so those must be the commit's too. Standard library only."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys

ANOTHER = "the checkout is at another commit"
UNREADABLE = ("git cannot read a checkout of this repository at the input path. In a container job, allow it with git's setting "
              "safe.directory")
NESTED = "the input path lies in a git repository inside another one"
OWN_FILES = (b"config.yml", b"baseline.yml", b"lock.json")
TREE, SUBMODULE, LINK = b"40000", b"160000", b"120000"
QUIET = ("--no-replace-objects", "-c", "safe.bareRepository=explicit", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
         "-c", "core.untrackedCache=false", "-c", "protocol.allow=never")


class Differs(Exception):
    """The files are not the commit's, or it cannot be told; the text is the cause the notice gives."""


def not_the_commits(path: bytes, what: str) -> Differs:
    """`path` is content: it goes into a workflow command, so only printable ASCII without `%` is kept."""
    shown = "".join(char if " " <= char <= "~" and char != "%" else "?" for char in path.decode("utf-8", "replace"))[:200]
    return Differs(f"the input path holds files that are not the commit's: {shown} {what}. Sign in a job that changes none, or let "
                   "git ignore the ones a build adds")


def find_git() -> str:
    """The git of PATH, from its absolute directories only: on Windows a bare `git` would first be looked for in the workspace."""
    name = "git.exe" if os.name == "nt" else "git"
    for directory in os.environ.get("PATH", os.defpath).split(os.pathsep):
        candidate = os.path.join(directory.strip('"'), name)
        if os.path.isabs(candidate) and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise Differs("git was not found on the runner")


class Repository:
    def __init__(self, path: str, sha: str) -> None:
        self.command = [find_git(), *QUIET]
        self.path, self.new = path, hashlib.sha1 if len(sha) == 40 else hashlib.sha256
        # a job that names another repository, index or work tree in the environment is not judged
        if any(os.environ.get(name) for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                                                 "GIT_NAMESPACE")):
            raise Differs(UNREADABLE)
        self.env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", "GIT_TERMINAL_PROMPT": "0",
                    "GIT_OPTIONAL_LOCKS": "0"}
        self.store: subprocess.Popen[bytes] | None = None

    def git(self, *args: str) -> bytes:
        done = subprocess.run([*self.command, *args], cwd=self.path, capture_output=True, stdin=subprocess.DEVNULL, env=self.env,
                              check=False)
        if done.returncode != 0:
            raise Differs(UNREADABLE)
        return done.stdout

    def line(self, *args: str) -> str:
        return os.fsdecode(self.git(*args)).rstrip("\r\n")

    def name_of(self, kind: bytes, data: bytes) -> str:
        return self.new(kind + b" %d\0" % len(data) + data).hexdigest()

    def stored(self, oid: str, kind: bytes) -> bytes:
        """The object `oid`, whose content must hash to its own name."""
        if self.store is None:
            self.store = subprocess.Popen([*self.command, "cat-file", "--batch"], cwd=self.path, stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=self.env)
        self.store.stdin.write(oid.encode() + b"\n")
        self.store.stdin.flush()
        head = self.store.stdout.readline().split()
        if len(head) != 3 or not head[2].isdigit():
            raise Differs(UNREADABLE)
        data = self.store.stdout.read(int(head[2]))
        self.store.stdout.read(1)
        if head[1] != kind or self.name_of(kind, data) != oid:
            raise Differs("the repository holds another content under the name of an object of the commit")
        return data

    def close(self) -> None:
        if self.store is not None:
            self.store.kill()
            self.store.communicate()

    def entries(self, oid: str) -> list[tuple[bytes, bytes, str]]:
        """`(mode, name, object id)` of each entry of a tree."""
        data, at, width, found = self.stored(oid, b"tree"), 0, self.new().digest_size, []
        while at < len(data):
            space, end = data.index(b" ", at), data.index(b"\0", at)
            found.append((data[at:space], data[space + 1:end], data[end + 1:end + 1 + width].hex()))
            at = end + 1 + width
        return found

    def below(self, tree: str, prefix: bytes) -> dict[bytes, tuple[bytes, str]]:
        """`path: (mode, object id)` of every file of the commit below `tree`."""
        files, left = {}, [(tree, prefix)]
        while left:
            oid, folder = left.pop()
            for mode, name, child in self.entries(oid):
                if mode == TREE:
                    left.append((child, folder + name + b"/"))
                else:
                    files[folder + name] = (mode, child)
        return files

    def is_content(self, data: bytes, oid: str) -> bool:
        if self.name_of(b"blob", data) == oid or (b"\r\n" in data and self.name_of(b"blob", data.replace(b"\r\n", b"\n")) == oid):
            return True
        pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:%s\nsize %d\n" % (
            hashlib.sha256(data).hexdigest().encode(), len(data))
        return self.name_of(b"blob", pointer) == oid


def top_of(repo: Repository, path: str) -> str:
    """The work tree that holds `path`: the folder of a real `.git` directory, in no other work tree of the workspace."""
    git_dir = repo.line("rev-parse", "--absolute-git-dir")
    top = os.path.realpath(os.path.dirname(git_dir))
    if os.path.basename(git_dir) != ".git" or os.path.islink(git_dir) or not os.path.isdir(git_dir):
        raise Differs(UNREADABLE)
    if os.path.normcase(os.path.realpath(repo.line("rev-parse", "--show-toplevel"))) != os.path.normcase(top):
        raise Differs(UNREADABLE)
    workspace, above = os.path.realpath(os.environ.get("GITHUB_WORKSPACE") or os.sep), top
    while above != workspace and os.path.dirname(above) != above:
        above = os.path.dirname(above)
        if os.path.lexists(os.path.join(above, ".git")):
            raise Differs(NESTED)
    return top


def check(repo: Repository, path: str, sha: str) -> None:
    top = top_of(repo, path)
    if repo.line("rev-parse", "--verify", "HEAD") != sha:
        raise Differs(ANOTHER)
    tree = repo.stored(sha, b"commit").split(b"\n", 1)[0].removeprefix(b"tree ").decode("ascii", "replace")
    inside, prefix = os.path.relpath(os.path.realpath(path), top), b""
    for part in [] if inside == os.curdir else os.fsencode(inside).split(os.fsencode(os.sep)):
        tree = next((oid for mode, name, oid in repo.entries(tree) if name == part and mode == TREE), "")
        prefix += part + b"/"
        if not tree:
            raise not_the_commits(prefix, "is no folder of the commit")
    files = repo.below(tree, prefix)

    index: dict[bytes, tuple[bytes, str]] = {}
    for record in repo.git("ls-files", "-z", "--stage", "--full-name", "--", ".").split(b"\0"):
        if record:
            meta, _, name = record.partition(b"\t")
            mode, oid, stage = meta.split(b" ")
            index[name] = (mode, oid.decode()) if stage == b"0" else (b"", "")
    for name in sorted(files.keys() | index.keys()):
        if files.get(name) != index.get(name):
            raise not_the_commits(name, "is changed, added or removed in git's index")
    for name in repo.git("ls-files", "-z", "--others", "--exclude-standard", "--full-name", "--", ".").split(b"\0"):
        if name:
            raise not_the_commits(name, "is untracked")
    root = os.fsencode(top)
    for own in OWN_FILES:
        name = prefix + b".spellwarden/" + own
        if name not in files and os.path.lexists(os.path.join(root, name)):
            raise not_the_commits(name, "is not in the commit, and the scanner reads it")

    for name, (mode, oid) in files.items():
        if mode == SUBMODULE:  # the scanner does not enter one
            continue
        full = os.path.join(root, name)
        try:
            if os.path.islink(full):
                same = mode == LINK and repo.is_content(os.fsencode(os.readlink(full)).replace(os.fsencode(os.sep), b"/"), oid)
            else:
                with open(full, "rb") as handle:
                    same = repo.is_content(handle.read(), oid)
        except FileNotFoundError:
            raise not_the_commits(name, "is removed") from None
        except OSError:
            raise not_the_commits(name, "cannot be read") from None
        if not same:
            raise not_the_commits(name, "is changed")


def main(path: str, sha: str) -> int:
    repo = None
    try:
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            raise Differs(ANOTHER)
        if not os.path.isdir(path):
            raise Differs(UNREADABLE)
        repo = Repository(path, sha)
        check(repo, path, sha)
    except Differs as cause:
        print(cause)
        return 1
    finally:
        if repo is not None:
            repo.close()
    print("same")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
