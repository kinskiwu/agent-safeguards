import time

import pytest
from agentic.shellscan import (
    UnreadableCommandError,
    git_calls,
    shell_commands,
    shell_tokens,
    simple_commands,
)

TIME_LIMIT_SECONDS = 2


def test_tokens_expose_paths_inside_options_and_refs() -> None:
    tokens = shell_tokens(
        "docker run --env-file=.env app && git show HEAD@{1}:keys.json >out <id_rsa"
    )

    assert tokens == (
        "docker",
        "run",
        "--env-file",
        ".env",
        "app",
        "git",
        "show",
        "HEAD@{1}",
        "keys.json",
        "out",
        "id_rsa",
    )


@pytest.mark.parametrize(
    ("command", "commands", "git_subcommands"),
    [
        pytest.param(
            "bash -c 'git commit'",
            [("bash", "-c", "git commit"), ("git", "commit")],
            ["commit"],
            id="bash-c",
        ),
        pytest.param(
            "/bin/sh -c \"zsh -c 'git push'\"",
            [("/bin/sh", "-c", "zsh -c 'git push'"), ("zsh", "-c", "git push"), ("git", "push")],
            ["push"],
            id="nested-wrappers",
        ),
        pytest.param(
            "bash -lc 'git push'",
            [("bash", "-lc", "git push"), ("git", "push")],
            ["push"],
            id="bash-lc",
        ),
        pytest.param(
            "sh -c -e 'git push'",
            [("sh", "-c", "-e", "git push"), ("git", "push")],
            ["push"],
            id="options-after-c",
        ),
        pytest.param("bash -x deploy.sh", [("bash", "-x", "deploy.sh")], [], id="bash-without-c"),
        pytest.param(
            "bash --norc deploy.sh", [("bash", "--norc", "deploy.sh")], [], id="long-option-with-c"
        ),
        pytest.param("(git commit)", [("git", "commit")], ["commit"], id="subshell"),
        pytest.param(
            "echo $(git push)", [("echo", "$"), ("git", "push")], ["push"], id="dollar-paren"
        ),
        pytest.param("echo `git push`", [("echo",), ("git", "push")], ["push"], id="backticks"),
        pytest.param(
            "gh api -f sha=`git rev-parse HEAD`",
            [("gh", "api", "-f", "sha="), ("git", "rev-parse", "HEAD")],
            ["rev-parse"],
            id="backticks-add-no-word",
        ),
        pytest.param("git push 2>/dev/null", [("git", "push")], ["push"], id="stderr-redirect"),
        pytest.param(
            "git push origin main 2>&1",
            [("git", "push", "origin", "main")],
            ["push"],
            id="fd-duplication",
        ),
        pytest.param(
            "git 2>&1 push >out <in &>all 1>&2 2>>log origin main | tail",
            [("git", "push", "origin", "main"), ("tail",)],
            ["push"],
            id="redirects-between-words",
        ),
        pytest.param(
            "git push 2 >out", [("git", "push", "2")], ["push"], id="spaced-number-is-a-word"
        ),
        pytest.param(
            "tee >(git push) 2>&1",
            [("tee",), ("git", "push")],
            ["push"],
            id="process-substitution",
        ),
        pytest.param(
            'echo "$(git push)"',
            [("echo", "$(git push)"), ("git", "push")],
            ["push"],
            id="quoted-dollar-paren",
        ),
        pytest.param(
            'echo "$(git push origin main 2>&1)" "$(cd 1 >&2 2>x)"',
            [
                ("echo", "$(git push origin main 2>&1)", "$(cd 1 >&2 2>x)"),
                ("git", "push", "origin", "main"),
                ("cd", "1"),
            ],
            ["push"],
            id="redirects-in-quoted-substitution",
        ),
        pytest.param(
            'echo "`git push`"',
            [("echo", "`git push`"), ("git", "push")],
            ["push"],
            id="quoted-backticks",
        ),
        pytest.param(
            "cd /tmp\ngit commit -m 'a\nb'",
            [("cd", "/tmp"), ("git", "commit", "-m", "a\nb")],
            ["commit"],
            id="newlines",
        ),
        pytest.param(
            "git -C repo \\\n  push",
            [("git", "-C", "repo", "push")],
            ["push"],
            id="line-continuation",
        ),
        pytest.param(
            "git commit -m \"$(cat <<'EOF'\nIt's done\nEOF\n)\"",
            [("git", "commit", "-m", "It's done")],
            ["commit"],
            id="heredoc-apostrophe",
        ),
        pytest.param(
            "git push -o '' \"&&\" \\; origin main && git status",
            [("git", "push", "-o", "", "&&", ";", "origin", "main"), ("git", "status")],
            ["push", "status"],
            id="quoted-operators-are-words",
        ),
        pytest.param(
            "echo $(cat <<-'EOF'\n\tit's  \"done\"\n\n\tEOF\n)",
            [("echo", "it's", '"done"')],
            [],
            id="unquoted-text-substitution",
        ),
        pytest.param(
            "eval 'git push' origin main",
            [("eval", "git push", "origin", "main"), ("git", "push", "origin", "main")],
            ["push"],
            id="eval-joins-words",
        ),
        pytest.param(
            "echo \"$(cat <<'EOF' | sh\ngit push\nEOF\n)\"",
            [
                ("echo", "$(cat <<'EOF' | sh\ngit push\nEOF\n)"),
                ("cat",),
                ("sh",),
                ("git", "push"),
                ("EOF",),
            ],
            ["push"],
            id="piped-heredoc-substitution",
        ),
        pytest.param(
            "curl http://x/#frag; git push",
            [("curl", "http://x/#frag"), ("git", "push")],
            ["push"],
            id="hash-in-word",
        ),
        pytest.param(
            "bash -c 'git push' 'git push'",
            [("bash", "-c", "git push", "git push"), ("git", "push")],
            ["push"],
            id="script-matched-by-position",
        ),
        pytest.param("g''it commit", [("git", "commit")], ["commit"], id="empty-quotes"),
        pytest.param("git $'commit'", [("git", "commit")], ["commit"], id="ansi-c-quotes"),
        pytest.param(
            "grep 'a$' f; git $'push' 'b\\c'",
            [("grep", "a$", "f"), ("git", "push", "b\\c")],
            ["push"],
            id="dollar-in-single-quotes",
        ),
        pytest.param(
            "git -C ../o -c user.name=x --no-pager commit",
            [("git", "-C", "../o", "-c", "user.name=x", "--no-pager", "commit")],
            ["commit"],
            id="global-options",
        ),
        pytest.param("/usr/bin/git push", [("/usr/bin/git", "push")], ["push"], id="git-path"),
        pytest.param(
            "git --config-env k=v push",
            [("git", "--config-env", "k=v", "push")],
            ["push"],
            id="config-env",
        ),
        pytest.param(
            "git --attr-source HEAD push",
            [("git", "--attr-source", "HEAD", "push")],
            ["push"],
            id="attr-source",
        ),
        pytest.param("GIT push", [("GIT", "push")], ["push"], id="upper-case-git"),
        pytest.param(
            "git add . && git commit; git push | cat",
            [("git", "add", "."), ("git", "commit"), ("git", "push"), ("cat",)],
            ["add", "commit", "push"],
            id="separators",
        ),
        pytest.param("echo git", [("echo", "git")], [], id="git-without-subcommand"),
        pytest.param("git -C", [("git", "-C")], [], id="git-option-without-value"),
        pytest.param(
            "FOO=/tmp/git git commit",
            [("FOO=/tmp/git", "git", "commit")],
            ["commit"],
            id="assignment-ending-in-git",
        ),
        pytest.param(
            "sudo -u git git push",
            [("sudo", "-u", "git", "git", "push")],
            ["git", "push"],
            id="git-as-an-option-value",
        ),
        pytest.param(
            "/tmp/q=1/git commit",
            [("/tmp/q=1/git", "commit")],
            ["commit"],
            id="git-path-with-equals",
        ),
        pytest.param(
            "git -C ../git push",
            [("git", "-C", "../git", "push")],
            ["push"],
            id="option-value-ending-in-git",
        ),
        pytest.param(
            "git clone https://example.com/org/git push",
            [("git", "clone", "https://example.com/org/git", "push")],
            ["clone", "push"],
            id="argument-ending-in-git",
        ),
        pytest.param(
            'echo "${(%):-%x}" # it\'s\ngit push origin main',
            [("echo", "${(%):-%x}"), ("git", "push", "origin", "main")],
            ["push"],
            id="zsh-flags-then-comment",
        ),
        pytest.param(
            "echo \"a $'b\\n' c\" && git status",
            [("echo", "a $'b\\n' c"), ("git", "status")],
            ["status"],
            id="ansi-c-inside-double-quotes",
        ),
        pytest.param(
            "git log 2>&1 | head -1; cat > notes.md <<'EOF'\nIt's done.\nEOF\ngit status",
            [("git", "log"), ("head", "-1"), ("cat",), ("git", "status")],
            ["log", "status"],
            id="text-heredoc-after-a-pipe",
        ),
    ],
)
def test_commands_and_git_subcommands(
    command: str, commands: list[tuple[str, ...]], git_subcommands: list[str]
) -> None:
    found = list(shell_commands(command))

    assert found == commands
    calls = [call for simple in simple_commands(command) for call in git_calls(simple)]
    assert [call.name for call in calls if call.name] == git_subcommands


