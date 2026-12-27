# Contributing to the DevOps Platform Lab

This project is a hands-on engineering lab. Contributions that improve
reproducibility, tests, documentation, or realistic operational examples
are welcome.

## Before contributing

- Read [README](README.md), the relevant [learning guide](docs/learn/),
  and [workstation handoff](docs/WORKSTATION-HANDOFF.md).
- Check existing issues and pull requests to avoid duplicate work.
- Describe a real problem, what you expected, what happened, and a minimal
  reproduction. Remove credentials, private data and customer information.
- Run exercises only in an isolated lab. Never attach a production
  kubeconfig or deploy these exercises to shared infrastructure.

## Submit a change

1. Make a focused branch from current main.
2. Add or update tests and relevant documentation. Include the commands
   used and actual outcomes, distinguishing skipped tests from passed ones.
3. Open a pull request describing the scope, evidence, risks and rollback.
4. Wait for CI and owner review before merging. Credit genuine collaborators
   explicitly; do not invent reviews, coauthors or activity.

For a suspected security concern, avoid posting secrets, working exploits,
or sensitive details publicly. Contact the maintainer to agree on a
responsible private reporting channel before sharing those details.

Check the [license](LICENSE) for terms. This is a practice lab, not a
supported production service.
