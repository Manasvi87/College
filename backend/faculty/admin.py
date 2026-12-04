from django.contrib import admin

from .models import TeachingStaffProfile


@admin.register(TeachingStaffProfile)
class TeachingStaffProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "employee_id", "department", "designation", "office_room")
    search_fields = ("user__email", "user__first_name", "user__last_name", "employee_id", "department")
    list_filter = ("department", "designation")
