import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

BASE_REF_VARIABLE = "AGENTIC_BASE_REF"
REMOTE_HEAD = "refs/remotes/origin/HEAD"


class GitError(Exception):
    pass


@dataclass(frozen=True)
class Commit:
    sha: str
    message: str


def base_commit(root: Path, environ: Mapping[str, str], default_branch: str) -> str:
    return merge_base(root, base_ref(root, environ, default_branch))


def base_ref(root: Path, environ: Mapping[str, str], default_branch: str) -> str:
    # An unresolvable named base raises: falling back would judge the
    # branch against a base CI never named.
    named = environ.get(BASE_REF_VARIABLE)
    if named:
        return named

    local = f"refs/heads/{default_branch}"
    for ref in (REMOTE_HEAD, local):
        if exists(root, ref):
            return ref
    raise GitError(f"no base ref: set ${BASE_REF_VARIABLE}, origin/HEAD or {local}")


def commits(root: Path, base: str) -> list[Commit]:
    log = git(
        root, "log", "--no-show-signature", "--reverse", "-z", "--format=%H%n%B", f"{base}..HEAD"
    )
    records = (record.partition("\n") for record in log.split("\0") if record)
    return [Commit(sha, message.rstrip("\n")) for sha, _, message in records]


def changed_files(root: Path, base: str) -> list[str]:
    # A gate file moved off a protected path still counts as changed.
    # diff.relative would drop changes outside the current folder.
    listed = git(root, "diff", "--name-only", "--no-renames", "--no-relative", "-z", base, "HEAD")
    return [path for path in listed.split("\0") if path]


def file_at(root: Path, ref: str, path: str) -> bytes | None:
    """Read a root-relative file at ref, or None if ref lacks it."""
    if not git(root, "ls-tree", "--full-tree", ref, "--", path):
        return None

    result = subprocess.run(
        ["git", "-C", str(root), "cat-file", "blob", f"{ref}:{path}"], capture_output=True
    )
    if result.returncode != 0:
        raise GitError(f"cannot read {path} at {ref}")
    return result.stdout


def merge_base(root: Path, ref: str) -> str:
    return git(root, "merge-base", "HEAD", ref).strip()


def top_level(root: Path) -> Path:
    return Path(git(root, "rev-parse", "--show-toplevel").removesuffix("\n"))


def exists(root: Path, ref: str) -> bool:
    found = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", ref], capture_output=True
    )
    return found.returncode == 0


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout
