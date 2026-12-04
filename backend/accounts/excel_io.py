from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import io
from pathlib import Path
import sys
import threading

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from academics.models import CourseOffering, Enrollment, Subject
from fees.models import FeeRecord, SalaryRecord
from student.models import StudentProfile

from .models import ExcelSyncState, User
from .notifications import send_onboarding_credentials_email
from .services import (
    create_user_with_profile,
    normalize_role,
    serialize_user,
    upsert_user_with_profile,
)


_EXCEL_SYNC_LOCK = threading.RLock()
_IN_EXCEL_IMPORT = threading.local()


def is_in_excel_import():
    return getattr(_IN_EXCEL_IMPORT, "active", False)


SHEET_DEFINITIONS = {
    "Students": [
        "email",
        "username",
        "first_name",
        "last_name",
        "phone",
        "roll_number",
        "program",
        "department",
        "semester",
        "batch_year",
        "cgpa",
        "attendance_percentage",
        "enrollment_status",
        "guardian_name",
        "guardian_phone",
        "guardian_email",
        "address",
        "initial_password",
        "password_status",
    ],
    "Teaching Staff": [
        "email",
        "username",
        "first_name",
        "last_name",
        "phone",
        "employee_id",
        "department",
        "designation",
        "qualification",
        "specialization",
        "office_room",
        "initial_password",
        "password_status",
    ],
    "Non-Teaching Staff": [
        "email",
        "username",
        "first_name",
        "last_name",
        "phone",
        "employee_id",
        "unit_name",
        "designation",
        "shift_timing",
        "work_location",
        "initial_password",
        "password_status",
    ],
    "Others": [
        "email",
        "username",
        "first_name",
        "last_name",
        "role",
        "phone",
        "employee_id",
        "designation",
        "section",
        "initial_password",
        "password_status",
    ],
    "Subjects & Enrollments": [
        "subject_code",
        "subject_title",
        "subject_department",
        "is_elective",
        "credits",
        "academic_term",
        "section_label",
        "teacher_email",
        "student_email",
    ],
    "Fee Records": [
        "student_roll_number",
        "title",
        "academic_term",
        "total_amount",
        "paid_amount",
        "status",
        "due_date",
    ],
    "Salary Records": [
        "staff_email",
        "title",
        "pay_period",
        "base_salary",
        "allowances",
        "deductions",
        "net_salary",
        "paid_amount",
        "status",
        "payment_date",
    ],
}

SHEET_TO_DEFAULT_ROLE = {
    "students": User.Role.STUDENT,
    "teaching staff": User.Role.TEACHING_STAFF,
    "non-teaching staff": User.Role.NON_TEACHING_STAFF,
    "non teaching staff": User.Role.NON_TEACHING_STAFF,
    "others": None,
}


