from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ROLES = {
    "view": ["editor", "publisher", "administrator"],
    "edit": ["editor", "publisher", "administrator"],
    "publish": ["publisher", "administrator"],
    "sync": ["publisher", "administrator"],
    "manage": ["administrator"],
}


def can(user, action):
    return (
        action in ROLES
        and user.is_active
        and (user.is_superuser or user.groups.filter(name__in=ROLES[action]).exists())
    )


def desk(action="view"):
    def wrap(view):
        @login_required
        @wraps(view)
        def checked(request, *args, **kwargs):
            if not can(request.user, action):
                raise PermissionDenied
            request.may_sync = can(request.user, "sync")
            return view(request, *args, **kwargs)

        return checked

    return wrap
