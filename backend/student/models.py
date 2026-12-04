from django.conf import settings
from django.db import models


class StudentProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    roll_number = models.CharField(max_length=40, unique=True, blank=True, null=True)
    program = models.CharField(max_length=120, blank=True, default="Undecided")
    department = models.CharField(max_length=120, blank=True, default="General Studies")
    semester = models.PositiveSmallIntegerField(default=1)
    batch_year = models.CharField(max_length=20, blank=True, default="2026")
    guardian_name = models.CharField(max_length=120, blank=True, default="")
    guardian_phone = models.CharField(max_length=20, blank=True, default="")
    guardian_email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    cgpa = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    attendance_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )
    enrollment_status = models.CharField(max_length=30, default="Active")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.email} ({self.roll_number or 'No Roll No'})"