def _cell_to_str(cell):
    val = cell.value
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, (int, float)) and "%" in (cell.number_format or ""):
        pct = round(float(val) * 100, 2)
        return str(int(pct)) if pct.is_integer() else str(pct)
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _read_file_bytes_shared(file_path):
    try:
        return file_path.read_bytes()
    except PermissionError:
        if sys.platform != "win32":
            raise

    import ctypes
    import ctypes.wintypes as wt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wt.HANDLE
    kernel32.CreateFileW.argtypes = [
        wt.LPCWSTR,
        wt.DWORD,
        wt.DWORD,
        ctypes.c_void_p,
        wt.DWORD,
        wt.DWORD,
        wt.HANDLE,
    ]
    kernel32.GetFileSizeEx.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_int64)]
    kernel32.ReadFile.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        ctypes.c_void_p,
    ]
    kernel32.CloseHandle.argtypes = [wt.HANDLE]

    GENERIC_READ = 0x80000000
    FILE_SHARE_ALL = 7  # READ | WRITE | DELETE
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80
    INVALID_HANDLE_VALUE = wt.HANDLE(-1).value

    handle = kernel32.CreateFileW(
        str(file_path),
        GENERIC_READ,
        FILE_SHARE_ALL,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == INVALID_HANDLE_VALUE or handle == 0:
        raise PermissionError(f"Cannot open {file_path} (Win32 err {ctypes.get_last_error()}).")

    try:
        size = ctypes.c_int64()
        if not kernel32.GetFileSizeEx(handle, ctypes.byref(size)):
            raise PermissionError(f"Cannot stat {file_path}.")
        total = size.value
        chunks = []
        remaining = total
        while remaining > 0:
            chunk_size = min(remaining, 1024 * 1024)
            buf = ctypes.create_string_buffer(chunk_size)
            bytes_read = wt.DWORD()
            if not kernel32.ReadFile(handle, buf, chunk_size, ctypes.byref(bytes_read), None):
                raise PermissionError(f"Cannot read {file_path}.")
            if bytes_read.value == 0:
                break
            chunks.append(buf.raw[: bytes_read.value])
            remaining -= bytes_read.value
        return b"".join(chunks)
    finally:
        kernel32.CloseHandle(handle)


def _style_header_row(ws):
    fill = PatternFill(start_color="5582B4", end_color="5582B4", fill_type="solid")
    font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
    for col in ws.columns:
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = 22


def build_excel_template_bytes():
    wb = Workbook()
    first = True
    sample_rows = {
        "Students": [
            [
                "asha.verma@brilliance.edu",
                "asha.verma",
                "Asha",
                "Verma",
                "+919800000001",
                "BA-2026-001",
                "B.Tech CSE",
                "Computer Science",
                1,
                "2026",
                "",
                "",
                "Active",
                "Ramesh Verma",
                "+919800000099",
                "ramesh.verma@example.com",
                "12 College Road, New Delhi",
                "TempPass!101",
                "",
            ]
        ],
        "Teaching Staff": [
            [
                "raj.econ@brilliance.edu",
                "raj.econ",
                "Raj",
                "Sharma",
                "+919800000002",
                "FAC-101",
                "Economics",
                "Associate Professor",
                "Ph.D. Economics",
                "Behavioral Economics",
                "Block B-204",
                "TempPass!102",
                "",
            ]
        ],
        "Non-Teaching Staff": [
            [
                "kiran.office@brilliance.edu",
                "kiran.office",
                "Kiran",
                "Nair",
                "+919800000003",
                "NTS-201",
                "Admissions Office",
                "Office Coordinator",
                "09:00 AM - 05:00 PM",
                "Main Building",
                "TempPass!103",
                "",
            ]
        ],
        "Others": [
            [
                "meera.finance@brilliance.edu",
                "meera.finance",
                "Meera",
                "Iyer",
                "FINANCE",
                "+919800000004",
                "FIN-301",
                "Accounts Officer",
                "Student Fee & Payroll",
                "TempPass!104",
                "",
            ]
        ],
        "Subjects & Enrollments": [
            [
                "ECON-205",
                "Behavioral Economics (Open Elective)",
                "Economics",
                "TRUE",
                3,
                "2026-27",
                "A",
                "raj.econ@brilliance.edu",
                "asha.verma@brilliance.edu",
            ]
        ],
        "Fee Records": [
            [
                "BA-2026-001",
                "Semester 1 Tuition Fee",
                "2026-27",
                "50000.00",
                "25000.00",
                "PARTIAL",
                "2026-12-15",
            ]
        ],
        "Salary Records": [
            [
                "raj.econ@brilliance.edu",
                "Monthly Salary",
                "2026-11",
                "75000.00",
                "5000.00",
                "2000.00",
                "78000.00",
                "78000.00",
                "PAID",
                "2026-11-30",
            ]
        ],
    }

    for sheet_name, headers in SHEET_DEFINITIONS.items():
        ws = wb.active if first else wb.create_sheet(title=sheet_name)
        if first:
            ws.title = sheet_name
            first = False
        ws.append(headers)
        for row in sample_rows.get(sheet_name, []):
            ws.append(row)
        _style_header_row(ws)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_database_excel_bytes():
    wb = Workbook()

    export_sheets = [
        ("Students", User.Role.STUDENT, SHEET_DEFINITIONS["Students"]),
        ("Teaching Staff", User.Role.TEACHING_STAFF, SHEET_DEFINITIONS["Teaching Staff"]),
        ("Non-Teaching Staff", User.Role.NON_TEACHING_STAFF, SHEET_DEFINITIONS["Non-Teaching Staff"]),
        ("Others", None, SHEET_DEFINITIONS["Others"]),
    ]

    for idx, (sheet_name, role_filter, headers) in enumerate(export_sheets):
        ws = wb.active if idx == 0 else wb.create_sheet(title=sheet_name)
        if idx == 0:
            ws.title = sheet_name
        ws.append(headers)

        if role_filter:
            qs = User.objects.filter(role=role_filter).order_by("email")
        else:
            qs = User.objects.filter(
                role__in=[User.Role.FINANCE, User.Role.SUPER_ADMIN]
            ).order_by("role", "email")

        for u in qs:
            data = serialize_user(u)
            prof = data.get("profile") or {}
            pw_status = "Password Set (Hashed)"

            if role_filter == User.Role.STUDENT:
                ws.append([
                    u.email, u.username, u.first_name, u.last_name, u.phone,
                    prof.get("roll_number", ""), prof.get("program", ""),
                    prof.get("department", ""), prof.get("semester", 1),
                    prof.get("batch_year", ""), prof.get("cgpa") or "",
                    prof.get("attendance_percentage") or "",
                    prof.get("enrollment_status", "Active"),
                    prof.get("guardian_name", ""),
                    prof.get("guardian_phone", ""),
                    prof.get("guardian_email", ""),
                    prof.get("address", ""),
                    "", pw_status,
                ])
            elif role_filter == User.Role.TEACHING_STAFF:
                ws.append([
                    u.email, u.username, u.first_name, u.last_name, u.phone,
                    prof.get("employee_id", ""), prof.get("department", ""),
                    prof.get("designation", ""), prof.get("qualification", ""),
                    prof.get("specialization", ""), prof.get("office_room", ""),
                    "", pw_status,
                ])
            elif role_filter == User.Role.NON_TEACHING_STAFF:
                ws.append([
                    u.email, u.username, u.first_name, u.last_name, u.phone,
                    prof.get("employee_id", ""), prof.get("unit_name", ""),
                    prof.get("designation", ""), prof.get("shift_timing", ""),
                    prof.get("work_location", ""), "", pw_status,
                ])
            else:
                ws.append([
                    u.email, u.username, u.first_name, u.last_name,
                    u.get_role_display(), u.phone,
                    prof.get("employee_id", ""), prof.get("designation", ""),
                    prof.get("section", ""), "", pw_status,
                ])
        _style_header_row(ws)

    # Sheet 5: Subjects & Enrollments
    ws_enr = wb.create_sheet(title="Subjects & Enrollments")
    ws_enr.append(SHEET_DEFINITIONS["Subjects & Enrollments"])
    enrollments = Enrollment.objects.select_related(
        "student", "offering", "offering__subject", "offering__teacher"
    ).all()
    if enrollments.exists():
        for enr in enrollments:
            off = enr.offering
            subj = off.subject
            ws_enr.append([
                subj.code,
                subj.title,
                subj.department,
                "TRUE" if subj.is_elective else "FALSE",
                subj.credits,
                off.academic_term,
                off.section_label,
                off.teacher.email if off.teacher else "",
                enr.student.email,
            ])
    else:
        for off in CourseOffering.objects.select_related("subject", "teacher").all():
            subj = off.subject
            ws_enr.append([
                subj.code,
                subj.title,
                subj.department,
                "TRUE" if subj.is_elective else "FALSE",
                subj.credits,
                off.academic_term,
                off.section_label,
                off.teacher.email if off.teacher else "",
                "",
            ])
    _style_header_row(ws_enr)

    # Sheet 6: Fee Records
    ws_fee = wb.create_sheet(title="Fee Records")
    ws_fee.append(SHEET_DEFINITIONS["Fee Records"])
    for fee in FeeRecord.objects.select_related("student", "student__student_profile").all():
        prof = getattr(fee.student, "student_profile", None)
        stu_roll = prof.roll_number if (prof and prof.roll_number) else ""
        ws_fee.append([
            stu_roll,
            fee.title,
            fee.academic_term,
            str(fee.total_amount),
            str(fee.paid_amount),
            fee.status,
            fee.due_date.isoformat() if fee.due_date else "",
        ])
    _style_header_row(ws_fee)

    # Sheet 7: Salary Records
    ws_sal = wb.create_sheet(title="Salary Records")
    ws_sal.append(SHEET_DEFINITIONS["Salary Records"])
    for sal in SalaryRecord.objects.select_related("staff").all():
        ws_sal.append([
            sal.staff.email,
            sal.title,
            sal.pay_period,
            str(sal.base_salary),
            str(sal.allowances),
            str(sal.deductions),
            str(sal.net_salary),
            str(sal.paid_amount),
            sal.status,
            sal.payment_date.isoformat() if sal.payment_date else "",
        ])
    _style_header_row(ws_sal)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def import_excel_workbook(
    raw_bytes,
    default_password="",
    send_credentials_email=True,
    login_url="",
    upsert=False,
    skip_emails=None,
):
    skip_emails_set = {e.strip().lower() for e in (skip_emails or []) if e}
    wb = load_workbook(io.BytesIO(raw_bytes), data_only=True)
    created_users = []
    updated_count = 0
    enrollments_created = 0
    offerings_created = 0
    fees_synced = 0
    salaries_synced = 0
    emails_sent = 0
    errors = []

    profile_keys = {
        "roll_number",
        "program",
        "department",
        "semester",
        "batch_year",
        "cgpa",
        "attendance_percentage",
        "enrollment_status",
        "guardian_name",
        "guardian_phone",
        "guardian_email",
        "address",
        "employee_id",
        "designation",
        "qualification",
        "specialization",
        "office_room",
        "unit_name",
        "shift_timing",
        "work_location",
        "section",
    }

    _IN_EXCEL_IMPORT.active = True
    try:
        # First pass: user sheets
        for sheet_name in wb.sheetnames:
            norm_name = sheet_name.strip().lower()
            if norm_name not in SHEET_TO_DEFAULT_ROLE:
                continue

            ws = wb[sheet_name]
            rows = list(ws.iter_rows(values_only=False))
            if len(rows) < 2:
                continue

            headers = [str(c.value or "").strip().lower() for c in rows[0]]
            sheet_default_role = SHEET_TO_DEFAULT_ROLE[norm_name]

            for row_idx, cells in enumerate(rows[1:], start=2):
                row = {
                    headers[i]: _cell_to_str(cells[i])
                    for i in range(min(len(headers), len(cells)))
                    if headers[i]
                }
                if not any(row.values()):
                    continue

                row_email = row.get("email", "").strip().lower()
                if row_email in skip_emails_set:
                    continue

                pw = (
                    row.get("initial_password")
                    or row.get("temporary_password")
                    or row.get("password")
                    or default_password
                )
                role_val = row.get("role") or sheet_default_role
                if norm_name == "others" and not normalize_role(role_val):
                    errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "email": row.get("email", ""),
                        "error": "Others sheet requires 'role' (FINANCE or ADMIN).",
                    })
                    continue

                profile_payload = {k: row[k] for k in profile_keys if row.get(k) != "" and k in row}
                payload = {
                    "email": row.get("email", ""),
                    "username": row.get("username", ""),
                    "first_name": row.get("first_name", ""),
                    "last_name": row.get("last_name", ""),
                    "phone": row.get("phone", ""),
                    "role": role_val,
                    "password": pw,
                    "must_change_password": False,
                    "profile": profile_payload,
                }

                try:
                    with transaction.atomic():
                        if upsert:
                            user, was_created = upsert_user_with_profile(payload)
                            if was_created:
                                created_users.append(serialize_user(user))
                            else:
                                updated_count += 1
                        else:
                            user = create_user_with_profile(payload, default_must_change=False)
                            was_created = True
                            created_users.append(serialize_user(user))
                    if send_credentials_email and was_created and pw:
                        res = send_onboarding_credentials_email(user, pw, login_url=login_url)
                        if res.get("sent"):
                            emails_sent += 1
                except Exception as exc:
                    errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "email": row.get("email", ""),
                        "error": str(exc),
                    })

        # Second pass: Subjects & Enrollments sheet
        for sheet_name in wb.sheetnames:
            norm_name = sheet_name.strip().lower()
            if norm_name not in {"subjects & enrollments", "enrollments", "subjects"}:
                continue

            ws = wb[sheet_name]
            rows = list(ws.iter_rows(values_only=False))
            if len(rows) < 2:
                continue

            headers = [str(c.value or "").strip().lower() for c in rows[0]]
            for row_idx, cells in enumerate(rows[1:], start=2):
                row = {
                    headers[i]: _cell_to_str(cells[i])
                    for i in range(min(len(headers), len(cells)))
                    if headers[i]
                }
                if not any(row.values()):
                    continue

                code = row.get("subject_code", "").upper()
                title = row.get("subject_title", "")
                if not code:
                    errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "email": row.get("student_email", ""),
                        "error": "subject_code is required.",
                    })
                    continue

                try:
                    with transaction.atomic():
                        subj, subj_created = Subject.objects.get_or_create(
                            code=code,
                            defaults={
                                "title": title or code,
                                "department": row.get("subject_department") or "General Studies",
                                "is_elective": row.get("is_elective", "").lower() in {"true", "1", "yes"},
                                "credits": int(float(row.get("credits") or 3)),
                            },
                        )
                        if not subj_created and upsert:
                            if title:
                                subj.title = title
                            if row.get("subject_department"):
                                subj.department = row.get("subject_department")
                            if row.get("is_elective") != "":
                                subj.is_elective = row.get("is_elective", "").lower() in {"true", "1", "yes"}
                            if row.get("credits"):
                                subj.credits = int(float(row.get("credits")))
                            subj.save()

                        teacher_email = row.get("teacher_email", "")
                        teacher = None
                        if teacher_email:
                            teacher = User.objects.filter(
                                email__iexact=teacher_email,
                                role=User.Role.TEACHING_STAFF,
                            ).first()
                            if not teacher:
                                raise ValueError(f"Teaching Staff '{teacher_email}' not found.")

                        term = row.get("academic_term") or "2026-27"
                        sec = row.get("section_label") or "A"
                        offering, off_created = CourseOffering.objects.get_or_create(
                            subject=subj,
                            academic_term=term,
                            section_label=sec,
                            defaults={"teacher": teacher},
                        )
                        if off_created:
                            offerings_created += 1
                        elif teacher and offering.teacher != teacher:
                            offering.teacher = teacher
                            offering.save(update_fields=["teacher"])

                        student_email = row.get("student_email", "")
                        if student_email:
                            student = User.objects.filter(
                                email__iexact=student_email,
                                role=User.Role.STUDENT,
                            ).first()
                            if not student:
                                raise ValueError(f"Student '{student_email}' not found.")
                            _, enr_created = Enrollment.objects.update_or_create(
                                student=student,
                                offering=offering,
                                defaults={"status": Enrollment.Status.ENROLLED},
                            )
                            if enr_created:
                                enrollments_created += 1
                except Exception as exc:
                    errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "email": row.get("student_email") or row.get("teacher_email", ""),
                        "error": str(exc),
                    })

        # Third pass: Fee Records sheet
        for sheet_name in wb.sheetnames:
            if sheet_name.strip().lower() not in {"fee records", "fees"}:
                continue

            ws = wb[sheet_name]
            rows = list(ws.iter_rows(values_only=False))
            if len(rows) < 2:
                continue

            headers = [str(c.value or "").strip().lower() for c in rows[0]]
            for row_idx, cells in enumerate(rows[1:], start=2):
                row = {
                    headers[i]: _cell_to_str(cells[i])
                    for i in range(min(len(headers), len(cells)))
                    if headers[i]
                }
                if not any(row.values()):
                    continue

                stu_roll = (row.get("student_roll_number") or row.get("roll_number") or "").strip()
                stu_email = row.get("student_email", "").strip().lower()
                title = row.get("title", "").strip()
                term = row.get("academic_term") or "2026-27"
                due_date = row.get("due_date") or None

                try:
                    if not (stu_roll or stu_email) or not title:
                        raise ValueError("student_roll_number and title are required.")

                    if stu_roll:
                        profile = (
                            StudentProfile.objects.select_related("user")
                            .filter(roll_number__iexact=stu_roll, user__role=User.Role.STUDENT)
                            .first()
                        )
                        student = profile.user if profile else None
                        if not student:
                            raise ValueError(f"Student with roll number '{stu_roll}' not found.")
                    else:
                        if stu_email in skip_emails_set:
                            continue
                        student = User.objects.filter(
                            email__iexact=stu_email,
                            role=User.Role.STUDENT,
                        ).first()
                        if not student:
                            raise ValueError(f"Student '{stu_email}' not found.")

                    if student.email.lower() in skip_emails_set:
                        continue

                    total_amount = Decimal(str(row.get("total_amount") or "0"))
                    paid_amount = Decimal(str(row.get("paid_amount") or "0"))

                    with transaction.atomic():
                        FeeRecord.objects.update_or_create(
                            student=student,
                            title=title,
                            academic_term=term,
                            defaults={
                                "total_amount": total_amount,
                                "paid_amount": paid_amount,
                                "due_date": due_date,
                            },
                        )
                        fees_synced += 1
                except (InvalidOperation, ValueError, Exception) as exc:
                    errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "email": stu_roll or stu_email,
                        "error": str(exc),
                    })

        # Fourth pass: Salary Records sheet
        for sheet_name in wb.sheetnames:
            if sheet_name.strip().lower() not in {"salary records", "salary", "salaries"}:
                continue

            ws = wb[sheet_name]
            rows = list(ws.iter_rows(values_only=False))
            if len(rows) < 2:
                continue

            headers = [str(c.value or "").strip().lower() for c in rows[0]]
            for row_idx, cells in enumerate(rows[1:], start=2):
                row = {
                    headers[i]: _cell_to_str(cells[i])
                    for i in range(min(len(headers), len(cells)))
                    if headers[i]
                }
                if not any(row.values()):
                    continue

                staff_email = row.get("staff_email", "").strip().lower()
                staff_emp_id = (row.get("staff_employee_id") or row.get("employee_id") or "").strip()
                if staff_email in skip_emails_set:
                    continue
                title = row.get("title") or "Monthly Salary"
                pay_period = row.get("pay_period") or "2026-11"
                payment_date = row.get("payment_date") or None

                try:
                    if not (staff_email or staff_emp_id):
                        raise ValueError("staff_email or staff_employee_id is required.")

                    staff_roles = [
                        User.Role.TEACHING_STAFF,
                        User.Role.NON_TEACHING_STAFF,
                        User.Role.FINANCE,
                        User.Role.SUPER_ADMIN,
                    ]
                    if staff_email:
                        staff_user = User.objects.filter(
                            email__iexact=staff_email,
                            role__in=staff_roles,
                        ).first()
                    else:
                        staff_user = User.objects.filter(
                            Q(teaching_profile__employee_id__iexact=staff_emp_id)
                            | Q(non_teaching_profile__employee_id__iexact=staff_emp_id)
                            | Q(finance_profile__employee_id__iexact=staff_emp_id),
                            role__in=staff_roles,
                        ).first()

                    if not staff_user:
                        raise ValueError(f"Staff member '{staff_email or staff_emp_id}' not found.")
                    if staff_user.email.lower() in skip_emails_set:
                        continue

                    base_salary = Decimal(str(row.get("base_salary") or "0"))
                    allowances = Decimal(str(row.get("allowances") or "0"))
                    deductions = Decimal(str(row.get("deductions") or "0"))
                    paid_amount = Decimal(str(row.get("paid_amount") or "0"))

                    with transaction.atomic():
                        SalaryRecord.objects.update_or_create(
                            staff=staff_user,
                            title=title,
                            pay_period=pay_period,
                            defaults={
                                "base_salary": base_salary,
                                "allowances": allowances,
                                "deductions": deductions,
                                "paid_amount": paid_amount,
                                "payment_date": payment_date,
                            },
                        )
                        salaries_synced += 1
                except (InvalidOperation, ValueError, Exception) as exc:
                    errors.append({
                        "sheet": sheet_name,
                        "row": row_idx,
                        "email": staff_email,
                        "error": str(exc),
                    })
    finally:
        _IN_EXCEL_IMPORT.active = False

    return {
        "created_count": len(created_users),
        "updated_count": updated_count,
        "emails_sent": emails_sent,
        "offerings_created": offerings_created,
        "enrollments_created": enrollments_created,
        "fees_synced": fees_synced,
        "salaries_synced": salaries_synced,
        "skipped_count": len(errors),
        "created_users": created_users,
        "errors": errors,
    }


