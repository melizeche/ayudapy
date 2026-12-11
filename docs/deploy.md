# Deploying to production from GitHub

Production runs on a VPS that has its own deploy script (it backs up, pulls
`master` and does the rest). The **Deploy to production** workflow
(`.github/workflows/deploy.yml`) runs that script over SSH, so a deploy can be
started from the GitHub website or the GitHub mobile app.

## Running a deploy

1. Merge what you want to ship into `master` and wait for the tests to pass.
2. **Actions** → **Deploy to production** → **Run workflow**.
   (In the mobile app: the repository → **Actions** → the workflow → **Run workflow**.)

The workflow:

1. Checks that the tests (`test (unit)` and `test (e2e)`) passed on the commit
   `master` is at. If they failed, are still running or never ran, it stops
   without touching the server. Tick **Deploy even if the tests did not pass
   on master** to skip this check.
2. Connects to the server and runs the deploy script. Its output is shown in
   the run's log, and if the script exits with an error, the run fails.
3. If `DEPLOY_HEALTHCHECK_URL` is set, checks that it answers HTTP 200.

Only one deploy runs at a time; starting a second one makes it wait for the first.

## One-time setup

### 1. A key just for deploys (on your computer)

```
ssh-keygen -t ed25519 -N "" -C "github-actions-deploy" -f ayudapy_deploy
```

This makes `ayudapy_deploy` (private key, goes to GitHub) and
`ayudapy_deploy.pub` (public key, goes to the server).

### 2. Authorize the key on the server

As the user that runs the deploy script, add a line to `~/.ssh/authorized_keys`.
The `command=` option makes this key able to run **only** the deploy script,
whatever the workflow asks for, so a leaked key cannot open a shell:

```
command="/path/to/safe_deploy.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty ssh-ed25519 AAAA... github-actions-deploy
```

(Paste the contents of `ayudapy_deploy.pub` after the options, and use the
script's real path.)

The script runs without a terminal, so it must not ask for anything: if it
uses `sudo`, allow those commands without a password in `sudoers`.

### 3. Get the server's host key

```
ssh-keyscan -p 22 your.server.example
```

Check that it matches the server (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`
on the server shows the fingerprint) and keep the output for the next step. The
workflow refuses to connect to a server with a different key.

### 4. The `production` environment in GitHub

**Settings** → **Environments** → **New environment** → `production`.

Add these **environment secrets**:

| Secret | Value |
| --- | --- |
| `DEPLOY_SSH_KEY` | Contents of `ayudapy_deploy` (the private key) |
| `DEPLOY_SSH_KNOWN_HOSTS` | Output of `ssh-keyscan` from step 3 |
| `DEPLOY_HOST` | Server hostname or IP |
| `DEPLOY_USER` | SSH user that runs the script |
| `DEPLOY_PORT` | SSH port (optional, defaults to 22) |

And these **environment variables**:

| Variable | Value |
| --- | --- |
| `DEPLOY_COMMAND` | The command to run, e.g. `/path/to/safe_deploy.sh`. Required, although with `command=` in `authorized_keys` the server runs its own command instead. |
| `DEPLOY_HEALTHCHECK_URL` | Optional, e.g. `https://ayudapy.org/` |

Recommended in the same page:

- **Deployment branches and tags** → *Selected branches* → `dev` (the default
  branch, where the workflow file lives). This stops anyone from running a
  modified copy of the workflow from another branch with these secrets.
- **Required reviewers** → yourself, if you want each deploy to wait for an
  approval (it can be approved from the mobile app).

Then delete the `ayudapy_deploy` private key from your computer: it is only
needed in GitHub.

## Troubleshooting

- **`Permission denied (publickey)`**: the public key is not in the right
  user's `authorized_keys`, or `DEPLOY_USER` is wrong.
- **`Host key verification failed`**: `DEPLOY_SSH_KNOWN_HOSTS` does not match
  the server (or the server was reinstalled): repeat step 3.
- **The run hangs until it times out (30 minutes)**: something in the script
  waits for input, usually `sudo` asking for a password.
- **`command not found` in the script**: the script relies on something set
  only in interactive shells (`~/.bashrc`); use full paths in the script.
