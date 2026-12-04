import csv
import io
import secrets
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import CourseOffering, Enrollment, Subject
from fees.models import FeeRecord, SalaryRecord
from student.models import StudentProfile

from .excel_io import (
    build_excel_template_bytes,
    export_database_excel_bytes,
    import_excel_workbook,
    sync_project_excel_if_modified,
    write_project_excel_from_db,
)
from .models import ExcelSyncState, LoginAuditLog, PasswordChangeOTP, User
from .notifications import (
    mask_email,
    mask_phone,
    send_onboarding_credentials_email,
    send_password_change_otp,
)
from .services import (
    SECTION_ALLOWED_ROLES,
    SECTION_LABELS,
    create_user_with_profile,
    ensure_user_profile,
    get_active_superadmin_from_session,
    record_audit_log,
    serialize_user,
)


FRONTEND_DIR = Path(settings.BASE_DIR).parent / "frontend"


def _serve_frontend_file(filename, content_type="text/html; charset=utf-8"):
    file_path = FRONTEND_DIR / filename
    if not file_path.is_file():
        raise Http404(f"Frontend file {filename} not found.")
    return FileResponse(open(file_path, "rb"), content_type=content_type)


@ensure_csrf_cookie
def home_page_view(request):
    return _serve_frontend_file("index.html")


@ensure_csrf_cookie
def login_page_view(request):
    return _serve_frontend_file("login.html")


@ensure_csrf_cookie
def change_password_page_view(request):
    if not request.user.is_authenticated:
        return redirect("/login/?next=/change-password/")
    return _serve_frontend_file("change-password.html")


@ensure_csrf_cookie
def forgot_password_page_view(request):
    return _serve_frontend_file("forgot-password.html")


def role_page_view(required_role, filename):
    @ensure_csrf_cookie
    def _view(request):
        if not request.user.is_authenticated:
            return redirect(f"/login/?next={request.path}")
        if request.user.effective_role != required_role:
            return redirect(request.user.get_dashboard_url())
        return _serve_frontend_file(filename)

    return _view


def frontend_asset_view(filename, content_type):
    def _view(request):
        return _serve_frontend_file(filename, content_type=content_type)

    return _view


def _serialize_log(log):
    return {
        "id": str(log.id),
        "event_type": log.event_type,
        "event_label": log.get_event_type_display(),
        "user_email": log.user.email,
        "user_role": log.user.get_role_display(),
        "acted_by_email": log.acted_by.email if log.acted_by else None,
        "login_section": log.login_section,
        "ip_address": log.ip_address or "",
        "created_at": log.created_at.isoformat(),
    }


def _authenticate_by_identifier(request, identifier, password):
    cleaned = (identifier or "").strip()
    if not cleaned:
        return None
    matched = User.objects.filter(Q(email__iexact=cleaned) | Q(username__iexact=cleaned)).first()
    if not matched:
        return None
    return authenticate(request, username=matched.email, password=password)