def write_project_excel_from_db():
    excel_path = Path(settings.EXCEL_WORKBOOK_PATH)
    data = export_database_excel_bytes()
    excel_path.write_bytes(data)
    mtime_ns = excel_path.stat().st_mtime_ns
    file_hash = hashlib.sha256(data).hexdigest()
    ExcelSyncState.objects.update_or_create(
        file_path=str(excel_path),
        defaults={
            "last_mtime_ns": mtime_ns,
            "last_sha256": file_hash,
            "pending_excel_export": False,
            "pending_deleted_emails": [],
            "last_summary": "Synced database records to college_data.xlsx.",
        },
    )
    return str(excel_path)


def try_write_project_excel_from_db(deleted_email=None):
    """Attempt to mirror DB changes into college_data.xlsx; queue if file is locked by Excel."""
    excel_path = Path(settings.EXCEL_WORKBOOK_PATH)
    with _EXCEL_SYNC_LOCK:
        try:
            write_project_excel_from_db()
            return True
        except PermissionError:
            state, _ = ExcelSyncState.objects.get_or_create(file_path=str(excel_path))
            deleted_list = list(state.pending_deleted_emails or [])
            if deleted_email:
                norm = deleted_email.strip().lower()
                if norm and norm not in deleted_list:
                    deleted_list.append(norm)
            state.pending_excel_export = True
            state.pending_deleted_emails = deleted_list
            state.last_summary = "DB updated; waiting for college_data.xlsx to close in Excel."
            state.save(update_fields=[
                "pending_excel_export",
                "pending_deleted_emails",
                "last_summary",
                "last_synced_at",
            ])
            return False


