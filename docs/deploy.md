# Deploying to production

**Actions** → **Deploy to production** → **Run workflow** (also from the GitHub
mobile app). It deploys the commit `master` is at, if `test (unit)` and
`test (e2e)` passed on it, by running the deploy script on the server over SSH.

## How it is set up

- **GitHub**: environment `production` (deployment branches `dev` and
  `master`) with the secrets `DEPLOY_SSH_KEY`, `DEPLOY_SSH_KNOWN_HOSTS`
  (from `ssh-keyscan -t ed25519`), `DEPLOY_HOST` (the server's IP, not
  Cloudflare's), `DEPLOY_USER` and, if not 22, `DEPLOY_PORT`.
- **Server**: the deploy key is in `~/.ssh/authorized_keys` restricted to the
  deploy script:

  ```
  command="/home/USER/safe_deploy.sh",no-port-forwarding,no-X11-forwarding,no-agent-forwarding,no-pty ssh-ed25519 AAAA...
  ```

  The workflow sends the commit as the SSH command, and the script deploys it:

  ```bash
  if [ -n "${SSH_ORIGINAL_COMMAND:-}" ]; then
    if ! [[ $SSH_ORIGINAL_COMMAND =~ ^[0-9a-f]{40}$ ]]; then
      echo "Expected a commit SHA, got '$SSH_ORIGINAL_COMMAND'" >&2; exit 2
    fi
    DEPLOY_SHA=$SSH_ORIGINAL_COMMAND
  fi
  # ...
  git fetch origin master
  git merge --ff-only "${DEPLOY_SHA:-FETCH_HEAD}"
  ```

  The script runs without a terminal, so nothing in it may ask for input
  (`sudo` needs `NOPASSWD` for the commands it runs).
