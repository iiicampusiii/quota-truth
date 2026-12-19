# Contributing

Thanks for helping. This is a small, deterministic tool; keep changes small and
covered by tests.

## Before submitting

- Run the suite: `python3 -m unittest discover -s tests -t .`
- Add a test for every behavior change. A fix that only works because a test
  was loosened is not a fix.
- Do not weaken a test to make it pass. If a test is wrong, say so and update
  it with a reason.
- Keep the standard-library-only rule. No new runtime dependencies.
- Do not add network calls, API keys, or provider credentials.

## Inputs and output

- Inputs are JSON lists (or `{"key": [...]}` wrappers) with the schemas in
  [DESIGN.md](DESIGN.md).
- Exit codes: `0` clean, `2` discrepancy or unreadable input, `3` quota risk.
- Warnings do not fail a run; errors do. Risk exits 3 only when there is no
  error.

## Reporting a bug

Include the minimal input files (or a fixture), the command, the exit code, and
the expected vs actual report. Redact any real usage data before posting; the
tool works on synthetic fixtures.

## Code style

- Python 3.9+, standard library only.
- Type hints on public functions.
- No guessing: where a unit or a limit is required, reject the input with a
  clear message rather than inferring it.
- Comments explain why, not what.

## Commit and pull requests

- One logical change per pull request.
- Describe the failure you fix and the test that proves it.
- The project is public and English-only; keep docs, comments, and commit
  messages in English.