def _workbook_needs_schema_upgrade(raw_bytes):
    """Return True if a multi-sheet workbook is missing newer sheets/columns (e.g. Salary Records)."""
    try:
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        names = wb.sheetnames
        if "Fee Records" not in names and len(names) < 4:
            wb.close()
            return False
        if "Salary Records" not in names:
            wb.close()
            return True
        if "Fee Records" in names:
            first_row = next(wb["Fee Records"].iter_rows(values_only=True), None)
            wb.close()
            if first_row and str(first_row[0] or "").strip().lower() == "student_email":
                return True
            return False
        wb.close()
    except Exception:
        return False
    return False


def sync_project_excel_if_modified(force=False):
    if not getattr(settings, "AUTO_SYNC_EXCEL", True) and not force:
        return None

    excel_path = Path(settings.EXCEL_WORKBOOK_PATH)
    if not excel_path.is_file():
        return None

    with _EXCEL_SYNC_LOCK:
        state = ExcelSyncState.objects.filter(file_path=str(excel_path)).first()

        # If Django Admin / Portal deleted or updated rows while Excel was open, flush those changes first
        if state and state.pending_excel_export and not force:
            try:
                write_project_excel_from_db()
                return None
            except PermissionError:
                pass

        try:
            current_mtime = excel_path.stat().st_mtime_ns
            raw_bytes = _read_file_bytes_shared(excel_path)
            current_hash = hashlib.sha256(raw_bytes).hexdigest()
            needs_upgrade = _workbook_needs_schema_upgrade(raw_bytes)
            if not force and not needs_upgrade and state and state.last_sha256 == current_hash:
                return None
        except PermissionError:
            return None

        result = None
        if force or needs_upgrade or not state or state.last_sha256 != current_hash:
            skip_emails = state.pending_deleted_emails if (state and not force) else []
            result = import_excel_workbook(
                raw_bytes,
                default_password="",
                send_credentials_email=False,
                upsert=True,
                skip_emails=skip_emails,
            )
            summary = (
                f"Created {result['created_count']}, updated {result['updated_count']}, "
                f"offerings +{result['offerings_created']}, enrollments +{result['enrollments_created']}, "
                f"fees {result['fees_synced']}, salaries {result['salaries_synced']}"
            )
            ExcelSyncState.objects.update_or_create(
                file_path=str(excel_path),
                defaults={
                    "last_mtime_ns": current_mtime,
                    "last_sha256": current_hash,
                    "last_summary": summary[:255],
                },
            )

        if needs_upgrade:
            try_write_project_excel_from_db()

        return result
