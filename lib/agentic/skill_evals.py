import hashlib
from pathlib import Path

from agentic import gitrange

RUNNER = "evals/run.py"
RUN_COMMAND = f"uv run --locked python {RUNNER} {{skill}}"
RESULT_FILE = "result.json"
HARNESSES = ("claude", "codex")


def content_hash(root: Path, skill: Path, suite: Path) -> str:
    return files_hash(root, suite / RESULT_FILE, skill, suite)


def suite_hash(root: Path, suite: Path) -> str:
    return files_hash(root, suite / RESULT_FILE, suite)


def files_hash(root: Path, result: Path, *folders: Path) -> str:
    # Tracked and new unignored files: what the next commit holds.
    listed = gitrange.git(
        root,
        *("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--"),
        *map(str, folders),
    )
    paths = sorted({path for path in listed.split("\0") if path})

    digest = hashlib.sha256()
    for path in paths:
        file = root / path
        if file == result or not file.is_file():
            continue
        content = file.read_bytes()
        digest.update(f"{path}\0{len(content)}\0".encode())
        digest.update(content)
    return digest.hexdigest()


def symlinks(root: Path, *folders: Path) -> list[str]:
    # The hash reads files only; a run copies a link's target too.
    found = (path for folder in folders for path in folder.rglob("*") if path.is_symlink())
    return sorted(str(path.relative_to(root)) for path in found)
