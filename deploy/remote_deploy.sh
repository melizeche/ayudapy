#!/bin/bash
# Runs on the production server, as the forced command of the GitHub Actions
# deploy key (see docs/deploy.md). Copy it out of the checkout, e.g. to
# ~/bin/remote_deploy.sh: the deploy itself rewrites the checkout, and bash
# must not read a script that changes while it runs.
#
# The workflow sends the commit it checked as the SSH command. This script
# deploys only if master is still at that commit, and fails unless the
# checkout ends up exactly there.
set -euo pipefail

# Edit these two for the server.
APP_DIR=/path/to/ayudapy              # the checkout that serves production
DEPLOY_SCRIPT=/path/to/safe_deploy.sh # the existing deploy script

sha=${SSH_ORIGINAL_COMMAND:-}
if ! [[ $sha =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected a full commit SHA as the command, got '$sha'" >&2
  exit 2
fi

# Same remote and branch the deploy script pulls from.
master=$(git -C "$APP_DIR" ls-remote origin refs/heads/master | cut -f1)
if [ "$master" != "$sha" ]; then
  echo "master is now at $master, not at the checked $sha: nothing deployed." >&2
  echo "Run the workflow again to check and deploy the new commit." >&2
  exit 3
fi

echo "Deploying $sha"
# DEPLOY_SHA lets the deploy script check out this exact commit (docs/deploy.md).
DEPLOY_SHA=$sha "$DEPLOY_SCRIPT"

deployed=$(git -C "$APP_DIR" rev-parse HEAD)
if [ "$deployed" != "$sha" ]; then
  echo "The checkout is at $deployed, not at the checked $sha." >&2
  exit 4
fi
echo "Deployed $sha"