@pytest.mark.parametrize(
    ("command", "message"),
    [
        pytest.param("git commit -m 'unfinished", "an unclosed quote", id="unbalanced"),
        pytest.param(
            'bash -c "git commit -m \'unfinished"', "an unclosed quote", id="wrapped-unbalanced"
        ),
        pytest.param("$'\\x67it' push", "backslash escapes", id="ansi-c-escapes"),
        pytest.param("echo done\\", "a backslash at the end", id="trailing-backslash"),
        pytest.param("git push origin $'ma\\x69n'", "backslash escapes", id="ansi-c-branch"),
        pytest.param("echo 'a$' $'a\\nb'", "backslash escapes", id="ansi-c-after-quotes"),
        pytest.param(
            "echo \"$(git push origin $'ma\\x69n')\"",
            "backslash escapes",
            id="ansi-c-in-double-quotes",
        ),
        pytest.param(
            "echo \"$(echo \"it's\")\" ; git push origin $'ma\\x69n' #'",
            "backslash escapes",
            id="ansi-c-after-quoted-substitution",
        ),
        pytest.param(
            "echo \"`echo \"it's\"`\" ; git push origin $'ma\\x69n' #'",
            "backslash escapes",
            id="ansi-c-after-quoted-backticks",
        ),
        pytest.param(
            "echo \"${x:-\"it's\"}\" ; git push origin $'ma\\x69n' #'",
            "backslash escapes",
            id="ansi-c-after-quoted-parameter",
        ),
        pytest.param(
            "echo hi # it's\ngit push origin $'ma\\x69n' #'",
            "backslash escapes",
            id="ansi-c-after-comment",
        ),
        pytest.param(
            "cat <<'EOF'\nit's\nEOF\ngit commit -m 'unfinished",
            "an unclosed quote",
            id="unbalanced-after-heredoc",
        ),
        pytest.param(
            "bash <<'EOF'\necho it's\ngit push origin main\nEOF",
            "an unclosed quote",
            id="unbalanced-heredoc-fed-to-shell",
        ),
        pytest.param(
            "cat <<'EOF'\nit's\nEOF \ngit push origin main",
            "an unclosed quote",
            id="unclosed-text-heredoc",
        ),
        pytest.param(
            "eval \"echo $'a\\nb'\"", "backslash escapes", id="ansi-c-in-double-quotes-eval-reads"
        ),
        pytest.param(
            "echo a | { cat; cat <<'EOF'\nit's\nEOF\n} | sh",
            "an unclosed quote",
            id="text-heredoc-in-a-piped-group",
        ),
        pytest.param(
            "source <(echo \"cat $'\\x2e'env\")",
            "backslash escapes",
            id="ansi-c-in-double-quotes-source-reads",
        ),
        pytest.param(
            ". <(printf %s \"cat $'\\x2e'env\")",
            "backslash escapes",
            id="ansi-c-in-double-quotes-dot-reads",
        ),
        pytest.param(
            "mkfifo p; sh < p & sleep 1; cat > p <<'EOF'\nit's\nEOF",
            "an unclosed quote",
            id="text-heredoc-after-a-background-reader",
        ),
        pytest.param(
            "{\necho a | cat; cat <<'EOF'\nit's\nEOF\n} | sh",
            "an unclosed quote",
            id="text-heredoc-in-a-group-opened-before",
        ),
        pytest.param(
            "(\ntrue | true; cat <<'EOF'\nit's\nEOF\n) | sh",
            "an unclosed quote",
            id="text-heredoc-in-a-subshell-opened-before",
        ),
        pytest.param(
            "for i in 1; do true | true; cat <<'EOF'\nit's\nEOF\ndone | sh",
            "an unclosed quote",
            id="text-heredoc-in-a-piped-loop",
        ),
        pytest.param(
            "if true; then\ntrue | true; cat <<'EOF'\nit's\nEOF\nfi | sh",
            "an unclosed quote",
            id="text-heredoc-in-a-piped-branch",
        ),
        pytest.param(
            "coproc sh; exec >&${COPROC[1]}; cat <<'EOF'\nit's\nEOF",
            "an unclosed quote",
            id="text-heredoc-after-an-exec-redirect",
        ),
    ],
)
def test_unreadable_quoting_raises(command: str, message: str) -> None:
    with pytest.raises(UnreadableCommandError, match=message):
        shell_tokens(command)


