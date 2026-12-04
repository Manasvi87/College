from django.conf import settings
from django.db import models


class Subject(models.Model):
    code = models.CharField(max_length=30, unique=True)
    title = models.CharField(max_length=150)
    department = models.CharField(max_length=120, default="General Studies")
    credits = models.PositiveSmallIntegerField(default=3)
    is_elective = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code}: {self.title} ({self.department})"


class CourseOffering(models.Model):
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name="offerings",
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="teaching_offerings",
    )
    academic_term = models.CharField(max_length=60, default="2026-27")
    section_label = models.CharField(max_length=30, blank=True, default="A")
    max_capacity = models.PositiveIntegerField(default=350)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("subject", "academic_term", "section_label")
        ordering = ["-academic_term", "subject__code"]

    def __str__(self):
        teacher_name = self.teacher.email if self.teacher else "Unassigned"
        return f"{self.subject.code} [{self.academic_term} - {self.section_label}] -> {teacher_name}"


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ENROLLED = "ENROLLED", "Enrolled"
        DROPPED = "DROPPED", "Dropped"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    offering = models.ForeignKey(
        CourseOffering,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ENROLLED,
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("student", "offering")
        ordering = ["-enrolled_at"]

    def __str__(self):
        return f"{self.student.email} -> {self.offering.subject.code} ({self.status})"
