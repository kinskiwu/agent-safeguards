# 0004: Freeze the guards and change them only from real sessions

Status: Accepted.

## Context

Most of the kit's fix commits touched `guards/`. They came from a review that reproduced bypasses on fixtures, and the [threat model](../threat-model.md) puts many of those out of scope. `LEARNED_CASES` in `guards/tests/cases.py` was empty, so no fix came from a real session.

Real sessions showed the opposite problem. Most `no-main-push` blocks in consumer repos were unjudged: the guard could not read the command. Two parser misreads caused most of them.

## Options

- **Keep hardening.** Each reproduced bypass gets a fix. The guards keep growing against threats the threat model accepts.
- **Warn instead of block on unreadable commands.** Fewer false blocks, but an unreadable command may be a secret read or IaC write. No server control covers those.
- **Delete script, recipe and runner reading.** Less code, but these alone catch `make apply`, `just deploy` and `mise exec -- terraform apply`.
- **Freeze, with targeted fixes.** Fix the two misreads, delete only rare chasing, and admit new behavior only from real cases.

## Decision

**Freeze guard behavior. Fix the two parser false blocks, delete alias and `cd` chasing, and keep blocking.**

- `lib/agentic/shellscan.py` reads `$'` inside double quotes as text. It also reads a heredoc after a pipe in an earlier chained command as text.
- `no-iac-mutation` no longer expands shell aliases defined in the command. `no-secret-read` no longer follows a `cd` into a folder the shell builds.
- Git-config alias resolution, literal `cd` tracking, script and recipe reading, and runner reading stay.
- `.agent-safeguards.toml` lists `guards/`, `checks/`, `ci/`, `evals/` and `lib/` in `protected_paths`. A change there ships in its own PR, with only its Markdown docs.
- New guard behavior needs a learned case from a real session. `harness/mine-sessions` proposes cases, and the owner runs `guards/learn-case`.

The [threat model](../threat-model.md) states the freeze rule and lists the deleted chasing as accepted limits. [0001](0001-shell-parser.md) keeps the hand-written parser that these fixes change.

## Consequences

- **Gained.** Guard changes follow blocks that cost real sessions, so effort goes where friction is.
- **Gained.** `LEARNED_CASES` holds the two parser cases, and every later case must pass beside them.
- **Kept.** Unreadable commands still block. The guards still fail closed.
- **Cost.** A bypass that no session has hit stays open until one does.
- **Cost.** A learned case copies a command into a public file. The owner rewrites each one in a generic form first.

## What would change the decision

- The miner shows a guard path behind most false blocks with no matching catch. Then that path is a candidate for deletion.
- A server-side control covers IaC writes and secret reads. Then warning on unreadable commands becomes safe.
