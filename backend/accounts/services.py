from decimal import Decimal, InvalidOperation

from core.models import NonTeachingStaffProfile
from faculty.models import TeachingStaffProfile
from fees.models import FinanceStaffProfile
from student.models import StudentProfile

from .models import LoginAuditLog, User


SECTION_ALLOWED_ROLES = {
    "student": {User.Role.STUDENT},
    "staff": {User.Role.TEACHING_STAFF, User.Role.NON_TEACHING_STAFF},
    "others": {User.Role.FINANCE, User.Role.SUPER_ADMIN},
}

SECTION_LABELS = {
    "student": "Students",
    "staff": "Teaching / Non-Teaching Staff",
    "others": "Others",
}

ROLE_ALIASES = {
    "STUDENT": User.Role.STUDENT,
    "STUDENTS": User.Role.STUDENT,
    "TEACHING_STAFF": User.Role.TEACHING_STAFF,
    "TEACHING STAFF": User.Role.TEACHING_STAFF,
    "TEACHING": User.Role.TEACHING_STAFF,
    "FACULTY": User.Role.TEACHING_STAFF,
    "NON_TEACHING_STAFF": User.Role.NON_TEACHING_STAFF,
    "NON-TEACHING STAFF": User.Role.NON_TEACHING_STAFF,
    "NON TEACHING STAFF": User.Role.NON_TEACHING_STAFF,
    "NON-TEACHING": User.Role.NON_TEACHING_STAFF,
    "FINANCE": User.Role.FINANCE,
    "FINANCE DEPARTMENT": User.Role.FINANCE,
    "ACCOUNTANT": User.Role.FINANCE,
    "SUPER_ADMIN": User.Role.SUPER_ADMIN,
    "SUPER ADMIN": User.Role.SUPER_ADMIN,
    "ADMIN": User.Role.SUPER_ADMIN,
}


def normalize_role(raw_role):
    if not raw_role:
        return None
    key = str(raw_role).strip().upper()
    if key in User.Role.values:
        return key
    return ROLE_ALIASES.get(key)


def create_user_with_profile(data, default_must_change=True):
    """Create a User and its role-specific profile in the DB."""
    email = (data.get("email") or "").strip().lower()
    username = (data.get("username") or "").strip()
    password = data.get("password") or data.get("temporary_password") or ""
    role = normalize_role(data.get("role") or User.Role.STUDENT)

    if not email or not password:
        raise ValueError("Email and password are required.")
    if not role or role not in User.Role.values:
        raise ValueError(f"Invalid role '{data.get('role')}'.")
    if User.objects.filter(email__iexact=email).exists():
        raise ValueError(f"A user with email '{email}' already exists.")

    if not username:
        username = email.split("@")[0]
    base_username = username
    suffix = 1
    while User.objects.filter(username=username).exists():
        username = f"{base_username}{suffix}"
        suffix += 1

    raw_must_change = data.get("must_change_password")
    if raw_must_change is None:
        must_change = default_must_change
    elif isinstance(raw_must_change, str):
        must_change = raw_must_change.strip().lower() in {"1", "true", "yes", "on"}
    else:
        must_change = bool(raw_must_change)

    is_super = role == User.Role.SUPER_ADMIN
    created = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=(data.get("first_name") or "").strip(),
        last_name=(data.get("last_name") or "").strip(),
        phone=(data.get("phone") or "").strip(),
        role=role,
        must_change_password=must_change,
        is_superuser=is_super,
        is_staff=is_super,
    )
    profile_data = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    ensure_user_profile(created, profile_data)
    return created


def upsert_user_with_profile(data):
    """Create a new user or update an existing user & profile from Excel sync."""
    email = (data.get("email") or "").strip().lower()
    if not email:
        raise ValueError("Email is required.")

    existing = User.objects.filter(email__iexact=email).first()
    if not existing:
        return create_user_with_profile(data, default_must_change=False), True

    role = normalize_role(data.get("role") or existing.role)
    if not role or role not in User.Role.values:
        raise ValueError(f"Invalid role '{data.get('role')}'.")

    username = (data.get("username") or "").strip()
    if username and username != existing.username:
        if not User.objects.filter(username=username).exclude(id=existing.id).exists():
            existing.username = username

    for field in ("first_name", "last_name", "phone"):
        if field in data and data[field] is not None:
            setattr(existing, field, str(data[field]).strip())

    existing.role = role
    if role == User.Role.SUPER_ADMIN:
        existing.is_superuser = True
        existing.is_staff = True

    pw = (data.get("password") or data.get("initial_password") or "").strip()
    if pw and existing.password_updated_at is None and not existing.check_password(pw):
        existing.set_password(pw)

    existing.save()
    profile_data = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    ensure_user_profile(existing, profile_data)
    return existing, False


def get_client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def record_audit_log(user, event_type, request, acted_by=None, login_section=""):
    return LoginAuditLog.objects.create(
        user=user,
        acted_by=acted_by,
        event_type=event_type,
        login_section=login_section or user.get_login_section(),
        ip_address=get_client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:512],
    )