@pytest.mark.timing
def test_deep_quoted_substitutions_read_in_one_pass() -> None:
    depth = 1_000
    command = "echo " + '"$(echo ' * depth + "x" + ')"' * depth

    started = time.monotonic()
    commands = list(shell_commands(command))

    assert time.monotonic() - started < TIME_LIMIT_SECONDS
    assert ("echo", "x") in commands


def test_a_substitution_in_command_position_adds_no_empty_command() -> None:
    commands = list(simple_commands('`printf x`; echo "`printf y`"'))

    assert all(command.argv or command.targets for command in commands)


@pytest.mark.parametrize("body", ("print(len(set(b)-set(g)))", "x=1; set(a)"))
def test_set_call_is_the_builtin_only_to_a_shell(body: str) -> None:
    heredoc = f" <<'EOF'\n{body}\nEOF"

    assert ("set",) not in list(shell_commands("python3 -I -" + heredoc))
    assert ("set",) in list(shell_commands("bash -s" + heredoc))


def test_here_string_is_text_only_to_gh_pr_or_issue() -> None:
    here_string = " <<< 'git push origin main'"
    push = ("git", "push", "origin", "main")

    assert push not in list(shell_commands("gh pr comment 1 --body-file -" + here_string))
    assert push in list(shell_commands("gh repo view" + here_string))
    assert push in list(shell_commands("gh" + here_string))


def test_printed_text_is_read_while_shorter_than_the_command() -> None:
    printf = "printf 'git push origin main;%s' "
    push = ("git", "push", "origin", "main")

    assert push in list(shell_commands(printf + "a | sh"))
    # printf repeats its format for each argument.
    assert push not in list(shell_commands(printf + "a " * 100 + "| sh"))


def test_printed_text_read_stays_within_the_command() -> None:
    # printf repeats its format for each argument, so each of these
    # writes a third as much text as the whole command holds.
    count = 50
    printf = "printf 'echo " + "x" * count + "%s;' " + "a " * count
    command = 'bash -c "' + "; ".join(f"$({printf})" for _ in range(count)) + '"'

    commands = list(shell_commands(command))

    # Read in full, each printf would add `count` commands.
    assert len(commands) < count * count // 4
