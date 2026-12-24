"""Which commit of the code is running, for staff (see core.context_processors)."""
import os
import re

SHA_RE = re.compile(r"[0-9a-f]{40}")


def read_git_sha(repo_dir):
    """Return the commit checked out in ``repo_dir``, or None if it can't be read.

    Reads ``.git`` directly instead of running ``git``: no subprocess at
    startup, and no "dubious ownership" refusal when the app runs as a
    different user from the one that owns the checkout.
    """
    git_dir = os.path.join(repo_dir, ".git")
    try:
        with open(os.path.join(git_dir, "HEAD")) as f:
            head = f.read().strip()
        if head.startswith("ref: "):
            ref = head[len("ref: "):]
            head = _read_ref(git_dir, ref)
    except OSError:
        return None
    return head if head and SHA_RE.fullmatch(head) else None


def _read_ref(git_dir, ref):
    # A branch is in its own file until git packs it into packed-refs.
    try:
        with open(os.path.join(git_dir, ref)) as f:
            return f.read().strip()
    except FileNotFoundError:
        pass
    with open(os.path.join(git_dir, "packed-refs")) as f:
        for line in f:
            parts = line.split()
            if len(parts) == 2 and parts[1] == ref:
                return parts[0]
    return None
