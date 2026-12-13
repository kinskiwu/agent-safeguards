---
name: zoom-out
description: Explain a file, feature, bug, or proposed change in the context of the surrounding system before making or reviewing changes.
---

# Zoom Out

Use this skill when the user asks how something fits together, when a change touches unfamiliar code, or when local edits need system context.

## Workflow

1. Start from the user-named file, feature, bug, or command.
2. Locate the entry points, callers, data flow, config, tests, and generated artifacts that shape the behavior.
3. Separate confirmed facts from inferences.
4. Explain the smallest useful system map:
   - what owns the behavior
   - what depends on it
   - what invariants must hold
   - where changes are safest
5. Identify the most relevant tests or manual checks.
6. If implementation is requested, make changes only after the system context is clear.

## Guardrails

- Locate before reading deeply.
- Do not produce a broad architecture essay when the user needs a local answer.
- Call out stale docs, generated files, or provider-specific adapters when they affect the change.

## Output

Give a compact system explanation with file references, then list the practical implication for the requested work.
