from django.conf import settings


def running_version(request):
    """The commit this process runs, only for staff (site and admin footers)."""
    user = getattr(request, "user", None)
    if not (user and user.is_staff):
        return {}
    sha = settings.GIT_SHA
    return {
        "running_version": {
            "sha": sha,
            "short": sha[:7] if sha else None,
        }
    }
