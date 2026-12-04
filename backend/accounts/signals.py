from django.conf import settings
from django.db import connection, transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from academics.models import CourseOffering, Enrollment, Subject
from core.models import NonTeachingStaffProfile
from faculty.models import TeachingStaffProfile
from fees.models import FeeRecord, FinanceStaffProfile, SalaryRecord
from student.models import StudentProfile

from .excel_io import is_in_excel_import, try_write_project_excel_from_db
from .models import ExcelSyncState, User


def _schedule_excel_sync(deleted_email=None):
    if is_in_excel_import() or not getattr(settings, "AUTO_SYNC_EXCEL", True):
        return

    if deleted_email:
        pending = getattr(connection, "_pending_deleted_emails", None)
        if pending is None:
            pending = []
            connection._pending_deleted_emails = pending
        pending.append(deleted_email)

    already_queued = any(
        len(entry) >= 2 and getattr(entry[1], "_is_excel_sync", False)
        for entry in getattr(connection, "run_on_commit", [])
    )
    if already_queued:
        return

    def _run():
        deleted_list = getattr(connection, "_pending_deleted_emails", []) or []
        connection._pending_deleted_emails = []
        last_deleted = deleted_list[-1] if deleted_list else None
        try_write_project_excel_from_db(deleted_email=last_deleted)
        for extra_email in deleted_list[:-1]:
            state = ExcelSyncState.objects.filter(
                file_path=str(settings.EXCEL_WORKBOOK_PATH)
            ).first()
            if state and state.pending_excel_export:
                norm = extra_email.strip().lower()
                arr = list(state.pending_deleted_emails or [])
                if norm and norm not in arr:
                    arr.append(norm)
                    state.pending_deleted_emails = arr
                    state.save(update_fields=["pending_deleted_emails"])

    _run._is_excel_sync = True
    transaction.on_commit(_run)


@receiver(post_save, sender=User)
def sync_on_user_save(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and set(update_fields).issubset({"last_login"}):
        return
    _schedule_excel_sync()


@receiver(post_delete, sender=User)
def sync_on_user_delete(sender, instance, **kwargs):
    _schedule_excel_sync(deleted_email=instance.email)


@receiver(post_save, sender=StudentProfile)
@receiver(post_save, sender=TeachingStaffProfile)
@receiver(post_save, sender=NonTeachingStaffProfile)
@receiver(post_save, sender=FinanceStaffProfile)
@receiver(post_save, sender=FeeRecord)
@receiver(post_save, sender=SalaryRecord)
@receiver(post_save, sender=Subject)
@receiver(post_save, sender=CourseOffering)
@receiver(post_save, sender=Enrollment)
def sync_on_related_save(sender, **kwargs):
    _schedule_excel_sync()


@receiver(post_delete, sender=StudentProfile)
@receiver(post_delete, sender=TeachingStaffProfile)
@receiver(post_delete, sender=NonTeachingStaffProfile)
@receiver(post_delete, sender=FinanceStaffProfile)
@receiver(post_delete, sender=FeeRecord)
@receiver(post_delete, sender=SalaryRecord)
@receiver(post_delete, sender=Subject)
@receiver(post_delete, sender=CourseOffering)
@receiver(post_delete, sender=Enrollment)
def sync_on_related_delete(sender, **kwargs):
    _schedule_excel_sync()
