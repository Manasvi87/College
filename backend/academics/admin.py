from django.contrib import admin

from .models import CourseOffering, Enrollment, Subject


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "department", "credits", "is_elective")
    list_filter = ("department", "is_elective")
    search_fields = ("code", "title", "department")


@admin.register(CourseOffering)
class CourseOfferingAdmin(admin.ModelAdmin):
    list_display = ("subject", "teacher", "academic_term", "section_label", "max_capacity")
    list_filter = ("academic_term", "subject__department")
    search_fields = ("subject__code", "subject__title", "teacher__email")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "offering", "status", "enrolled_at")
    list_filter = ("status", "offering__academic_term")
    search_fields = ("student__email", "offering__subject__code")
