# Deploying to production from GitHub

**Actions** → **Deploy to production** → **Run workflow** (also from the GitHub
mobile app). The workflow takes the commit `master` is at, checks that
`test (unit)` and `test (e2e)` passed on it, and runs the server's deploy
script over SSH for that exact commit. The script's output is in the run's
log; if anything fails, the run fails.

If someone merges into `master` meanwhile, the server still deploys the
commit that was checked.

## Setup (once)

**On the server**, in the deploy script:

1. Right after `set -euo pipefail`, take the commit sent by the workflow:

   ```bash
   # From GitHub Actions: the deploy key can only run this script
   # (command= in authorized_keys) and sends the commit that passed the tests.
   if [ -n "${SSH_ORIGINAL_COMMAND:-}" ]; then
     if ! [[ $SSH_ORIGINAL_COMMAND =~ ^[0-9a-f]{40}$ ]]; then
       echo "Expected a commit SHA, got '$SSH_ORIGINAL_COMMAND'" >&2; exit 2
     fi
     DEPLOY_SHA=$SSH_ORIGINAL_COMMAND
   fi
   ```

   and deploy that commit instead of pulling master:

   ```bash
   git fetch origin master
   git merge --ff-only "${DEPLOY_SHA:-FETCH_HEAD}"
   ```

   Run by hand, the script works as before: it deploys master's tip.

2. Make sure nothing asks for input, since there is no terminal:
   - `sudo -k; sudo -n systemctl reload ayudapy.service && echo ok` must print
     `ok` (if not, allow that command with `NOPASSWD` in
     `/etc/sudoers.d/ayudapy-deploy`).
   - `SSH_AUTH_SOCK= git -C /path/to/ayudapy ls-remote origin master` must not ask for
     anything (if it does, set the remote to the HTTPS URL).

**On your computer:**

3. Make a key: `ssh-keygen -t ed25519 -N "" -f ayudapy_deploy`.
4. Add `ayudapy_deploy.pub` to the server user's `~/.ssh/authorized_keys`,
   restricted to the deploy script:

   ```
   command="/home/USER/safe_deploy.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty ssh-ed25519 AAAA...
   ```

5. `ssh-keyscan -t ed25519 -p PORT SERVER_IP > host_key`, and check that
   `ssh-keygen -lf host_key` shows the same fingerprint as
   `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the server.

**On GitHub**, Settings → Environments → New environment `production`:

6. Add these secrets:

   | Secret | Value |
   | --- | --- |
   | `DEPLOY_SSH_KEY` | contents of `ayudapy_deploy` |
   | `DEPLOY_SSH_KNOWN_HOSTS` | contents of `host_key` |
   | `DEPLOY_HOST` | the server's IP (not `ayudapy.org`, which is behind Cloudflare) |
   | `DEPLOY_USER` | the server user |
   | `DEPLOY_PORT` | only if SSH is not on port 22 |

7. Under *Deployment branches*, allow only `dev`. Optionally add yourself as a
   required reviewer to approve each deploy.
8. Delete `ayudapy_deploy` from your computer.

## If it fails

- **Times out connecting**: `DEPLOY_HOST` is not the server's own IP, or the
  firewall blocks GitHub's IPs.
- **`Permission denied (publickey)`**: wrong `DEPLOY_USER`, or the key is not
  in that user's `authorized_keys`.
- **`Host key verification failed`**: repeat step 5.
- **`command not found` with a long hexadecimal name**: `command=` is missing
  in `authorized_keys`.
- **Hangs for 30 minutes**: something asks for input, usually `sudo`.
