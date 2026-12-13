import pytest
from agentic import hookinput
from agentic.hookinput import Kind
from support import hook_payload

PATCH = "\n".join(
    (
        "*** Begin Patch",
        "*** Add File: docs/new.md",
        "+hello",
        "*** Update File: src/app.py",
        "*** Move to: src/main.py",
        "@@",
        "-old",
        "+new",
        "*** Delete File: .env",
        "*** End Patch",
    )
)


@pytest.mark.parametrize(
    ("tool_name", "tool_input", "expected"),
    [
        pytest.param(
            "Bash", {"command": "git status"}, (Kind.SHELL, "git status", (), ""), id="bash"
        ),
        pytest.param(
            "apply_patch",
            {"command": PATCH},
            (Kind.FILE, "", ("docs/new.md", "src/app.py", "src/main.py", ".env"), ""),
            id="apply-patch",
        ),
        pytest.param(
            "apply_patch",
            {"command": "*** Begin Patch\r\n  *** Delete File: .env\r\n*** End Patch"},
            (Kind.FILE, "", (".env",), ""),
            id="apply-patch-indented-crlf",
        ),
        pytest.param(
            "Read", {"file_path": "/r/a.py"}, (Kind.FILE, "", ("/r/a.py",), ""), id="read"
        ),
        pytest.param(
            "Edit", {"file_path": "/r/a.py"}, (Kind.FILE, "", ("/r/a.py",), ""), id="edit"
        ),
        pytest.param(
            "Write", {"file_path": "/r/a.py"}, (Kind.FILE, "", ("/r/a.py",), ""), id="write"
        ),
        pytest.param(
            "NotebookEdit",
            {"notebook_path": "/r/n.ipynb"},
            (Kind.FILE, "", ("/r/n.ipynb",), ""),
            id="notebook-edit",
        ),
        pytest.param(
            "Grep", {"pattern": "TODO", "path": "src"}, (Kind.FILE, "", ("src",), ""), id="grep"
        ),
        pytest.param("Grep", {"pattern": "TODO"}, (Kind.FILE, "", (), ""), id="grep-no-path"),
        pytest.param(
            "Grep", {"pattern": "TODO", "path": ""}, (Kind.FILE, "", (), ""), id="grep-empty-path"
        ),
        pytest.param("Glob", {"pattern": "**/*.py"}, (Kind.FILE, "", (), ""), id="glob"),
        pytest.param("Grep", {"pattern": " "}, (Kind.FILE, "", (), ""), id="grep-space-pattern"),
        pytest.param(
            "Glob",
            {"pattern": "*.py", "path": "src"},
            (Kind.FILE, "", ("src",), ""),
            id="glob-path",
        ),
        pytest.param(
            "Artifact",
            {
                "file_path": "page.html",
                "file_paths": ["a.png"],
                "files": {"b.js": "src/b.js", "c.css": {"from": "/r/c.css"}, "d.js": None},
            },
            (
                Kind.FILE,
                "",
                ("page.html", "a.png", "b.js", "src/b.js", "c.css", "/r/c.css", "d.js"),
                "",
            ),
            id="artifact",
        ),
        pytest.param(
            "Artifact",
            {"files": [{"path": "a.md"}, {"path": "/r/b.md"}], "root": "site"},
            (Kind.FILE, "", ("site", "site/a.md", "/r/b.md"), ""),
            id="artifact-file-list-under-root",
        ),
        pytest.param(
            "Artifact",
            {
                "files": {
                    "lib.js": {"artifact": "https://claude.ai/code/artifact/1", "path": "x.js"}
                }
            },
            (Kind.FILE, "", ("lib.js", "x.js"), ""),
            id="artifact-copied-file",
        ),
        pytest.param(
            "Artifact", {"action": "list", "limit": 5}, (Kind.FILE, "", (), ""), id="artifact-list"
        ),
        pytest.param(
            "Artifact",
            {"action": "read", "path": "a.md", "paths": ["b/c.md"], "out_dir": "/r"},
            (Kind.FILE, "", ("/r", "/r/a.md", "/r/b/c.md"), ""),
            id="artifact-read-saves",
        ),
        pytest.param(
            "Artifact",
            {"action": "read", "path": "a.md"},
            (Kind.FILE, "", (), ""),
            id="artifact-read-default-folder",
        ),
        pytest.param(
            "SendUserFile",
            {"files": ["/r/a.md", "b.png"], "caption": "Report"},
            (Kind.FILE, "", ("/r/a.md", "b.png"), ""),
            id="send-user-file",
        ),
        pytest.param(
            "mcp__github__merge_pull_request", {}, (Kind.MCP, "", (), "github"), id="mcp"
        ),
        pytest.param(
            "mcp__plugin_kit_chat__send_message",
            {"channel": "C1"},
            (Kind.MCP, "", (), "plugin_kit_chat"),
            id="mcp-plugin-server",
        ),
        pytest.param(
            "mcp__a__b__send", {}, (Kind.MCP, "", (), "a__b"), id="mcp-double-underscore"
        ),
    ],
)
def test_each_harness_tool_parses(
    tool_name: str, tool_input: dict[str, object], expected: tuple[Kind, str, tuple[str, ...], str]
) -> None:
    parsed = hookinput.parse(hook_payload(tool_name, tool_input))

    assert (parsed.kind, parsed.command, parsed.paths, parsed.server) == expected
    assert parsed.tool_name == tool_name
    assert parsed.tool_input == tool_input


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("{not json", id="not-json"),
        pytest.param("[]", id="not-an-object"),
        pytest.param('{"tool_input": {}}', id="no-tool-name"),
        pytest.param('{"tool_name": 7, "tool_input": {}}', id="tool-name-not-string"),
        pytest.param('{"tool_name": "Bash"}', id="no-tool-input"),
        pytest.param('{"tool_name": "Bash", "tool_input": []}', id="tool-input-not-object"),
        pytest.param(hook_payload("Bash", {}), id="bash-no-command"),
        pytest.param(hook_payload("Bash", {"command": ["git", "push"]}), id="bash-command-list"),
        pytest.param(hook_payload("Read", {}), id="read-no-path"),
        pytest.param(hook_payload("Read", {"file_path": ""}), id="read-empty-path"),
        pytest.param(hook_payload("Write", {"file_path": 3}), id="write-path-not-string"),
        pytest.param(
            hook_payload("NotebookEdit", {"file_path": "n.ipynb"}), id="notebook-no-path"
        ),
        pytest.param(hook_payload("Grep", {"path": "src"}), id="grep-no-pattern"),
        pytest.param(hook_payload("Glob", {"pattern": "*", "path": 1}), id="glob-path-not-string"),
        pytest.param(hook_payload("apply_patch", {}), id="patch-no-command"),
        pytest.param(
            hook_payload("apply_patch", {"command": "*** Begin Patch\n*** End Patch"}),
            id="patch-no-files",
        ),
        pytest.param(
            hook_payload("apply_patch", {"command": "*** Add File: \n+x"}), id="patch-empty-path"
        ),
        pytest.param(hook_payload("mcp__github", {}), id="mcp-no-tool"),
        pytest.param(hook_payload("mcp____send", {}), id="mcp-no-server"),
        pytest.param(hook_payload("mcp__chat__", {}), id="mcp-empty-tool"),
        pytest.param(hook_payload("WebFetch", {"url": "https://example.com"}), id="unknown-tool"),
        pytest.param("[" * 100_000, id="nested-too-deep"),
        pytest.param(
            '{"tool_name": "Bash", "tool_input": {"command": "ls", "n": ' + "1" * 5_000 + "}}",
            id="integer-too-long",
        ),
        pytest.param(hook_payload("Grep", {"pattern": ""}), id="grep-empty-pattern"),
        pytest.param(
            hook_payload("Grep", {"pattern": "K", "glob": [".env"]}), id="grep-list-glob"
        ),
        pytest.param(hook_payload("Bash", {"command": "  "}), id="bash-blank-command"),
        pytest.param(hook_payload("Write", {"file_path": " \t"}), id="write-blank-path"),
        pytest.param(hook_payload("Artifact", {"file_path": ""}), id="artifact-empty-path"),
        pytest.param(
            hook_payload("Artifact", {"file_paths": "a.png"}), id="artifact-paths-string"
        ),
        pytest.param(
            hook_payload("Artifact", {"file_paths": ["a.png", 3]}), id="artifact-path-number"
        ),
        pytest.param(hook_payload("Artifact", {"files": "a.js"}), id="artifact-files-string"),
        pytest.param(hook_payload("Artifact", {"files": [3]}), id="artifact-file-number"),
        pytest.param(
            hook_payload("Artifact", {"files": [{"from": "a.js"}]}), id="artifact-list-no-path"
        ),
        pytest.param(
            hook_payload("Artifact", {"files": {"a.js": 3}}), id="artifact-source-number"
        ),
        pytest.param(
            hook_payload("Artifact", {"files": {"a.js": {"source": "a.js"}}}),
            id="artifact-no-source",
        ),
        pytest.param(
            hook_payload("Artifact", {"files": {"a.js": {"from": ["a.js"]}}}),
            id="artifact-from-list",
        ),
        pytest.param(
            hook_payload("Artifact", {"files": {"a.js": "a.js"}, "root": 1}),
            id="artifact-root-number",
        ),
        pytest.param(
            hook_payload("Artifact", {"path": "a.md", "out_dir": 3}), id="artifact-out-dir-number"
        ),
        pytest.param(
            hook_payload("Artifact", {"path": "", "out_dir": "/r"}), id="artifact-read-empty-path"
        ),
        pytest.param(
            hook_payload("Artifact", {"path": ["a.md"], "out_dir": "/r"}),
            id="artifact-read-path-list",
        ),
        pytest.param(
            hook_payload("Artifact", {"paths": "a.md", "out_dir": "/r"}),
            id="artifact-read-paths-string",
        ),
        pytest.param(
            hook_payload("Artifact", {"paths": [], "out_dir": "/r"}),
            id="artifact-read-no-paths",
        ),
        pytest.param(
            hook_payload("Artifact", {"paths": ["a.md", None], "out_dir": "/r"}),
            id="artifact-read-path-null",
        ),
        pytest.param(hook_payload("SendUserFile", {}), id="send-no-files"),
        pytest.param(hook_payload("SendUserFile", {"files": []}), id="send-empty-files"),
        pytest.param(hook_payload("SendUserFile", {"files": "/r/a.md"}), id="send-files-string"),
        pytest.param(hook_payload("SendUserFile", {"files": [""]}), id="send-blank-file"),
    ],
)
def test_unreadable_input_raises(text: str) -> None:
    with pytest.raises(hookinput.HookInputError):
        hookinput.parse(text)
