# 0001: Keep the shell reader in the standard library

Status: Accepted. The guard freeze in [0004](0004-freeze-guard-scope.md) keeps this parser.

## Context

The guards in `guards/impl/` read the text of a Bash tool call and decide whether to block it. They call `lib/agentic/shellscan.py`. That module has 1,512 lines, uses `shlex`, and exposes `simple_commands`, `shell_tokens`, `git_calls` and `UnreadableCommandError`.

A review flagged the reader as risky. Decision D13 in `docs/plans/harden-guards.md` asks whether a maintained package should replace it.

The reader has three jobs.

- **Lexing.** It splits words, tracks quotes and nesting, finds heredocs, backticks, `$(...)`, `$'...'` and comments. About 60% of the lines do this.
- **Meaning.** It follows `sh -c`, `eval`, `xargs`, `printf ... | sh`, `git` options and `trap` into the commands they run. About 40% of the lines do this.
- **Refusal.** It raises `UnreadableCommandError` when it cannot read a command, and the guard blocks it.

Three rules bind any replacement.

- Anything a consuming repo runs uses only the Python standard library (`AGENTS.md`). Guards run under the user's `python3` with no virtual environment.
- A guard must fail closed on any doubt about what a command runs.
- A guard call must finish well inside the 10-second hook timeout.

`guards/tests/cases.py` holds 950 Bash commands, 689 of them unique. Many are deliberately hostile inputs, such as `$'ma\x69n'`, unbalanced quotes inside `$(...)` and heredocs fed to `sh`.

## Options

### Option A: bashlex

