from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import ExcelSyncState, LoginAuditLog, PasswordChangeOTP, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    model = User

    list_display = (
        "email",
        "username",
        "first_name",
        "last_name",
        "role",
        "must_change_password",
        "is_staff",
        "is_active",
        "last_login",
    )

    list_filter = (
        "role",
        "is_staff",
        "is_active",
    )

    search_fields = (
        "email",
        "username",
        "first_name",
        "last_name",
        "phone",
    )

    ordering = ("email",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Personal Information",
            {"fields": ("username", "first_name", "last_name", "phone")},
        ),
        (
            "College Role",
            {"fields": ("role", "must_change_password")},
        ),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important Dates", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "username",
                    "first_name",
                    "last_name",
                    "phone",
                    "password1",
                    "password2",
                    "role",
                ),
            },
        ),
    )


@admin.register(LoginAuditLog)
class LoginAuditLogAdmin(admin.ModelAdmin):
    list_display = ("event_type", "user", "acted_by", "login_section", "ip_address", "created_at")
    list_filter = ("event_type", "login_section")
    search_fields = ("user__email", "acted_by__email", "ip_address")
    readonly_fields = ("user", "acted_by", "event_type", "login_section", "ip_address", "user_agent", "created_at")


@admin.register(PasswordChangeOTP)
class PasswordChangeOTPAdmin(admin.ModelAdmin):
    list_display = ("user", "channel", "destination", "attempts", "is_used", "expires_at", "created_at")
    list_filter = ("channel", "is_used")
    search_fields = ("user__email", "destination")


@admin.register(ExcelSyncState)
class ExcelSyncStateAdmin(admin.ModelAdmin):
    list_display = ("file_path", "pending_excel_export", "last_synced_at", "last_summary")
    readonly_fields = ("last_mtime_ns", "last_sha256", "last_synced_at")