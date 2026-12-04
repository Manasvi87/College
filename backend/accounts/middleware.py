import time

from django.conf import settings
from django.contrib.auth import logout

from .excel_io import sync_project_excel_if_modified


class ExcelAutoSyncMiddleware:
    """Sync project college_data.xlsx edits into the DB before AuthenticationMiddleware loads request.user."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/api/") or request.path in (
            "/student/",
            "/teaching-staff/",
            "/non-teaching-staff/",
            "/finance/",
            "/super-admin/",
        ):
            sync_project_excel_if_modified()
        return self.get_response(request)


class SessionTimeoutMiddleware:
    """Expire authenticated sessions after SESSION_TIMEOUT_SECONDS of inactivity (default 2 hours)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(request, "user", None) and request.user.is_authenticated:
            timeout = int(getattr(settings, "SESSION_TIMEOUT_SECONDS", 7200))
            last_ts = request.session.get("last_activity_ts")
            now_ts = int(time.time())
            if last_ts is not None and (now_ts - int(last_ts)) > timeout:
                logout(request)
            else:
                request.session["last_activity_ts"] = now_ts
        return self.get_response(request)
