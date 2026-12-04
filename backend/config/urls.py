from django.contrib import admin
from django.urls import include, path

from accounts.models import User
from accounts.views import (
    change_password_page_view,
    forgot_password_page_view,
    frontend_asset_view,
    home_page_view,
    login_page_view,
    role_page_view,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("accounts.urls")),
    path("", home_page_view, name="home"),
    path("login/", login_page_view, name="login-page"),
    path("change-password/", change_password_page_view, name="change-password-page"),
    path("forgot-password/", forgot_password_page_view, name="forgot-password-page"),
    path(
        "student/",
        role_page_view(User.Role.STUDENT, "student.html"),
        name="student-page",
    ),
    path(
        "teaching-staff/",
        role_page_view(User.Role.TEACHING_STAFF, "teaching-staff.html"),
        name="teaching-staff-page",
    ),
    path(
        "non-teaching-staff/",
        role_page_view(User.Role.NON_TEACHING_STAFF, "non-teaching-staff.html"),
        name="non-teaching-staff-page",
    ),
    path(
        "finance/",
        role_page_view(User.Role.FINANCE, "finance.html"),
        name="finance-page",
    ),
    path(
        "super-admin/",
        role_page_view(User.Role.SUPER_ADMIN, "super-admin.html"),
        name="super-admin-page",
    ),
    path(
        "style.css",
        frontend_asset_view("style.css", "text/css; charset=utf-8"),
        name="frontend-style",
    ),
    path(
        "script.js",
        frontend_asset_view("script.js", "application/javascript; charset=utf-8"),
        name="frontend-script",
    ),
    path(
        "portal.js",
        frontend_asset_view("portal.js", "application/javascript; charset=utf-8"),
        name="frontend-portal-js",
    ),
]
