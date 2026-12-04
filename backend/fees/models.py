from decimal import Decimal

from django.conf import settings
from django.db import models


class FinanceStaffProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="finance_profile",
    )
    employee_id = models.CharField(max_length=40, unique=True, blank=True, null=True)
    designation = models.CharField(max_length=120, blank=True, default="Accounts Officer")
    section = models.CharField(max_length=120, blank=True, default="Student Fee & Payroll")
    approval_limit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    joining_date = models.DateField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.email} ({self.employee_id or 'No Employee ID'})"


class FeeRecord(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIAL = "PARTIAL", "Partial"
        PAID = "PAID", "Paid"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="fee_records",
    )
    title = models.CharField(max_length=150)
    academic_term = models.CharField(max_length=60, default="2026-27")
    total_amount = models.DecimalField(max_digits=14, decimal_places=2)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    due_date = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_fees",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def save(self, *args, **kwargs):
        if self.paid_amount >= self.total_amount and self.total_amount > 0:
            self.status = self.Status.PAID
        elif self.paid_amount > 0:
            self.status = self.Status.PARTIAL
        else:
            self.status = self.Status.PENDING
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student.email} - {self.title} ({self.status})"


class SalaryRecord(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIAL = "PARTIAL", "Partial"
        PAID = "PAID", "Paid"

    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="salary_records",
    )
    title = models.CharField(max_length=150, default="Monthly Salary")
    pay_period = models.CharField(max_length=60, default="2026-11")
    base_salary = models.DecimalField(max_digits=14, decimal_places=2)
    allowances = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    deductions = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_salary = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    payment_date = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_salaries",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def save(self, *args, **kwargs):
        base = Decimal(str(self.base_salary or 0))
        allow = Decimal(str(self.allowances or 0))
        ded = Decimal(str(self.deductions or 0))
        paid = Decimal(str(self.paid_amount or 0))
        self.net_salary = max(Decimal("0.00"), base + allow - ded)
        if paid >= self.net_salary and self.net_salary > 0:
            self.status = self.Status.PAID
        elif paid > 0:
            self.status = self.Status.PARTIAL
        else:
            self.status = self.Status.PENDING
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.staff.email} - {self.title} ({self.pay_period}: {self.status})"
