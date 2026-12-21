---
name: retro
description: "Conduct a retrospective on the current session and recent sessions."
disable-model-invocation: true
---

Adapted from Matt Pocock's `retro` skill (see `UPSTREAM`). Every candidate is a proposed edit to the `conventions` skill or `AGENTS.md`.

The user has asked for a **retrospective**. You are suggesting improvements to the coding agent's **environment** to improve future runs.

## Steps

1. Call the Skill tool with `writing-for-agents` for the writing style guide.

2. Gather evidence from the current session, which is in your context, and from the session miner's counts across recent sessions:
   - Check that `~/.config/agent-safeguards/learn.toml` exists and its `include` list names this repo's folder. If not, the miner prints zeros; say so, ask the user to add the repo, and use the current session alone.
   - Run `python3 <kit>/harness/mine-sessions --since <date>`, where `<date>` is the first day of the period the user names, or seven days ago. `<kit>` is two folders above this skill's resolved folder.
   - Read its summary instead of raw session logs: guard blocks by reason, skill loads and CI failures. Skill loads and CI failures count Claude Code sessions only.
   - Open another session's log only for the turns behind a count you cite; the `Records:` file it prints gives each event's session.
   - Leave learn-case candidates for guard blocks to the owner.

3. Look for candidates for improvement in these categories.

- **Navigation**: how easy was it for the agent to find the right files? Are there hidden dependencies between files? Would a **navigation pointer** in `AGENTS.md` make it easier? _Use when_ the session took a long time to find a piece of information.
- **Coding standards**: should `conventions` gain a rule for the reviewer to enforce? Should an existing rule be removed or clarified? _Use when_ the reviewer agent failed to catch a mistake.
- **Global AGENTS.md**: are there any steering instructions that should move to `conventions` instead? _Use when_ the AGENTS.md file is particularly large - in the repo OR the user's global scope.
- **No-ops**: look for instructions in `conventions` or `AGENTS.md` that don't modify the agent's behavior. _Use when_ those files are large and unwieldy.

4. Present these candidates to the user, in order of severity, each as the exact edit and the file it goes in, and stop. The user decides which edits to make.

## Reference

### Implementation vs Review

Remember that all work goes through two stages: implementation and review. The implementation agent has the most **context pressure**. They are responsible for exploration, writing code, and debugging failures.

The review agent has the least context pressure - it receives a diff, so no exploration needed. It often does not need to write code or debug.

This means that the review agent should be responsible for imposing coding standards, not the implementation agent.

### Files

- `AGENTS.md`: pushed to the context window of any agent working in this repo. Use it incredibly sparingly, usually only for **navigation pointers** to other files. Where `CLAUDE.md` is generated from or linked to `AGENTS.md`, edit `AGENTS.md`.
- `conventions`: the single source of coding standards, read before writing or reviewing code.
