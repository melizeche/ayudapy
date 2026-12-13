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

1. Reads the commit `master` is at, once. Everything below refers to that commit.
2. Checks that both jobs of the Tests workflow, `test (unit)` and `test (e2e)`,
   passed on it. If either failed, is still running or has no result, it stops
   without touching the server. Tick **Deploy even if the tests did not pass
   on master** to skip this check.
3. Connects to the server and sends it that commit. On the server,
   `deploy/remote_deploy.sh` refuses to deploy if `master` has moved since, runs
   the deploy script, and fails unless the checkout ends up at that commit. The
   output is shown in the run's log, and any error fails the run.
4. If `DEPLOY_HEALTHCHECK_URL` is set, checks that it answers HTTP 200.

Only one deploy runs at a time; starting a second one makes it wait for the first.

If someone merges into `master` while a deploy is starting, the server refuses
(step 3) and nothing is deployed: run the workflow again, and it checks the new
commit.

## One-time setup

### 1. A key just for deploys (on your computer)

```
ssh-keygen -t ed25519 -N "" -C "github-actions-deploy" -f ayudapy_deploy
```

This makes `ayudapy_deploy` (private key, goes to GitHub) and
`ayudapy_deploy.pub` (public key, goes to the server).

### 2. The wrapper script on the server

As the user that runs the deploys, copy `deploy/remote_deploy.sh` out of the
checkout and set the two paths at the top:

```
mkdir -p ~/bin
cp /path/to/ayudapy/deploy/remote_deploy.sh ~/bin/remote_deploy.sh
chmod 700 ~/bin/remote_deploy.sh
nano ~/bin/remote_deploy.sh   # APP_DIR and DEPLOY_SCRIPT
```

Keep it outside the checkout: the deploy rewrites the checkout while the
wrapper is running.

The wrapper calls the deploy script with `DEPLOY_SHA` set to the commit that
passed the tests. To make the script check out **exactly** that commit, change
the line that pulls master, for example:

```
# before
git pull --ff-only origin master
# after: the checked commit when run from GitHub, master's tip when run by hand
git fetch origin master
git merge --ff-only "${DEPLOY_SHA:-FETCH_HEAD}"
```

Without this change, the wrapper still refuses to start if `master` has moved,
but a merge in the few seconds between that check and the script's pull would
be deployed, and the run would then fail with "The checkout is at …, not at
the checked …", after the deploy has happened.

The deploy runs without a terminal and without a login shell, so the script
must not rely on `~/.bashrc` or `~/.profile` (use full paths, or set `PATH` at
the top of the script) and must not ask for anything:

- `sudo` must not ask for a password. Allow only the commands the script runs,
  with `sudo visudo -f /etc/sudoers.d/ayudapy-deploy`:

  ```
  USER ALL=(root) NOPASSWD: /usr/bin/systemctl reload ayudapy.service
  ```

  (`command -v systemctl` gives the path.) Check it with
  `sudo -k; sudo -n systemctl reload ayudapy.service && echo ok`.
- `git` must reach GitHub without a passphrase or an SSH agent (the deploy key
  forwards none). Check it with
  `SSH_AUTH_SOCK= git -C /path/to/ayudapy ls-remote origin master`. If it
  asks for anything, and since the repository is public, fetch over HTTPS:
  `git -C /path/to/ayudapy remote set-url origin https://github.com/melizeche/ayudapy.git`.

### 3. Authorize the key on the server

Add a line to the same user's `~/.ssh/authorized_keys`. The `command=` option
makes this key able to run **only** the wrapper: whatever the workflow sends
reaches it as the commit to deploy, so a leaked key cannot open a shell:

```
command="/home/USER/bin/remote_deploy.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty ssh-ed25519 AAAA... github-actions-deploy
```

(Paste the contents of `ayudapy_deploy.pub` after the options, and use the
wrapper's real path.) The `command=` is required: the workflow sends only the
commit, which is not a command the server can run on its own.

### 4. Pin the server's host key

Get only the Ed25519 key, on the port the deploy uses:

```
ssh-keyscan -t ed25519 -p 22 SERVER_IP > host_key
ssh-keygen -lf host_key
```

On the server, print the fingerprint of the same key:

```
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

If the two `SHA256:...` fingerprints match, the single line in `host_key` is
what goes in `DEPLOY_SSH_KNOWN_HOSTS`. If they do not match, stop: you are not
talking to your server. The workflow refuses to connect to a server with any
other key.

### 5. The `production` environment in GitHub

**Settings** → **Environments** → **New environment** → `production`.

Add these **environment secrets**:

| Secret | Value |
| --- | --- |
| `DEPLOY_SSH_KEY` | Contents of `ayudapy_deploy` (the private key) |
| `DEPLOY_SSH_KNOWN_HOSTS` | The line in `host_key` from step 4 |
| `DEPLOY_HOST` | The server's own IP or a hostname not proxied by Cloudflare (`ayudapy.org` points to Cloudflare, which does not carry SSH), the same one used in step 4 |
| `DEPLOY_USER` | SSH user from steps 2 and 3 |
| `DEPLOY_PORT` | SSH port (optional, defaults to 22) |

And optionally this **environment variable**:

| Variable | Value |
| --- | --- |
| `DEPLOY_HEALTHCHECK_URL` | e.g. `https://ayudapy.org/` |

Recommended in the same page:

- **Deployment branches and tags** → *Selected branches* → `dev` (the default
  branch, where the workflow file lives). This stops anyone from running a
  modified copy of the workflow from another branch with these secrets.
- **Required reviewers** → yourself, if you want each deploy to wait for an
  approval (it can be approved from the mobile app).

Then delete the `ayudapy_deploy` private key from your computer: it is only
needed in GitHub.

## Troubleshooting

- **The connection times out**: `DEPLOY_HOST` goes through Cloudflare, or the
  server's firewall only lets some IPs reach SSH (GitHub's runners use many
  changing IPs).
- **`Permission denied (publickey)`**: the public key is not in the right
  user's `authorized_keys`, or `DEPLOY_USER` is wrong.
- **`Host key verification failed`**: `DEPLOY_SSH_KNOWN_HOSTS` does not match
  the server (or the server was reinstalled), or `DEPLOY_HOST`/`DEPLOY_PORT`
  differ from the ones used with `ssh-keyscan`: repeat step 4.
- **`command not found` with a long hexadecimal name**: the key has no
  `command=` in `authorized_keys` (step 3).
- **`master is now at …, not at the checked …`**: someone merged while the
  deploy was starting; nothing was deployed. Run the workflow again.
- **The run hangs until it times out (30 minutes)**: something in the script
  waits for input, usually `sudo` asking for a password.
- **`command not found` in the script**: the script relies on something set
  only in interactive or login shells; use full paths in the script.