def ensure_user_profile(user, profile_data=None):
    """Ensure a role-specific profile exists in the DB for the user."""
    role = user.effective_role
    data = profile_data or {}

    if role == User.Role.STUDENT:
        profile, created = StudentProfile.objects.get_or_create(user=user)
        if not created and not data:
            return profile
        _apply_fields(
            profile,
            data,
            [
                "roll_number",
                "program",
                "department",
                "semester",
                "batch_year",
                "guardian_name",
                "guardian_phone",
                "guardian_email",
                "address",
                "enrollment_status",
            ],
            empty_to_none={"roll_number"},
        )
        for decimal_field in ("cgpa", "attendance_percentage"):
            if decimal_field in data:
                val = data[decimal_field]
                if val in ("", None):
                    setattr(profile, decimal_field, None)
                else:
                    try:
                        setattr(profile, decimal_field, Decimal(str(val)))
                    except (InvalidOperation, ValueError):
                        pass
        profile.save()
        return profile

    if role == User.Role.TEACHING_STAFF:
        profile, created = TeachingStaffProfile.objects.get_or_create(user=user)
        if not created and not data:
            return profile
        _apply_fields(
            profile,
            data,
            [
                "employee_id",
                "department",
                "designation",
                "qualification",
                "specialization",
                "subjects_assigned",
                "office_room",
            ],
            empty_to_none={"employee_id"},
        )
        if "joining_date" in data:
            profile.joining_date = data["joining_date"] or None
        profile.save()
        return profile

    if role == User.Role.NON_TEACHING_STAFF:
        profile, created = NonTeachingStaffProfile.objects.get_or_create(user=user)
        if not created and not data:
            return profile
        _apply_fields(
            profile,
            data,
            [
                "employee_id",
                "unit_name",
                "designation",
                "shift_timing",
                "work_location",
            ],
            empty_to_none={"employee_id"},
        )
        if "joining_date" in data:
            profile.joining_date = data["joining_date"] or None
        profile.save()
        return profile

    if role == User.Role.FINANCE:
        profile, created = FinanceStaffProfile.objects.get_or_create(user=user)
        if not created and not data:
            return profile
        _apply_fields(
            profile,
            data,
            [
                "employee_id",
                "designation",
                "section",
            ],
            empty_to_none={"employee_id"},
        )
        if "approval_limit" in data:
            try:
                profile.approval_limit = Decimal(str(data["approval_limit"] or 0))
            except (InvalidOperation, ValueError):
                pass
        if "joining_date" in data:
            profile.joining_date = data["joining_date"] or None
        profile.save()
        return profile

    return None


def _apply_fields(instance, data, allowed_fields, empty_to_none=None):
    empty_to_none = empty_to_none or set()
    for field in allowed_fields:
        if field in data:
            val = data[field]
            if field in empty_to_none and (val == "" or val is None):
                setattr(instance, field, None)
            elif field == "semester" and val not in ("", None):
                try:
                    setattr(instance, field, max(1, int(val)))
                except (TypeError, ValueError):
                    pass
            elif val is not None:
                setattr(instance, field, val)


def serialize_profile(user):
    role = user.effective_role
    profile = ensure_user_profile(user)

    if role == User.Role.STUDENT and profile:
        return {
            "roll_number": profile.roll_number or "",
            "program": profile.program,
            "department": profile.department,
            "semester": profile.semester,
            "batch_year": profile.batch_year,
            "guardian_name": profile.guardian_name,
            "guardian_phone": profile.guardian_phone,
            "guardian_email": profile.guardian_email,
            "address": profile.address,
            "cgpa": str(profile.cgpa) if profile.cgpa is not None else None,
            "attendance_percentage": (
                str(profile.attendance_percentage)
                if profile.attendance_percentage is not None
                else None
            ),
            "enrollment_status": profile.enrollment_status,
            "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
        }

    if role == User.Role.TEACHING_STAFF and profile:
        return {
            "employee_id": profile.employee_id or "",
            "department": profile.department,
            "designation": profile.designation,
            "qualification": profile.qualification,
            "specialization": profile.specialization,
            "subjects_assigned": profile.subjects_assigned,
            "office_room": profile.office_room,
            "joining_date": profile.joining_date.isoformat() if profile.joining_date else None,
            "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
        }

    if role == User.Role.NON_TEACHING_STAFF and profile:
        return {
            "employee_id": profile.employee_id or "",
            "unit_name": profile.unit_name,
            "designation": profile.designation,
            "shift_timing": profile.shift_timing,
            "work_location": profile.work_location,
            "joining_date": profile.joining_date.isoformat() if profile.joining_date else None,
            "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
        }

    if role == User.Role.FINANCE and profile:
        return {
            "employee_id": profile.employee_id or "",
            "designation": profile.designation,
            "section": profile.section,
            "approval_limit": str(profile.approval_limit),
            "joining_date": profile.joining_date.isoformat() if profile.joining_date else None,
            "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
        }

    return {
        "privilege_level": "Full System & User Switching Authority",
        "username": user.username,
    }


def serialize_user(user):
    full_name = f"{user.first_name} {user.last_name}".strip() or user.username
    return {
        "id": str(user.id),
        "email": user.email,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": full_name,
        "phone": user.phone,
        "role": user.effective_role,
        "role_display": User.Role(user.effective_role).label,
        "login_section": user.get_login_section(),
        "dashboard_url": user.get_dashboard_url(),
        "must_change_password": user.must_change_password,
        "is_superuser": user.is_superuser,
        "is_active": user.is_active,
        "last_login": user.last_login.isoformat() if user.last_login else None,
        "date_joined": user.date_joined.isoformat() if user.date_joined else None,
        "profile": serialize_profile(user),
    }


def get_active_superadmin_from_session(request):
    if not request.user.is_authenticated or not request.user.is_active:
        return None

    original_id = request.session.get("original_superadmin_id")
    if original_id:
        superadmin = User.objects.filter(id=original_id, is_active=True).first()
        if superadmin and superadmin.effective_role == User.Role.SUPER_ADMIN:
            return superadmin

    if request.user.effective_role == User.Role.SUPER_ADMIN:
        return request.user

    return None
