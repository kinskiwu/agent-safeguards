# Security

**Report vulnerabilities privately with [GitHub's report form](../../security/advisories/new).**

Do not open a public issue or pull request. Include:

- the release or commit you pinned
- the command, file or pull request that triggers it
- what an attacker gains

Test only in a repo you own, and leave real secrets out of the report.

## What counts

Report anything that gets past a control the kit claims, such as:

- a guard that allows a command it says it blocks
- a pull request that changes the checks that judge it
- a check that passes when it could not run
- a secret shown in a check's output or a CI log

The threat model lists [what the guards do not defend against](docs/threat-model.md#does-not-defend-against) and the [accepted limits](docs/threat-model.md#accepted-limits). [How it works](docs/how-it-works.md#what-the-ci-gate-trusts) covers what the CI gate trusts. A bypass listed in either is already known.

## Fixes

Fixes land on `main` and go into the next release. Older releases don't get them. The [changelog](CHANGELOG.md) lists what each release changes.

**You pin a release, so a fix reaches you only when you move the pin.**
