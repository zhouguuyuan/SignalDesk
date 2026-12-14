# AMI Native Shared-Host Deployment

This directory runs an independent AMI instance on an existing web server without replacing other sites and without Docker. The templates contain no real domains, public hosts, keys, or private acceptance records; deployers must provide their own environment values explicitly.

These native scripts target an existing shared-host layout on x86_64 / Ubuntu 26.04 / PostgreSQL 18. Check the scripts and local prerequisites before running them. For everyday development, prefer the local or Docker Compose route in the root README.

## Entry points and access scope

- `SIGNALDESK_AMI_HOST`: private workspace hostname.
- `SIGNALDESK_NTFY_HOST`: private notification hostname.
- `SIGNALDESK_PUBLIC_HOST`: hostname of the existing public site in the shared Caddy, used only for the preservation check before activation.
- `SIGNALDESK_PUBLIC_UPSTREAM`: optional public upstream in the shared Caddy, default `127.0.0.1:3001`, used only for the byte check before activation.
- `SIGNALDESK_GATEWAY_HOST`: SSH hostname of the model gateway, written to the root-only `/etc/ami/gateway.env` and never committed to the repository.
- `SIGNALDESK_PUBLIC_SERVICE`, `SIGNALDESK_PUBLIC_HEALTH_URL`: optional service name and health URL of the original site, used for checks before and after installation; the original site's service name or business API is not assumed.

