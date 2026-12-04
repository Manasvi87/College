from datetime import timedelta
import uuid

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "STUDENT", "Student"
        TEACHING_STAFF = "TEACHING_STAFF", "Teaching Staff"
        NON_TEACHING_STAFF = "NON_TEACHING_STAFF", "Non-Teaching Staff"
        FINANCE = "FINANCE", "Finance Department"
        SUPER_ADMIN = "SUPER_ADMIN", "Admin"

    ROLE_DASHBOARD_URLS = {
        Role.STUDENT: "/student/",
        Role.TEACHING_STAFF: "/teaching-staff/",
        Role.NON_TEACHING_STAFF: "/non-teaching-staff/",
        Role.FINANCE: "/finance/",
        Role.SUPER_ADMIN: "/super-admin/",
    }

    ROLE_LOGIN_SECTIONS = {
        Role.STUDENT: "student",
        Role.TEACHING_STAFF: "staff",
        Role.NON_TEACHING_STAFF: "staff",
        Role.FINANCE: "others",
        Role.SUPER_ADMIN: "others",
    }

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    email = models.EmailField(unique=True)

    role = models.CharField(
        max_length=30,
        choices=Role.choices,
        default=Role.STUDENT,
    )

    phone = models.CharField(max_length=20, blank=True, default="")
    must_change_password = models.BooleanField(default=False)
    password_updated_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def save(self, *args, **kwargs):
        if self.is_superuser and self.role != self.Role.SUPER_ADMIN:
            self.role = self.Role.SUPER_ADMIN
        super().save(*args, **kwargs)

    @property
    def effective_role(self):
        if self.is_superuser:
            return self.Role.SUPER_ADMIN
        return self.role

    def get_dashboard_url(self):
        return self.ROLE_DASHBOARD_URLS.get(self.effective_role, "/student/")

    def get_login_section(self):
        return self.ROLE_LOGIN_SECTIONS.get(self.effective_role, "student")

    def __str__(self):
        return f"{self.email} ({self.get_role_display()})"


class LoginAuditLog(models.Model):
    class EventType(models.TextChoices):
        LOGIN = "LOGIN", "Login"
        LOGOUT = "LOGOUT", "Logout"
        SWITCH_USER = "SWITCH_USER", "Admin Switched User"
        RETURN_SUPERADMIN = "RETURN_SUPERADMIN", "Returned to Admin"
        PASSWORD_CHANGED = "PASSWORD_CHANGED", "Password Changed"
        FORGOT_PASSWORD_RESET = "FORGOT_PASSWORD_RESET", "Forgot Password Reset"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="login_logs",
    )
    acted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acted_login_logs",
    )
    event_type = models.CharField(max_length=30, choices=EventType.choices)
    login_section = models.CharField(max_length=20, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.event_type} - {self.user.email} ({self.created_at:%Y-%m-%d %H:%M})"


class PasswordChangeOTP(models.Model):
    class Channel(models.TextChoices):
        EMAIL = "EMAIL", "Registered Email"
        PHONE = "PHONE", "Registered Phone Number"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="password_otps",
    )
    channel = models.CharField(max_length=10, choices=Channel.choices)
    destination = models.CharField(max_length=254)
    code_hash = models.CharField(max_length=255)
    attempts = models.PositiveSmallIntegerField(default=0)
    is_used = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def create_otp(cls, user, channel, destination, raw_code, ttl_minutes=10):
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        return cls.objects.create(
            user=user,
            channel=channel,
            destination=destination,
            code_hash=make_password(raw_code),
            expires_at=timezone.now() + timedelta(minutes=ttl_minutes),
        )

    def is_expired(self):
        return timezone.now() >= self.expires_at

    def verify_code(self, raw_code):
        if self.is_used or self.is_expired() or self.attempts >= 5:
            return False
        if check_password(raw_code, self.code_hash):
            return True
        self.attempts += 1
        self.save(update_fields=["attempts"])
        return False

    def __str__(self):
        return f"OTP({self.channel}) for {self.user.email}"


class ExcelSyncState(models.Model):
    file_path = models.CharField(max_length=500, unique=True)
    last_mtime_ns = models.BigIntegerField(default=0)
    last_sha256 = models.CharField(max_length=64, blank=True, default="")
    pending_excel_export = models.BooleanField(default=False)
    pending_deleted_emails = models.JSONField(default=list, blank=True)
    last_synced_at = models.DateTimeField(auto_now=True)
    last_summary = models.CharField(max_length=255, blank=True, default="")

    def __str__(self):
        return f"{self.file_path} ({self.last_mtime_ns})"
