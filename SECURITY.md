# Security

## Report a security problem

Please report it **privately**, not in a public issue. Use GitHub's private vulnerability reporting:

1. Open this repository's **Security** tab.
2. Press **Report a vulnerability** and describe what you found: what it does, how to reproduce it, and which version
   (Settings ▸ About ▸ *Copy for a bug report* gives you the version and system, nothing personal).

Only the maintainer sees the report. You will get an answer, and a fix goes into a new release as soon as it is ready.
Please give the maintainer a reasonable time to fix it before you share it publicly.

Anything that isn't a security problem (a bug, a question, an idea) belongs in [GitHub Issues](../../issues).

## What counts

For example: a way to make DualHealth run code it shouldn't, to read or change files outside its own data folder, or to
send something about a person over the network. DualHealth has no account and no server, sends nothing about you, and
changes the controller only when you ask: see [PRIVACY.md](PRIVACY.md).

## Where to get DualHealth

The only official downloads are on this repository's **[Releases page](../../releases)**. Each release lists the
SHA-256 of its files (`SHA256.txt`, `SHA256-mac.txt`, ...), so you can check that what you downloaded is what was
published. A copy from anywhere else isn't ours.