AMI supports two modes: legacy team-key sign-in and invitation registration with a designated key. Registration is disabled by default. When independent vote counting is needed, configure a server-side Argon2 registration key hash following the [invitation registration steps](../docs/customization.md#registration-tags-and-interest-feedback) and turn off key-only mode. Registered users are always editors; afterwards the workspace and notification center each use the user's own username/password, and the registration key cannot double as the administrator sign-in password. In the new `ntfy.caddy`, `/_key/login` points to the fixed-mode adapter. Upgrades must publish and verify the Caddy configuration together before a reload is authorized; do not update only the workspace.

The internal ntfy stays deny-all and does not expose anonymous notification resources; the application and the web proxy use separate least-privilege tokens. Web Push allows only signed-in same-origin sessions, an exact Origin, `Sec-Fetch-Site: same-origin`, and native JSON/text/plain requests; ntfy's native account/token APIs and other write endpoints remain rejected. The first-install script still initializes the legacy key-only mode; do not rerun `activate-key-only.py` to upgrade an installation already in account mode.

Shared-key mode cannot identify team members or attribute actions. No key is stored in this file, the source, command arguments, or logs. For legacy key-mode acceptance, the operator provides the key on the standard input of a local tool and passes it explicitly to tests through `SIGNALDESK_ACCESS_KEY`; invitation registration tests use only an isolated database and a test registration key, never production secrets. Do not extract keys from sessions, chat history, or script output.

## First installation order

1. Confirm the target host, resources, and authorization. Before running `scripts/provision_ami_host.sh`, read its prerequisites; it only creates AMI-specific directories, runtimes, and resource limits and does not overwrite user work with the same name.
2. Build and package locally:
   ```bash
   NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=2048 SIGNALDESK_API_URL=http://127.0.0.1:8188 npm --prefix frontend run build
   .venv/bin/python scripts/package_ami_release.py storage/releases/<release-id>
   ```
   The packaging tool copies only allowed source files, locked dependencies, and Next standalone runtime files; it does not ship `.env`, test data, or a full development environment.
3. Upload to `/opt/ami/releases/<release>` over authorized SSH. Install a separate Node, uv, a pinned ntfy version, and the application runtime on the remote host; download external binaries into a separate empty directory and verify them against their official integrity information.
4. `deploy/install-runtime.sh <release>` installs the locked Python dependencies without replacing the system Python. The script does not read local proxy settings; remote network access must be authorized separately by the operator.
5. Generate the first-deployment material locally with a verified ntfy executable:
   ```bash
   .venv/bin/python scripts/create_deployment_credentials.py --ntfy /path/to/ntfy --output storage/private/bootstrap.json
   ```
   The tool reads the access key through hidden interactive input or `SIGNALDESK_ACCESS_KEY`, never reads sessions, never prints the plaintext, and only exclusively creates a new 0600 JSON file. It does not access the network or configure services. Move this private file to `/root/ami-backups/<release>/bootstrap.json` on the target host through an authorized channel; do not put it in the source release package. Set `SIGNALDESK_PUBLIC_URL=https://ami.example.com` and `SIGNALDESK_NTFY_PUBLIC_URL=https://ntfy.example.com/signaldesk` for initialization; the latter is the browser address and cannot be replaced with an internal publishing address. The initialization JSON, env, and backups should all be root-only.
6. `deploy/install-services.sh <release>` installs the dedicated database, resource slice, and internal services. The initialization script does not delete existing users, databases, or artifacts; after a failure, repair only the affected steps instead of blindly rerunning everything.
7. Create `/etc/ami/gateway.env` (permissions 0600) containing at least `SIGNALDESK_GATEWAY_HOST=...`, and confirm that SSH known_hosts has been verified by an administrator. After `ami-gateway-tunnel.service` is enabled, model requests must still pass the application's plan/permission preflight.
8. Set the domain environment variables before activating the shared Caddy:
   ```bash
   export SIGNALDESK_AMI_HOST=ami.example.com
   export SIGNALDESK_NTFY_HOST=ntfy.example.com
   export SIGNALDESK_PUBLIC_HOST=www.example.com
   # If the public site is not on the default loopback upstream, also set its Caddy upstream explicitly.
   export SIGNALDESK_PUBLIC_UPSTREAM=127.0.0.1:3001
   .venv/bin/python deploy/activate-first.py <release>
   ```
   The activation tool renders the AMI fragment into a dedicated directory, validates the candidate shared configuration first, and then reloads; it does not overwrite the public site. The notification fragment is rendered by the key-only finishing tool with the same `SIGNALDESK_NTFY_HOST`.
9. Once the DNS/TLS prerequisites are met, run `.venv/bin/python deploy/activate-key-only.py` in the release directory to set up the private notification proxy and close the native account entry point. The current source's `web` already is the key-only interface, so no extra `web-key` directory is needed; that directory exists only for historical migrations. The tool is only for first-time finishing; do not rerun it in full against an existing live environment. Do not treat example domains as real configuration, and do not repeatedly request certificates for sites that do not resolve.
10. Start the worker/scheduler separately only after model, permission, single-event, and resource checks pass. A healthy directory or an active process does not mean inference, notifications, or phone delivery have been accepted.

## Maintenance and verification

- `/opt/ami/current`: current version; `/opt/ami/releases/`: released code.
- `/var/lib/ami/storage`: assets and recordings; `/var/lib/ami/ntfy`: notification cache and account database.
- `/etc/ami/ami.env`: application runtime configuration, root 0600; never print its contents.
- `/etc/caddy/sites-enabled/`: AMI's own site fragments; the shared main site configuration is kept only through import.
- `/root/ami-backups/<release>`: restricted backups of configuration and initialization material.

Routine checks:

```bash
systemctl is-active caddy ami-api ami-frontend ami-ntfy
systemctl show ami.slice -p MemoryCurrent -p MemoryPeak -p MemorySwapCurrent -p CPUUsageNSec
journalctl -u ami-worker --since '10 minutes ago' --no-pager
```

The application depends on the local SSH gateway. When the tunnel is down, jobs should stay failed or waiting; they must not switch to paid endpoints or delete generated content. Resource budgets are limits, not proof of capacity; OOM, undelivered notifications, and missing model capabilities must all remain unaccepted.

## Web Push

An administrator runs `.venv/bin/python deploy/configure-webpush.py --backup-dir <restricted-backup-dir>` on the target host and supplies the authorized `contact_email` as JSON on stdin. Set `SIGNALDESK_NTFY_PUBLIC_URL=https://ntfy.example.com` or the web link with `/signaldesk`; the script extracts the HTTPS origin and checks ntfy's existing deny-all, key-only, and read-only ACL, and the site must match exactly. Existing complete VAPID keys are only reused; if some are missing the script stops and never rotates them automatically. The private key, contact email, and application token never reach the frontend.

The native ntfy manifest can only be loaded with a session. Caddy calls the adapter only for a few authorized document paths; the manifest, icons, messages, and Web Push write requests all still go through session and Origin checks. The background notification toggle appears only after the device has granted notification permission; an automated browser without that permission must not claim successful lock-screen delivery on a real phone.

## Rollback

Revert only this deployment's AMI-owned routes, services, or `current` link; revalidate Caddy and then reload, without restarting or overwriting other sites. Keep the database, storage, and failure logs; do not delete data directories, drop databases, run `swapoff` automatically, or rotate VAPID again.
