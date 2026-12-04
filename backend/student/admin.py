from django.contrib import admin

from .models import StudentProfile


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "roll_number", "program", "department", "semester", "enrollment_status")
    search_fields = ("user__email", "user__first_name", "user__last_name", "roll_number", "program")
    list_filter = ("department", "semester", "enrollment_status")
