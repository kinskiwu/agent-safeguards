---
name: tdd
description: Test-driven development with pytest. Use when building a feature or fixing a bug test-first, or when writing or reviewing tests.
---

# Test-Driven Development

Adapted from Matt Pocock's `tdd` skill (see `UPSTREAM`). The kit's test-count and fixture rules are in `conventions`.

## What a good test is

A test verifies behaviour through a public interface, not implementation details. The code can change entirely; the test should not. A good test reads like a specification: `test_checkout_confirms_a_valid_cart` says exactly what capability exists, and it survives refactors because it ignores internal structure.

Examples are in [tests.md](tests.md); test doubles are in [mocking.md](mocking.md).

## Seams: where tests go

Tests live at **seams** (defined in `codebase-design`), never against internals.

**Test only at agreed seams.** The issue's acceptance criteria or the plan name them. When neither does, list the seams with a one-line note on what each catches, and confirm them with the owner before writing a test.

When the interface itself is in question (how deep the module is, where the seam belongs, what it exposes), read `codebase-design`.

## Anti-patterns

- **Implementation-coupled:** fakes internal collaborators, tests private functions, or verifies through a side channel such as reading a file the interface wrote instead of calling the interface. The tell: the test breaks on a refactor that kept behaviour.
- **Tautological:** the assertion recomputes the expected value the way the code does (`assert add(a, b) == a + b`), so it passes by construction. Expected values come from an independent source: a known literal, a worked example, the spec.
- **Horizontal slicing:** writing all tests first, then all code. Work in vertical slices: one test, one implementation, repeat, each test responding to what the last cycle taught you.

## Rules of the loop

- **Red before green.** Write the test, run it, and see it fail for the expected reason. Then write only enough code to pass it.
- **One slice at a time.** One seam, one test, one minimal implementation per cycle.
- **Refactor after green,** with the tests unchanged. A refactor beyond the change at hand is its own PR.
