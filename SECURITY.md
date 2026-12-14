# Security Policy

If you find a security vulnerability in SignalDesk, report it privately through GitHub [Private vulnerability reporting](https://github.com/zhouguuyuan/SignalDesk/security/advisories/new). Never disclose unfixed vulnerability details or sensitive credentials in public issues, PRs, or discussions.

## What to include in a report

- Affected version, commit, or file path;
- Minimal reproduction steps and prerequisites;
- Actual behavior, expected impact, and possible fixes;
- Sanitized logs or request examples (replace any tokens, passwords, cookies, database connection strings, or private addresses with placeholders).

If the report involves a leaked key, revoke or rotate that key with the upstream service immediately first.

## Security baseline

- **Credential isolation**: `.env`, `admin-password`, `instance.json`, and `storage/` are sensitive local runtime data. The browser never holds model or database keys, and every write operation is validated with the session cookie and `X-CSRF-Token`.
- **Collection boundary**: only public HTTP(S) sources that pass DNS/protocol/redirect validation are allowed, preventing SSRF access to internal addresses.
- **External input and plugins**: external articles, model responses, and uploaded files are treated as untrusted data, and fact references and path boundaries are revalidated before export. Command-line plugins are considered trusted local code supplied by the deployer; there is no web upload or remote download-and-execute.
