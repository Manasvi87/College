from django.conf import settings
from django.db import models


class TeachingStaffProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teaching_profile",
    )
    employee_id = models.CharField(max_length=40, unique=True, blank=True, null=True)
    department = models.CharField(max_length=120, blank=True, default="Academic Faculty")
    designation = models.CharField(max_length=120, blank=True, default="Lecturer")
    qualification = models.CharField(max_length=150, blank=True, default="")
    specialization = models.CharField(max_length=150, blank=True, default="")
    subjects_assigned = models.TextField(blank=True, default="")
    office_room = models.CharField(max_length=80, blank=True, default="")
    joining_date = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.email} ({self.employee_id or 'No Employee ID'})"
