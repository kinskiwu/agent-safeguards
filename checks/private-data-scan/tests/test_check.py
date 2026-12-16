from pathlib import Path

import pytest
from support import KIT_ROOT, GitRepoFactory, load_script, run_script

CHECK = KIT_ROOT / "checks/private-data-scan/check"
CANARY = "-".join(("private-data-scan", "canary"))
EMPTY_LABELS = " or ".join("@".join(("x", domain)) for domain in (".env", "a..b"))
CLEAN = """# Notes

Docs: https://developer.okta.com/docs and https://your-org.okta.com/admin.
CI runs in /home/runner/work, not /Users/<you>/; tests mail t@t.test, not {empty_labels}.
Tenant suffixes such as `.okta.com` stay; so do `gh api -F query=@merge.graphql`,
`git show HEAD@{1}:keys.json`, `o@x`, `@pytest.mark.parametrize` and `react@18.3.1`.
""".replace("{empty_labels}", EMPTY_LABELS)


def test_clean_repo_passes(git_repo: GitRepoFactory) -> None:
    paths = ["/".join(("src", "home", "index.tsx")), "@".join(("img/logo", "2x.png"))]
    repo = git_repo({"notes.md": CLEAN} | dict.fromkeys(paths, ""))

    result = run_script(
        CHECK, cwd=repo.path, env=repo.env | {"AGENTIC_PORTABILITY_DENYLIST": CANARY}
    )

    assert result.returncode == 0, result.stdout
    assert result.stdout.startswith("private-data-scan PASS ")


def appended(line: str) -> dict[str, str]:
    return {"notes.md": f"{CLEAN}{line}\n"}


HOME_PATH = "/".join(("", "Users", "alice", "repo"))
LINK = "symlink to "


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param(appended(f"cd {HOME_PATH}"), ["notes.md:7: home path"], id="home-path"),
        pytest.param(
            appended(f"Mail <{'@'.join(('alice', 'acme.co'))}>."),
            ["notes.md:7: email address"],
            id="email",
        ),
        pytest.param(
            appended(f"https://{'.'.join(('acme', 'okta', 'com'))}/admin"),
            ["notes.md:7: tenant host"],
            id="okta",
        ),
        pytest.param(
            appended(f"({'.'.join(('Acme', 'JamfCloud', 'com'))})"),
            ["notes.md:7: tenant host"],
            id="jamf",
        ),
        pytest.param(
            appended(f"`{'.'.join(('acme', 'slack', 'com'))}`"),
            ["notes.md:7: tenant host"],
            id="slack",
        ),
        pytest.param(
            appended(f"skills/{CANARY.upper()}-onboarding"),
            ["notes.md:7: denylist term"],
            id="canary",
        ),
        pytest.param(
            {f"skills/{CANARY}/SKILL.md": f"cd {HOME_PATH}\n"},
            ["tracked file 2: denylist term", "tracked file 2:1: home path"],
            id="canary-in-path",
        ),
        pytest.param({"link": f"{LINK}{HOME_PATH}"}, ["link:1: home path"], id="symlink"),
        pytest.param(
            appended(f"PATH=/home/runner/bin:{HOME_PATH.replace('Users', 'home')}"),
            ["notes.md:7: home path"],
            id="second-home-path",
        ),
        pytest.param(
            {"notes.md": f"{CLEAN}a\x0cb\n{HOME_PATH}\n"},
            ["notes.md:8: home path"],
            id="form-feed",
        ),
    ],
)
def test_findings(git_repo: GitRepoFactory, files: dict[str, str], expected: list[str]) -> None:
    links = {
        path: text.removeprefix(LINK) for path, text in files.items() if text.startswith(LINK)
    }
    repo = git_repo({"notes.md": CLEAN} | {p: t for p, t in files.items() if p not in links})
    for path, target in links.items():
        (repo.path / path).symlink_to(target)
    if links:
        repo.commit({}, "Add links")

    found = list(load_script(CHECK).findings(repo.path, (CANARY,)))

    assert found == expected


@pytest.mark.parametrize(
    ("variable", "file", "detail"),
    [
        pytest.param(None, None, "error: DenylistError: no denylist", id="missing"),
        pytest.param(
            "", CANARY, "error: DenylistError: the denylist is empty", id="empty-variable"
        ),
        pytest.param(
            None, "# terms\n\n", "error: DenylistError: the denylist is empty", id="empty-file"
        ),
        pytest.param(None, f"# terms\n  {CANARY.upper()}  \n", "1 finding", id="file-source"),
    ],
)
def test_denylist_fails_closed(
    git_repo: GitRepoFactory, variable: str | None, file: str | None, detail: str
) -> None:
    repo = git_repo({"notes.md": CLEAN, "skills.md": f"{CANARY}\n" if variable is None else ""})
    if file is not None:
        denylist = Path(repo.env["HOME"], ".config/agent-safeguards/portability-denylist.txt")
        denylist.parent.mkdir(parents=True)
        denylist.write_text(file)
    env = repo.env if variable is None else repo.env | {"AGENTIC_PORTABILITY_DENYLIST": variable}

    result = run_script(CHECK, cwd=repo.path, env=env)

    assert result.returncode == 1
    assert detail in result.stdout
    assert CANARY not in result.stdout