- **Release and activity.** Version 0.18, uploaded 2023-01-18. The last commit is dated 2024-04-08. [PyPI](https://pypi.org/project/bashlex/), [repo](https://github.com/idank/bashlex).
- **Licence.** GPL-3.0 (GPLv3+ on PyPI). The kit ships to other repos, so a GPL import is a licence question for every consumer.
- **Footprint.** Pure Python, one 70 KB wheel. It is still a third-party package, so it breaks the stdlib-only rule.
- **Design.** A Python port of the parser inside GNU bash. [README](https://github.com/idank/bashlex).
- **Known gaps.** Open issues include `$'...'` quoting ([#60](https://github.com/idank/bashlex/issues/60)), `[[ ]]` ([#96](https://github.com/idank/bashlex/issues/96)), arithmetic commands ([#68](https://github.com/idank/bashlex/issues/68)), arrays ([#84](https://github.com/idank/bashlex/issues/84)), quoted heredoc delimiters ([#99](https://github.com/idank/bashlex/issues/99)) and commands after a newline inside `$(...)` reported as silently dropped from the tree ([#104](https://github.com/idank/bashlex/issues/104)). If true, the last one is a fail-open bug.
- **Probe.** It raised on 119 of the 689 unique guard commands. It raised on valid input such as `case`, `[[ ]]`, `$(( ))`, arrays, extglobs and a quoted-delimiter heredoc.

### Option B: tree-sitter with tree-sitter-bash

- **Release and activity.** `tree-sitter` 0.27.0 on 2026-11-23, [PyPI](https://pypi.org/project/tree-sitter/). `tree-sitter-bash` 0.25.1 on 2025-12-02, [PyPI](https://pypi.org/project/tree-sitter-bash/), [releases](https://github.com/tree-sitter/tree-sitter-bash/releases). The grammar repo took commits as late as 2026-09-13 and has 105 open issues.
- **Licence.** MIT for both.
- **Footprint.** Two compiled packages. There are `tree-sitter` wheels for CPython 3.11 to 3.15 on macOS, Linux and Windows, plus a `cp310-abi3` wheel of the grammar. About 1.8 MB installed. A platform without a wheel needs a C compiler.
- **Design.** A grammar made for editors. It recovers from errors and returns a tree with `ERROR` nodes instead of raising. A guard must test `root_node.has_error` to fail closed.
- **Known gaps.** Open issues include heredoc delimiter matching ([#367](https://github.com/tree-sitter/tree-sitter-bash/issues/367)), a heredoc after a pipe ([#366](https://github.com/tree-sitter/tree-sitter-bash/issues/366)), `<>` redirects ([#352](https://github.com/tree-sitter/tree-sitter-bash/issues/352)), extglobs ([#313](https://github.com/tree-sitter/tree-sitter-bash/issues/313)), Bash 5.3 command substitution ([#301](https://github.com/tree-sitter/tree-sitter-bash/issues/301)) and a segfault on a five-byte input ([#337](https://github.com/tree-sitter/tree-sitter-bash/issues/337)).
- **Probe.** It flagged 25 of the 689 unique guard commands as errors. It parsed heredocs, `$'...'`, backticks, process substitution, `[[ ]]`, `case`, arithmetic and arrays. It flagged extglobs and the Bash 5.3 `${ cmd; }` form. A 180 KB script parsed in 0.024 s.
- **Disagreement with Bash.** On `cat <<EOF` with a body line `EOFX`, tree-sitter ends the heredoc early and reports the next line as a command. Bash treats it as body. The tree carried an `ERROR` node, so a guard that checks `has_error` refuses it.

### Option C: mvdan/sh (shfmt)

- **Release and activity.** Version 3.15.0, 2026-12-01. Five releases since 2026-03-09. 9,272 stars. [Releases](https://github.com/mvdan/sh/releases), [repo](https://github.com/mvdan/sh).
- **Licence.** BSD-3-Clause.
- **Footprint.** A Go library. A guard would run the `shfmt` binary, which is 3.5 MB per platform and ships as release assets for macOS, Linux and Windows. `shfmt --to-json` prints the syntax tree. [README](https://github.com/mvdan/sh#shfmt). PyPI has `shfmt-py` 4.3.0, a third-party wheel that bundles shfmt 3.15.0, [PyPI](https://pypi.org/project/shfmt-py/).
- **Design.** A full parser for POSIX shell, Bash, Zsh and mksh. It exits non-zero on a syntax error, so it fails closed without extra work.
- **Known gaps.** Its README lists one caveat: Bash associative-array indexes need quotes. It does not expand variables or follow `eval`.
- **Probe.** It rejected 14 of the 689 unique guard commands. It accepted heredocs, `$'...'`, `[[ ]]`, `case`, arithmetic, arrays, extglobs and `${ cmd; }`. It rejected an unterminated quote and accepted an unterminated heredoc. Each call costs one process spawn, about 3 ms here.
- **Fit.** The binary is not standard library, and the guard would have to find or download it per platform.

### Option D: other packages

- **Oils (`osh`).** Apache-2.0 per its [LICENSE.txt](https://github.com/oils-for-unix/oils/blob/master/LICENSE.txt). Version 0.38.0 on [oils.pub](https://oils.pub/release/latest/). It has no PyPI package and builds from a C++ tarball, so it cannot ship to a user's machine as a plain dependency.
- **ShellCheck.** GPL-3.0 and Haskell. It is a linter, not a library. [Repo](https://github.com/koalaman/shellcheck).
- **`tree-sitter-language-pack`.** MIT, 3 MB wheels, 426 grammars, with the same Bash grammar as option B. [PyPI](https://pypi.org/project/tree-sitter-language-pack/).
- **`bashparse`.** An empty placeholder on PyPI.

### Option E: keep `shellscan.py`

Keep the module. Harden it through the stacked fixes in `docs/plans/harden-guards.md`.

## Evidence from the probe

A throwaway script ran the 689 unique Bash commands from `guards/tests/cases.py` through bashlex, tree-sitter-bash and shfmt, installed in a temporary Python 3.14 virtual environment. A second script compared each parser with Bash 5.3.9 on ten heredoc and quoting cases. Neither script is in the repo.

| Parser | Rejected or flagged | Notes |
|---|---|---|
| bashlex 0.18 | 119 of 689 | Raises on valid `case`, `[[ ]]`, `$(( ))`, arrays, extglobs. |
| tree-sitter-bash 0.25.1 | 25 of 689 | Needs a `has_error` check. Flags extglobs and `${ cmd; }`. |
| shfmt 3.15.0 | 14 of 689 | Exits non-zero on error. One process per call. |

A rejection of a hostile case is the correct fail-closed result, so these counts are not error rates. The valid-input failures of bashlex are real gaps.

In the ten-case Bash comparison, no parser that returned a tree missed a command that Bash runs. Tree-sitter-bash disagreed on heredoc end markers, in the over-blocking direction, and marked the tree as an error.

## Decision

**Keep `lib/agentic/shellscan.py` and add no runtime dependency.**

- **The rule decides it.** Every candidate that parses Bash well is compiled or a Go binary. bashlex is pure Python but breaks on common syntax, has a reported fail-open bug and carries GPL-3.0.
- **A parser replaces about 60% of the module.** The `sh -c`, `eval`, `xargs`, `printf | sh` and `git` option logic stays. The guards would also need their own word unquoting, because a tree holds raw text such as `$'ma\x69n'`.
- **Fail-closed behaviour is the guards' own contract.** A replacement changes how every refusal is reached, and the 950 cases would have to prove parity.
- **Editor parsers are tolerant by design.** Tree-sitter returns a tree for broken input, and its open issues include heredoc and redirect mis-parses.

Use the maintained parsers as a test oracle instead. The probe above shows the method.

- Add a dev-only test that runs the `guards/tests/cases.py` commands through tree-sitter-bash or shfmt and Bash itself. Dev tools run through `uv run --locked`, so the rule allows this.
- Flag each command where the oracle sees a command that `shellscan.py` does not.

This is a separate change, and the plan in `docs/plans/harden-guards.md` does not include it.

## Consequences

- **Kept.** The guards stay stdlib-only and need no install step, no wheel per platform and no binary download.
- **Kept.** The hand-written reader stays the guards' largest risk. Its fixes stay in the stacked PRs.
- **Gained.** If the oracle test lands, a reader bug that Bash and a maintained parser both disagree with shows up in CI, not in a review.
- **Cost.** The kit keeps maintaining 1,512 lines of lexing code.

## What would change the decision

- The stdlib-only rule is relaxed, for example by vendoring a parser or installing one in a managed environment. Then tree-sitter-bash or shfmt becomes the first choice, and shfmt fits fail-closed best.
- A pure-Python Bash parser appears under a permissive licence with `$'...'`, heredocs, `[[ ]]` and arithmetic, and a current release.
- The oracle test keeps finding reader bugs that the stacked fixes do not close. That shows the lexing layer cannot be hardened in place.
