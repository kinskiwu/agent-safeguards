# Test doubles

Replace only what sits at a system boundary:

- external APIs and network calls;
- subprocesses such as `git`;
- time and randomness;
- the filesystem, when `tmp_path` will not do.

Never replace your own modules or internal collaborators.

## Pass the boundary in

Dependencies are injected (`conventions`, Design), so a test passes a fake. No `monkeypatch`, no `unittest.mock.patch`.

```python
def current_branch(run: Runner) -> str:
    return run(["git", "branch", "--show-current"]).strip()


def test_current_branch_strips_the_newline() -> None:
    assert current_branch(lambda args: "main\n") == "main"
```

## One function per operation

```python
@dataclass(frozen=True)
class Git:
    run: Runner

    def current_branch(self) -> str: ...
    def staged_paths(self) -> list[str]: ...
```

One function per operation keeps each fake to one return shape, with no branching inside the fake, and shows at a glance which operations a test uses.
