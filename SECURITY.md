# Security

## Threat model

`quota-truth` is a local, offline checker. It does not accept network input, do
not fetch anything, and does not execute the inputs. The main risks are malicious
or malformed input causing a wrong decision, and accidental disclosure of usage
data shared with the tool.

## Design properties

- Standard library only; no dependencies to compromise.
- No network calls, no API keys, no telemetry.
- Inputs are parsed as JSON and validated; invalid input exits `2` with a
  message and no partial report.
- The tool never guesses a unit or a limit; ambiguous input is rejected.
- It does not retry or schedule anything; it only classifies and plans delays.

## Usage data

Usage ledgers and snapshots can be sensitive. Keep them local, share synthetic
fixtures in issues, and redact real accounts or tokens before posting. The
project does not collect or transmit any data.

## Reporting a vulnerability

Open a private security advisory if the platform supports it, or a minimal
issue without sensitive data. Include the input, the command, the exit code, and
the expected behavior. Please do not include real usage data or credentials.

## Supported versions

The current major line receives fixes. Standard-library-only means the tool runs
on Python 3.9+; older versions are unsupported.