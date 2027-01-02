# Security policy

## Reporting a problem

If you find a security issue in Odin, please report it privately instead
of opening a public issue with details:

- Open a GitHub issue titled `security: please contact me` with no
  sensitive details, or
- Use GitHub's private vulnerability reporting on this repository if it
  is enabled.

Please include the Odin version (`odin version`), your operating system,
and the smallest steps that reproduce the issue. Do not paste API keys,
tokens, or passwords into a report.

## How Odin handles keys

- Teacher API keys are entered with masked input, probed for validity,
  and stored encrypted on your own machine. They are never printed back
  in full and never included in `.odin` exports.
- The finished AI runs locally with no teacher API at runtime. Teacher
  keys are used only while making, training, and testing an AI.
- Never commit a key, token, or OAuth client secret to a public
  repository. If one is ever exposed, rotate/revoke it at the provider
  first, then remove it from the repository history.

## Supported versions

Only the latest release on the `main` branch receives security fixes.
