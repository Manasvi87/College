from django.contrib import admin

from .models import NonTeachingStaffProfile


@admin.register(NonTeachingStaffProfile)
class NonTeachingStaffProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "employee_id", "unit_name", "designation", "shift_timing")
    search_fields = ("user__email", "user__first_name", "user__last_name", "employee_id", "unit_name")
    list_filter = ("unit_name", "designation")
