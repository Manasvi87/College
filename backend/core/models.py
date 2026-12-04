from django.conf import settings
from django.db import models


class NonTeachingStaffProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="non_teaching_profile",
    )
    employee_id = models.CharField(max_length=40, unique=True, blank=True, null=True)
    unit_name = models.CharField(max_length=120, blank=True, default="Campus Administration")
    designation = models.CharField(max_length=120, blank=True, default="Administrative Staff")
    shift_timing = models.CharField(max_length=80, blank=True, default="09:00 AM - 05:00 PM")
    work_location = models.CharField(max_length=120, blank=True, default="Main Building")
    joining_date = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.email} ({self.employee_id or 'No Employee ID'})"