class CsrfCookieView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"ok": True})


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        sync_project_excel_if_modified()
        identifier = (request.data.get("identifier") or request.data.get("email") or "").strip()
        password = request.data.get("password") or ""
        section = (request.data.get("section") or "").strip().lower()

        if not identifier or not password:
            return Response(
                {"detail": "Username or email and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = _authenticate_by_identifier(request, identifier, password)
        if user is None:
            return Response(
                {"detail": "Invalid username/email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.is_active:
            return Response(
                {"detail": "This account has been deactivated. Contact Super Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if section and section in SECTION_ALLOWED_ROLES:
            if user.effective_role not in SECTION_ALLOWED_ROLES[section]:
                correct_section = user.get_login_section()
                return Response(
                    {
                        "detail": (
                            f"This account belongs to the {SECTION_LABELS[correct_section]} "
                            "login section. Please sign in under that section."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

        login(request, user)
        request.session["last_activity_ts"] = int(time.time())
        if user.effective_role == User.Role.SUPER_ADMIN:
            request.session["original_superadmin_id"] = str(user.id)
        else:
            request.session.pop("original_superadmin_id", None)

        ensure_user_profile(user)
        record_audit_log(
            user,
            LoginAuditLog.EventType.LOGIN,
            request,
            login_section=section or user.get_login_section(),
        )

        return Response(
            {
                "message": "Login successful.",
                "user": serialize_user(user),
                "redirect_url": user.get_dashboard_url(),
                "impersonating": False,
            }
        )


class LogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if request.user.is_authenticated:
            superadmin = get_active_superadmin_from_session(request)
            record_audit_log(
                request.user,
                LoginAuditLog.EventType.LOGOUT,
                request,
                acted_by=superadmin if superadmin and superadmin.id != request.user.id else None,
            )
        logout(request)
        return Response({"ok": True, "redirect_url": "/login/"})


class MeView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        sync_project_excel_if_modified()
        if not request.user.is_authenticated:
            return Response(
                {"authenticated": False, "detail": "Not signed in."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        superadmin = get_active_superadmin_from_session(request)
        impersonating = bool(superadmin and superadmin.id != request.user.id)
        recent_logs = LoginAuditLog.objects.filter(user=request.user).select_related("acted_by")[:8]

        return Response(
            {
                "authenticated": True,
                "user": serialize_user(request.user),
                "impersonating": impersonating,
                "can_switch_without_password": bool(superadmin),
                "original_superadmin": (
                    {
                        "id": str(superadmin.id),
                        "email": superadmin.email,
                        "full_name": f"{superadmin.first_name} {superadmin.last_name}".strip()
                        or superadmin.username,
                    }
                    if superadmin
                    else None
                ),
                "recent_logs": [_serialize_log(item) for item in recent_logs],
            }
        )


class SuperAdminSwitchUserView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        superadmin = get_active_superadmin_from_session(request)
        if not superadmin:
            return Response(
                {
                    "detail": (
                        "Only Super Admin can shift between user accounts without entering a password."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        target_id = request.data.get("target_user_id")
        target_email = (request.data.get("email") or "").strip()

        if target_id:
            target_user = User.objects.filter(id=target_id, is_active=True).first()
        elif target_email:
            target_user = User.objects.filter(email__iexact=target_email, is_active=True).first()
        else:
            return Response(
                {"detail": "target_user_id or email is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not target_user:
            return Response(
                {"detail": "Target active user not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        login(request, target_user)
        request.session["last_activity_ts"] = int(time.time())
        request.session["original_superadmin_id"] = str(superadmin.id)

        ensure_user_profile(target_user)
        record_audit_log(
            target_user,
            LoginAuditLog.EventType.SWITCH_USER,
            request,
            acted_by=superadmin,
        )

        return Response(
            {
                "message": f"Switched to {target_user.email}",
                "user": serialize_user(target_user),
                "redirect_url": target_user.get_dashboard_url(),
                "impersonating": target_user.id != superadmin.id,
            }
        )


class ReturnToSuperAdminView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        superadmin = get_active_superadmin_from_session(request)
        if not superadmin:
            return Response(
                {"detail": "No active Super Admin session found."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, superadmin)
        request.session["last_activity_ts"] = int(time.time())
        request.session["original_superadmin_id"] = str(superadmin.id)
        record_audit_log(
            superadmin,
            LoginAuditLog.EventType.RETURN_SUPERADMIN,
            request,
            acted_by=superadmin,
        )

        return Response(
            {
                "message": "Returned to Super Admin account.",
                "user": serialize_user(superadmin),
                "redirect_url": superadmin.get_dashboard_url(),
                "impersonating": False,
            }
        )


class PasswordSwitchAccountView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        sync_project_excel_if_modified()
        identifier = (request.data.get("identifier") or request.data.get("email") or "").strip()
        password = request.data.get("password") or ""

        if not identifier or not password:
            return Response(
                {"detail": "Username or email and password are required to switch accounts."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        target_user = _authenticate_by_identifier(request, identifier, password)
        if target_user is None:
            return Response(
                {"detail": "Invalid username/email or password. Account switch denied."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not target_user.is_active:
            return Response(
                {"detail": "Target account is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, target_user)
        request.session["last_activity_ts"] = int(time.time())
        if target_user.effective_role == User.Role.SUPER_ADMIN:
            request.session["original_superadmin_id"] = str(target_user.id)
        else:
            request.session.pop("original_superadmin_id", None)

        ensure_user_profile(target_user)
        record_audit_log(
            target_user,
            LoginAuditLog.EventType.LOGIN,
            request,
            login_section=target_user.get_login_section(),
        )

        return Response(
            {
                "message": "Account switched after password verification.",
                "user": serialize_user(target_user),
                "redirect_url": target_user.get_dashboard_url(),
                "impersonating": False,
            }
        )


class RequestPasswordOTPView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        raw_channel = (request.data.get("channel") or "EMAIL").strip().upper()
        if raw_channel not in PasswordChangeOTP.Channel.values:
            return Response(
                {"detail": "Channel must be 'email' or 'phone'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if raw_channel == PasswordChangeOTP.Channel.EMAIL:
            if not user.email:
                return Response(
                    {"detail": "No registered email found on your account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            destination = user.email
            masked = mask_email(user.email)
        else:
            if not user.phone:
                return Response(
                    {
                        "detail": (
                            "No registered phone number found on your account. "
                            "Save a phone number in your profile first or choose Email OTP."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            destination = user.phone
            masked = mask_phone(user.phone)

        raw_code = f"{secrets.randbelow(1_000_000):06d}"
        PasswordChangeOTP.create_otp(
            user=user,
            channel=raw_channel,
            destination=destination,
            raw_code=raw_code,
        )
        delivery = send_password_change_otp(user, raw_channel, raw_code)
        if not delivery.get("sent"):
            return Response(
                {"detail": f"Could not send OTP: {delivery.get('error', 'Unknown error')}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "message": f"Verification OTP sent to {masked} ({delivery.get('mode')}).",
                "channel": raw_channel,
                "destination": masked,
                "delivery_mode": delivery.get("mode"),
            }
        )


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        current_password = request.data.get("current_password") or ""
        otp_code = (request.data.get("otp_code") or "").strip()
        new_password = request.data.get("new_password") or ""
        confirm_password = request.data.get("confirm_password") or ""

        if not current_password or not otp_code or not new_password or not confirm_password:
            return Response(
                {
                    "detail": (
                        "Current password, 6-digit OTP, new password, and confirmation are required."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp_obj = PasswordChangeOTP.objects.filter(user=user, is_used=False).first()
        if not otp_obj:
            return Response(
                {"detail": "Please request an OTP first before changing your password."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if otp_obj.is_expired():
            return Response(
                {"detail": "OTP has expired. Please request a new OTP."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if otp_obj.attempts >= 5:
            return Response(
                {"detail": "Too many invalid OTP attempts. Please request a new OTP."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not otp_obj.verify_code(otp_code):
            return Response(
                {"detail": "Invalid OTP code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not user.check_password(current_password):
            return Response(
                {"detail": "Current password is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_password != confirm_password:
            return Response(
                {"detail": "New password and confirmation do not match."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {"detail": " ".join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp_obj.is_used = True
        otp_obj.save(update_fields=["is_used"])

        user.set_password(new_password)
        user.must_change_password = False
        user.password_updated_at = timezone.now()
        user.save(update_fields=["password", "must_change_password", "password_updated_at"])
        update_session_auth_hash(request, user)

        record_audit_log(
            user,
            LoginAuditLog.EventType.PASSWORD_CHANGED,
            request,
        )

        return Response(
            {
                "message": "OTP verified and password updated successfully.",
                "user": serialize_user(user),
                "redirect_url": user.get_dashboard_url(),
            }
        )


class RequestForgotPasswordOTPView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        sync_project_excel_if_modified()
        identifier = (request.data.get("identifier") or request.data.get("email") or "").strip()
        raw_channel = (request.data.get("channel") or "EMAIL").strip().upper()
        if not identifier:
            return Response(
                {"detail": "Username or email is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if raw_channel not in PasswordChangeOTP.Channel.values:
            return Response(
                {"detail": "Channel must be 'email' or 'phone'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(
            Q(email__iexact=identifier) | Q(username__iexact=identifier),
            is_active=True,
        ).first()
        if not user:
            return Response(
                {"detail": "No active account found with that username or email."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if raw_channel == PasswordChangeOTP.Channel.EMAIL:
            if not user.email:
                return Response(
                    {"detail": "No registered email found on that account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            destination = user.email
            masked = mask_email(user.email)
        else:
            if not user.phone:
                return Response(
                    {"detail": "No registered phone number on that account. Please choose Email OTP."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            destination = user.phone
            masked = mask_phone(user.phone)

        raw_code = f"{secrets.randbelow(1_000_000):06d}"
        PasswordChangeOTP.create_otp(
            user=user,
            channel=raw_channel,
            destination=destination,
            raw_code=raw_code,
        )
        delivery = send_password_change_otp(user, raw_channel, raw_code)
        if not delivery.get("sent"):
            return Response(
                {"detail": f"Could not send OTP: {delivery.get('error', 'Unknown error')}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "message": f"Verification OTP sent to {masked} ({delivery.get('mode')}).",
                "channel": raw_channel,
                "destination": masked,
            }
        )


class ResetPasswordWithOTPView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        sync_project_excel_if_modified()
        identifier = (request.data.get("identifier") or request.data.get("email") or "").strip()
        otp_code = (request.data.get("otp_code") or "").strip()
        new_password = request.data.get("new_password") or ""
        confirm_password = request.data.get("confirm_password") or ""

        if not identifier or not otp_code or not new_password or not confirm_password:
            return Response(
                {"detail": "Username/email, 6-digit OTP, new password, and confirmation are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(
            Q(email__iexact=identifier) | Q(username__iexact=identifier),
            is_active=True,
        ).first()
        if not user:
            return Response(
                {"detail": "No active account found with that username or email."},
                status=status.HTTP_404_NOT_FOUND,
            )

        otp_obj = PasswordChangeOTP.objects.filter(user=user, is_used=False).first()
        if not otp_obj:
            return Response(
                {"detail": "Please request an OTP first."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if otp_obj.is_expired():
            return Response(
                {"detail": "OTP has expired. Please request a new OTP."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if otp_obj.attempts >= 5:
            return Response(
                {"detail": "Too many invalid OTP attempts. Please request a new OTP."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not otp_obj.verify_code(otp_code):
            return Response(
                {"detail": "Invalid OTP code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if new_password != confirm_password:
            return Response(
                {"detail": "New password and confirmation do not match."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {"detail": " ".join(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp_obj.is_used = True
        otp_obj.save(update_fields=["is_used"])

        user.set_password(new_password)
        user.must_change_password = False
        user.password_updated_at = timezone.now()
        user.save(update_fields=["password", "must_change_password", "password_updated_at"])

        record_audit_log(
            user,
            LoginAuditLog.EventType.FORGOT_PASSWORD_RESET,
            request,
        )

        return Response(
            {
                "message": "OTP verified and password reset. You can now sign in with your new password.",
                "redirect_url": "/login/",
            }
        )


class ProfileUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"user": serialize_user(request.user)})

    def patch(self, request):
        user = request.user
        data = request.data

        for field in ("first_name", "last_name", "phone"):
            if field in data and data[field] is not None:
                setattr(user, field, str(data[field]).strip())
        user.save()

        safe_profile_fields_by_role = {
            User.Role.STUDENT: {"address", "guardian_name", "guardian_phone", "guardian_email"},
            User.Role.TEACHING_STAFF: {"qualification", "specialization", "office_room"},
            User.Role.NON_TEACHING_STAFF: {"shift_timing", "work_location"},
            User.Role.FINANCE: {"section"},
        }
        allowed = safe_profile_fields_by_role.get(user.effective_role, set())
        profile_input = data.get("profile") if isinstance(data.get("profile"), dict) else data
        filtered_profile = {k: v for k, v in profile_input.items() if k in allowed}
        ensure_user_profile(user, filtered_profile)

        sync_state = ExcelSyncState.objects.filter(file_path=str(settings.EXCEL_WORKBOOK_PATH)).first()
        if sync_state and sync_state.pending_excel_export:
            msg = "Profile saved! Close college_data.xlsx in Excel and refresh to update the spreadsheet."
        else:
            msg = "Profile saved."
        return Response({"message": msg, "user": serialize_user(user)})


class StudentDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.STUDENT:
            return Response(
                {"detail": "Access restricted to Student accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )

        fees = FeeRecord.objects.filter(student=request.user)
        fee_list = [
            {
                "id": f.id,
                "title": f.title,
                "academic_term": f.academic_term,
                "total_amount": str(f.total_amount),
                "paid_amount": str(f.paid_amount),
                "status": f.status,
                "due_date": f.due_date.isoformat() if f.due_date else None,
            }
            for f in fees
        ]

        enrollments = (
            Enrollment.objects.filter(student=request.user, status=Enrollment.Status.ENROLLED)
            .select_related("offering", "offering__subject", "offering__teacher", "offering__teacher__teaching_profile")
            .order_by("offering__subject__code")
        )
        enrolled_courses = []
        for enr in enrollments:
            off = enr.offering
            subj = off.subject
            teacher = off.teacher
            t_prof = getattr(teacher, "teaching_profile", None) if teacher else None
            enrolled_courses.append(
                {
                    "id": enr.id,
                    "subject_code": subj.code,
                    "subject_title": subj.title,
                    "subject_department": subj.department,
                    "is_elective": subj.is_elective,
                    "credits": subj.credits,
                    "academic_term": off.academic_term,
                    "section_label": off.section_label,
                    "teacher_name": (
                        f"{teacher.first_name} {teacher.last_name}".strip() or teacher.username
                        if teacher
                        else "TBA"
                    ),
                    "teacher_department": t_prof.department if t_prof else "",
                }
            )

        return Response(
            {
                "user": serialize_user(request.user),
                "fee_records": fee_list,
                "enrollments": enrolled_courses,
            }
        )


def _serialize_salary_records(records):
    """Serialize SalaryRecord queryset entries for staff and finance portals."""
    return [
        {
            "id": r.id,
            "staff_id": str(r.staff.id),
            "staff_email": r.staff.email,
            "staff_name": f"{r.staff.first_name} {r.staff.last_name}".strip() or r.staff.username,
            "staff_role": r.staff.get_role_display(),
            "title": r.title,
            "pay_period": r.pay_period,
            "base_salary": str(r.base_salary),
            "allowances": str(r.allowances),
            "deductions": str(r.deductions),
            "net_salary": str(r.net_salary),
            "paid_amount": str(r.paid_amount),
            "status": r.status,
            "payment_date": r.payment_date.isoformat() if r.payment_date else None,
        }
        for r in records
    ]


class TeachingStaffDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.TEACHING_STAFF:
            return Response(
                {"detail": "Access restricted to Teaching Staff accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )

        offerings_qs = (
            CourseOffering.objects.filter(teacher=request.user)
            .select_related("subject")
            .prefetch_related("enrollments__student__student_profile")
        )

        offerings_data = []
        enrolled_students_map = {}

        for off in offerings_qs:
            active_enrollments = [
                e for e in off.enrollments.all()
                if e.status == Enrollment.Status.ENROLLED and e.student.is_active
            ]
            offering_students = []
            for enr in active_enrollments:
                stu = enr.student
                prof = getattr(stu, "student_profile", None)
                stu_row = {
                    "id": str(stu.id),
                    "full_name": f"{stu.first_name} {stu.last_name}".strip() or stu.username,
                    "email": stu.email,
                    "roll_number": prof.roll_number if prof else "",
                    "program": prof.program if prof else "Undecided",
                    "department": prof.department if prof else "General Studies",
                    "semester": prof.semester if prof else 1,
                    "subject_code": off.subject.code,
                    "subject_title": off.subject.title,
                }
                offering_students.append(stu_row)
                enrolled_students_map.setdefault(str(stu.id), stu_row)

            offerings_data.append(
                {
                    "id": off.id,
                    "subject_code": off.subject.code,
                    "subject_title": off.subject.title,
                    "subject_department": off.subject.department,
                    "is_elective": off.subject.is_elective,
                    "credits": off.subject.credits,
                    "academic_term": off.academic_term,
                    "section_label": off.section_label,
                    "enrolled_count": len(offering_students),
                    "students": offering_students,
                }
            )

        salary_records = SalaryRecord.objects.select_related("staff").filter(staff=request.user)

        return Response(
            {
                "user": serialize_user(request.user),
                "offerings": offerings_data,
                "students": list(enrolled_students_map.values()),
                "salary_records": _serialize_salary_records(salary_records),
            }
        )


class NonTeachingStaffDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.NON_TEACHING_STAFF:
            return Response(
                {"detail": "Access restricted to Non-Teaching Staff accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )

        role_counts = {
            row["role"]: row["total"]
            for row in User.objects.filter(is_active=True)
            .values("role")
            .annotate(total=Count("id"))
        }
        salary_records = SalaryRecord.objects.select_related("staff").filter(staff=request.user)
        return Response(
            {
                "user": serialize_user(request.user),
                "campus_counts": role_counts,
                "salary_records": _serialize_salary_records(salary_records),
            }
        )


class FinanceDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.FINANCE:
            return Response(
                {"detail": "Access restricted to Finance Department accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )

        records = FeeRecord.objects.select_related("student", "student__student_profile", "recorded_by").all()
        agg = records.aggregate(
            total_billed=Sum("total_amount"),
            total_collected=Sum("paid_amount"),
        )
        students = (
            User.objects.filter(role=User.Role.STUDENT, is_active=True)
            .select_related("student_profile")
            .order_by("email")
        )

        salary_records = SalaryRecord.objects.select_related("staff", "recorded_by").all()
        salary_agg = salary_records.aggregate(
            total_payroll=Sum("net_salary"),
            total_paid=Sum("paid_amount"),
        )
        staff_members = (
            User.objects.filter(is_active=True)
            .exclude(role=User.Role.STUDENT)
            .order_by("email")
        )

        def _fmt_money(val):
            return str(Decimal(str(val or "0")).quantize(Decimal("0.01")))

        return Response(
            {
                "user": serialize_user(request.user),
                "summary": {
                    "total_billed": _fmt_money(agg["total_billed"]),
                    "total_collected": _fmt_money(agg["total_collected"]),
                    "record_count": records.count(),
                },
                "fee_records": [
                    {
                        "id": r.id,
                        "student_id": str(r.student.id),
                        "student_roll_number": (
                            r.student.student_profile.roll_number
                            if getattr(r.student, "student_profile", None)
                            and r.student.student_profile.roll_number
                            else ""
                        ),
                        "student_email": r.student.email,
                        "student_name": f"{r.student.first_name} {r.student.last_name}".strip()
                        or r.student.username,
                        "title": r.title,
                        "academic_term": r.academic_term,
                        "total_amount": str(r.total_amount),
                        "paid_amount": str(r.paid_amount),
                        "status": r.status,
                        "due_date": r.due_date.isoformat() if r.due_date else None,
                    }
                    for r in records
                ],
                "students": [
                    {
                        "id": str(s.id),
                        "roll_number": (
                            s.student_profile.roll_number
                            if getattr(s, "student_profile", None)
                            and s.student_profile.roll_number
                            else ""
                        ),
                        "email": s.email,
                        "full_name": f"{s.first_name} {s.last_name}".strip() or s.username,
                    }
                    for s in students
                ],
                "salary_summary": {
                    "total_payroll": _fmt_money(salary_agg["total_payroll"]),
                    "total_paid": _fmt_money(salary_agg["total_paid"]),
                    "record_count": salary_records.count(),
                },
                "salary_records": _serialize_salary_records(salary_records),
                "staff_members": [
                    {
                        "id": str(member.id),
                        "email": member.email,
                        "full_name": f"{member.first_name} {member.last_name}".strip() or member.username,
                        "role": member.get_role_display(),
                    }
                    for member in staff_members
                ],
            }
        )

    def _create_salary_record(self, request):
        staff_id = request.data.get("staff_id")
        title = (request.data.get("title") or "").strip()
        pay_period = (request.data.get("pay_period") or "2026-11").strip()
        payment_date = request.data.get("payment_date") or None

        try:
            base_salary = Decimal(str(request.data.get("base_salary")))
            allowances = Decimal(str(request.data.get("allowances") or "0"))
            deductions = Decimal(str(request.data.get("deductions") or "0"))
            paid_amount = Decimal(str(request.data.get("paid_amount") or "0"))
        except (InvalidOperation, TypeError, ValueError):
            return Response(
                {"detail": "Valid salary amounts are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not staff_id or not title:
            return Response(
                {"detail": "staff_id and title are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        staff = User.objects.filter(id=staff_id).exclude(role=User.Role.STUDENT).first()
        if not staff:
            return Response(
                {"detail": "Selected staff member not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        salary_record = SalaryRecord.objects.create(
            staff=staff,
            title=title,
            pay_period=pay_period,
            base_salary=base_salary,
            allowances=allowances,
            deductions=deductions,
            paid_amount=paid_amount,
            payment_date=payment_date,
            recorded_by=request.user,
        )
        return Response(
            {
                "message": "Salary record saved.",
                "id": salary_record.id,
            },
            status=status.HTTP_201_CREATED,
        )

    def post(self, request):
        if request.user.effective_role != User.Role.FINANCE:
            return Response(
                {"detail": "Access restricted to Finance Department accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )

        record_type = (request.data.get("record_type") or "fee").strip().lower()
        if record_type == "salary":
            return self._create_salary_record(request)

        student_id = request.data.get("student_id")
        title = (request.data.get("title") or "").strip()
        academic_term = (request.data.get("academic_term") or "2026-27").strip()
        due_date = request.data.get("due_date") or None

        try:
            total_amount = Decimal(str(request.data.get("total_amount")))
            paid_amount = Decimal(str(request.data.get("paid_amount") or "0"))
        except (InvalidOperation, TypeError, ValueError):
            return Response(
                {"detail": "Valid total_amount and paid_amount are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not student_id or not title:
            return Response(
                {"detail": "student_id and title are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        student = User.objects.filter(id=student_id, role=User.Role.STUDENT).first()
        if not student:
            return Response(
                {"detail": "Selected student not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        record = FeeRecord.objects.create(
            student=student,
            title=title,
            academic_term=academic_term,
            total_amount=total_amount,
            paid_amount=paid_amount,
            due_date=due_date,
            recorded_by=request.user,
        )
        return Response(
            {
                "message": "Fee record saved.",
                "id": record.id,
            },
            status=status.HTTP_201_CREATED,
        )


class SuperAdminUsersView(APIView):
    permission_classes = [IsAuthenticated]

    def _require_superadmin(self, request):
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response(
                {"detail": "Access restricted to Super Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return None

    def get(self, request):
        sync_project_excel_if_modified()
        denied = self._require_superadmin(request)
        if denied:
            return denied

        users = User.objects.all().order_by("role", "email")
        role_counts = {
            row["role"]: row["total"]
            for row in User.objects.values("role").annotate(total=Count("id"))
        }
        audit_logs = LoginAuditLog.objects.select_related("user", "acted_by")[:25]

        return Response(
            {
                "user": serialize_user(request.user),
                "role_counts": role_counts,
                "users": [serialize_user(u) for u in users],
                "audit_logs": [_serialize_log(item) for item in audit_logs],
            }
        )

    def post(self, request):
        denied = self._require_superadmin(request)
        if denied:
            return denied

        raw_send_email = request.data.get("send_credentials_email", True)
        if isinstance(raw_send_email, str):
            send_email_flag = raw_send_email.strip().lower() in {"1", "true", "yes", "on"}
        else:
            send_email_flag = bool(raw_send_email)

        raw_pw = request.data.get("password") or ""
        try:
            created = create_user_with_profile(request.data, default_must_change=False)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        email_result = None
        if send_email_flag:
            login_url = request.build_absolute_uri("/login/")
            email_result = send_onboarding_credentials_email(created, raw_pw, login_url=login_url)

        msg = f"Created {created.get_role_display()} account (username: {created.username}) for {created.email}."
        if email_result and email_result.get("sent"):
            msg += f" Credentials email sent ({email_result.get('mode')})."
        elif email_result and not email_result.get("sent"):
            msg += f" Warning: credentials email failed ({email_result.get('error')})."

        return Response(
            {
                "message": msg,
                "user": serialize_user(created),
                "email_result": email_result,
            },
            status=status.HTTP_201_CREATED,
        )

    def patch(self, request):
        denied = self._require_superadmin(request)
        if denied:
            return denied

        user_id = request.data.get("user_id")
        target = User.objects.filter(id=user_id).first()
        if not target:
            return Response({"detail": "User not found."}, status=status.HTTP_404_NOT_FOUND)

        if "is_active" in request.data:
            if target.id == request.user.id and not bool(request.data["is_active"]):
                return Response(
                    {"detail": "You cannot deactivate your own active Admin account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            target.is_active = bool(request.data["is_active"])
            target.save(update_fields=["is_active"])

        return Response({"message": "User updated.", "user": serialize_user(target)})


class BulkImportUsersView(APIView):
    permission_classes = [IsAuthenticated]

    CSV_HEADERS = [
        "email",
        "first_name",
        "last_name",
        "role",
        "temporary_password",
        "phone",
        "roll_number",
        "program",
        "department",
        "semester",
        "batch_year",
        "employee_id",
        "designation",
        "unit_name",
        "section",
    ]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response(
                {"detail": "Access restricted to Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(self.CSV_HEADERS)
        writer.writerow([
            "asha.student@brilliance.edu", "Asha", "Verma", "STUDENT", "TempPass!101", "+91-9800000001",
            "BA-2026-001", "B.Tech CSE", "Computer Science", "1", "2026", "", "", "", ""
        ])
        writer.writerow([
            "raj.faculty@brilliance.edu", "Raj", "Sharma", "TEACHING_STAFF", "TempPass!102", "+91-9800000002",
            "", "", "Computer Science", "", "", "FAC-101", "Assistant Professor", "", ""
        ])
        writer.writerow([
            "kiran.office@brilliance.edu", "Kiran", "Nair", "NON_TEACHING_STAFF", "TempPass!103", "+91-9800000003",
            "", "", "", "", "", "NTS-201", "Office Coordinator", "Admissions Office", ""
        ])
        writer.writerow([
            "meera.finance@brilliance.edu", "Meera", "Iyer", "FINANCE", "TempPass!104", "+91-9800000004",
            "", "", "", "", "", "FIN-301", "Accounts Officer", "", "Student Fee & Payroll"
        ])

        response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="users_import_template.csv"'
        return response

    def post(self, request):
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response(
                {"detail": "Access restricted to Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        uploaded_file = request.FILES.get("file")
        csv_text = request.data.get("csv_text") or ""

        if uploaded_file:
            raw_bytes = uploaded_file.read()
            lower_name = uploaded_file.name.lower()
            if lower_name.endswith(".xlsx"):
                default_password = (request.data.get("default_password") or "").strip()
                raw_send_email = request.data.get("send_credentials_email", True)
                if isinstance(raw_send_email, str):
                    send_email_flag = raw_send_email.strip().lower() in {"1", "true", "yes", "on"}
                else:
                    send_email_flag = bool(raw_send_email)

                try:
                    result = import_excel_workbook(
                        raw_bytes,
                        default_password=default_password,
                        send_credentials_email=send_email_flag,
                        upsert=True,
                        login_url=request.build_absolute_uri("/login/"),
                    )
                except Exception as exc:
                    return Response(
                        {"detail": f"Could not read Excel workbook: {exc}"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                msg = (
                    f"Imported {result['created_count']} user(s), "
                    f"updated {result['updated_count']} user(s), "
                    f"{result['offerings_created']} offering(s), "
                    f"{result['enrollments_created']} enrollment(s), "
                    f"{result['fees_synced']} fee(s), "
                    f"{result['salaries_synced']} salary record(s) "
                    f"({result['emails_sent']} email(s) sent); "
                    f"{result['skipped_count']} row(s) skipped."
                )
                any_applied = any(
                    result[k] > 0
                    for k in (
                        "created_count",
                        "updated_count",
                        "offerings_created",
                        "enrollments_created",
                        "fees_synced",
                        "salaries_synced",
                    )
                )
                return Response(
                    {"message": msg, **result},
                    status=status.HTTP_201_CREATED if any_applied else status.HTTP_400_BAD_REQUEST,
                )

            if lower_name.endswith(".xls"):
                return Response(
                    {"detail": "Legacy .xls files are not supported. Please save as .xlsx or .csv."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                csv_text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                return Response(
                    {"detail": "File must be a UTF-8 CSV or .xlsx Excel workbook."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if not csv_text.strip():
            return Response(
                {"detail": "Please upload a CSV file or provide CSV rows."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        default_password = (request.data.get("default_password") or "").strip()
        raw_must_change = request.data.get("must_change_password")
        if raw_must_change is None:
            must_change = False
        elif isinstance(raw_must_change, str):
            must_change = raw_must_change.strip().lower() in {"1", "true", "yes", "on"}
        else:
            must_change = bool(raw_must_change)

        raw_send_email = request.data.get("send_credentials_email", True)
        if isinstance(raw_send_email, str):
            send_email_flag = raw_send_email.strip().lower() in {"1", "true", "yes", "on"}
        else:
            send_email_flag = bool(raw_send_email)

        reader = csv.DictReader(io.StringIO(csv_text))
        if not reader.fieldnames:
            return Response(
                {"detail": "CSV header row is missing."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        created_users = []
        errors = []
        emails_sent = 0
        login_url = request.build_absolute_uri("/login/")
        profile_keys = {
            "roll_number",
            "program",
            "department",
            "semester",
            "batch_year",
            "employee_id",
            "designation",
            "unit_name",
            "section",
        }

        for row_num, raw_row in enumerate(reader, start=2):
            row = {
                (k or "").strip().lower(): (v or "").strip()
                for k, v in raw_row.items()
                if k is not None
            }
            if not any(row.values()):
                continue

            pw = row.get("temporary_password") or row.get("password") or default_password
            profile_payload = {k: row[k] for k in profile_keys if row.get(k)}

            payload = {
                "email": row.get("email", ""),
                "username": row.get("username", ""),
                "first_name": row.get("first_name", ""),
                "last_name": row.get("last_name", ""),
                "phone": row.get("phone", ""),
                "role": row.get("role", ""),
                "password": pw,
                "must_change_password": must_change,
                "profile": profile_payload,
            }

            try:
                with transaction.atomic():
                    user = create_user_with_profile(payload, default_must_change=must_change)
                    created_users.append(serialize_user(user))
                if send_email_flag:
                    res = send_onboarding_credentials_email(user, pw, login_url=login_url)
                    if res.get("sent"):
                        emails_sent += 1
            except Exception as exc:
                errors.append(
                    {
                        "row": row_num,
                        "email": row.get("email", ""),
                        "error": str(exc),
                    }
                )

        return Response(
            {
                "message": (
                    f"Imported {len(created_users)} user(s) ({emails_sent} credentials email(s) sent); "
                    f"{len(errors)} row(s) skipped."
                ),
                "created_count": len(created_users),
                "emails_sent": emails_sent,
                "skipped_count": len(errors),
                "created_users": created_users,
                "errors": errors,
            },
            status=status.HTTP_201_CREATED if created_users else status.HTTP_400_BAD_REQUEST,
        )


class SendCredentialsEmailView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response(
                {"detail": "Access restricted to Admin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        user_id = request.data.get("user_id")
        new_password = (request.data.get("password") or "").strip()
        target = User.objects.filter(id=user_id, is_active=True).first()
        if not target:
            return Response({"detail": "Active user not found."}, status=status.HTTP_404_NOT_FOUND)

        if not new_password:
            new_password = secrets.token_urlsafe(9)

        target.set_password(new_password)
        target.password_updated_at = timezone.now()
        target.save(update_fields=["password", "password_updated_at"])

        login_url = request.build_absolute_uri("/login/")
        result = send_onboarding_credentials_email(target, new_password, login_url=login_url)
        if not result.get("sent"):
            return Response(
                {"detail": f"Password updated, but email failed: {result.get('error')}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "message": (
                    f"Credentials email sent to {target.email} "
                    f"(username: {target.username}, mode: {result.get('mode')})."
                ),
                "delivery_mode": result.get("mode"),
            }
        )


class ExcelTemplateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response({"detail": "Access restricted to Admin."}, status=status.HTTP_403_FORBIDDEN)
        data = build_excel_template_bytes()
        resp = HttpResponse(
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = 'attachment; filename="college_import_template.xlsx"'
        return resp


class ExcelExportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response({"detail": "Access restricted to Admin."}, status=status.HTTP_403_FORBIDDEN)
        data = export_database_excel_bytes()
        resp = HttpResponse(
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = 'attachment; filename="college_records_export.xlsx"'
        return resp


class AcademicsManageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sync_project_excel_if_modified()
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response({"detail": "Access restricted to Admin."}, status=status.HTTP_403_FORBIDDEN)

        offerings = (
            CourseOffering.objects.select_related("subject", "teacher", "teacher__teaching_profile")
            .annotate(enrolled_count=Count("enrollments", filter=Q(enrollments__status=Enrollment.Status.ENROLLED)))
            .order_by("subject__code", "academic_term")
        )
        teachers = (
            User.objects.filter(role=User.Role.TEACHING_STAFF, is_active=True)
            .select_related("teaching_profile")
            .order_by("email")
        )
        students = (
            User.objects.filter(role=User.Role.STUDENT, is_active=True)
            .select_related("student_profile")
            .order_by("email")
        )
        return Response(
            {
                "offerings": [
                    {
                        "id": o.id,
                        "subject_code": o.subject.code,
                        "subject_title": o.subject.title,
                        "subject_department": o.subject.department,
                        "is_elective": o.subject.is_elective,
                        "credits": o.subject.credits,
                        "academic_term": o.academic_term,
                        "section_label": o.section_label,
                        "teacher_email": o.teacher.email if o.teacher else "",
                        "teacher_name": (
                            f"{o.teacher.first_name} {o.teacher.last_name}".strip() or o.teacher.username
                            if o.teacher
                            else "Unassigned"
                        ),
                        "teacher_department": (
                            o.teacher.teaching_profile.department
                            if o.teacher and hasattr(o.teacher, "teaching_profile")
                            else ""
                        ),
                        "enrolled_count": o.enrolled_count,
                    }
                    for o in offerings
                ],
                "teachers": [
                    {
                        "id": str(t.id),
                        "email": t.email,
                        "full_name": f"{t.first_name} {t.last_name}".strip() or t.username,
                        "department": (
                            t.teaching_profile.department if hasattr(t, "teaching_profile") else ""
                        ),
                    }
                    for t in teachers
                ],
                "students": [
                    {
                        "id": str(s.id),
                        "email": s.email,
                        "full_name": f"{s.first_name} {s.last_name}".strip() or s.username,
                        "department": (
                            s.student_profile.department if hasattr(s, "student_profile") else ""
                        ),
                        "roll_number": (
                            s.student_profile.roll_number if hasattr(s, "student_profile") else ""
                        ),
                    }
                    for s in students
                ],
            }
        )

    def post(self, request):
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response({"detail": "Access restricted to Admin."}, status=status.HTTP_403_FORBIDDEN)

        action = (request.data.get("action") or "create_offering").strip()

        if action == "create_offering":
            code = (request.data.get("subject_code") or "").strip().upper()
            title = (request.data.get("subject_title") or "").strip()
            department = (request.data.get("subject_department") or "General Studies").strip()
            is_elective = bool(request.data.get("is_elective", False))
            academic_term = (request.data.get("academic_term") or "2026-27").strip()
            section_label = (request.data.get("section_label") or "A").strip()
            teacher_id = request.data.get("teacher_id")

            if not code or not title:
                return Response(
                    {"detail": "Subject code and title are required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            teacher = None
            if teacher_id:
                teacher = User.objects.filter(id=teacher_id, role=User.Role.TEACHING_STAFF).first()
                if not teacher:
                    return Response({"detail": "Selected teacher not found."}, status=status.HTTP_404_NOT_FOUND)

            subj, _ = Subject.objects.get_or_create(
                code=code,
                defaults={
                    "title": title,
                    "department": department,
                    "is_elective": is_elective,
                    "credits": int(request.data.get("credits") or 3),
                },
            )
            offering, _ = CourseOffering.objects.update_or_create(
                subject=subj,
                academic_term=academic_term,
                section_label=section_label,
                defaults={"teacher": teacher},
            )
            return Response(
                {"message": f"Saved course offering {subj.code} ({academic_term}-{section_label}).", "id": offering.id},
                status=status.HTTP_201_CREATED,
            )

        if action == "enroll_students":
            offering_id = request.data.get("offering_id")
            offering = CourseOffering.objects.filter(id=offering_id).first()
            if not offering:
                return Response({"detail": "Course offering not found."}, status=status.HTTP_404_NOT_FOUND)

            student_ids = request.data.get("student_ids") or []
            if isinstance(student_ids, str):
                student_ids = [student_ids]
            department_filter = (request.data.get("department") or "").strip()

            qs = User.objects.filter(role=User.Role.STUDENT, is_active=True)
            if student_ids:
                qs = qs.filter(id__in=student_ids)
            elif department_filter:
                qs = qs.filter(student_profile__department__iexact=department_filter)
            else:
                return Response(
                    {"detail": "Select student(s) or a department to enroll."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            added = 0
            for stu in qs:
                _, created = Enrollment.objects.update_or_create(
                    student=stu,
                    offering=offering,
                    defaults={"status": Enrollment.Status.ENROLLED},
                )
                if created:
                    added += 1

            return Response(
                {"message": f"Enrolled {added} new student(s) into {offering.subject.code}.", "enrolled_added": added}
            )

        return Response({"detail": "Unsupported action."}, status=status.HTTP_400_BAD_REQUEST)


class ProjectExcelSyncView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response({"detail": "Access restricted to Admin."}, status=status.HTTP_403_FORBIDDEN)

        excel_path = Path(settings.EXCEL_WORKBOOK_PATH)
        state = ExcelSyncState.objects.filter(file_path=str(excel_path)).first()
        return Response(
            {
                "file_path": str(excel_path),
                "exists": excel_path.is_file(),
                "pending_excel_export": bool(state and state.pending_excel_export),
                "last_synced_at": state.last_synced_at.isoformat() if state else None,
                "last_summary": state.last_summary if state else "Not synced yet.",
            }
        )

    def post(self, request):
        if request.user.effective_role != User.Role.SUPER_ADMIN:
            return Response({"detail": "Access restricted to Admin."}, status=status.HTTP_403_FORBIDDEN)

        action = (request.data.get("action") or "pull").strip().lower()
        if action == "push":
            try:
                path = write_project_excel_from_db()
                return Response({"message": f"Saved current portal records to {path}.", "file_path": path})
            except PermissionError:
                return Response(
                    {
                        "detail": (
                            "college_data.xlsx is currently open in Microsoft Excel. "
                            "Please close Excel first and click Save again."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        result = sync_project_excel_if_modified(force=True)
        if result is None:
            return Response(
                {"detail": f"File {settings.EXCEL_WORKBOOK_PATH} not found or currently locked by Excel."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "message": (
                    f"Synced college_data.xlsx: {result['created_count']} created, "
                    f"{result['updated_count']} updated, "
                    f"{result['offerings_created']} offering(s), "
                    f"{result['enrollments_created']} enrollment(s), "
                    f"{result['fees_synced']} fee record(s), "
                    f"{result['salaries_synced']} salary record(s), "
                    f"{result['skipped_count']} skipped."
                ),
                **result,
            }
        )
