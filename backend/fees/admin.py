from django.contrib import admin

from .models import FeeRecord, FinanceStaffProfile, SalaryRecord


@admin.register(FinanceStaffProfile)
class FinanceStaffProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "employee_id", "designation", "section", "approval_limit")
    search_fields = ("user__email", "user__first_name", "user__last_name", "employee_id")


@admin.register(FeeRecord)
class FeeRecordAdmin(admin.ModelAdmin):
    list_display = ("student", "title", "academic_term", "total_amount", "paid_amount", "status", "due_date")
    list_filter = ("status", "academic_term")
    search_fields = ("student__email", "title")


@admin.register(SalaryRecord)
class SalaryRecordAdmin(admin.ModelAdmin):
    list_display = ("staff", "title", "pay_period", "net_salary", "paid_amount", "status", "payment_date")
    list_filter = ("status", "pay_period")
    search_fields = ("staff__email", "title", "pay_period")
