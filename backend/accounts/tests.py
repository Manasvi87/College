import io
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from academics.models import CourseOffering, Enrollment, Subject
from core.models import NonTeachingStaffProfile
from faculty.models import TeachingStaffProfile
from fees.models import FeeRecord, FinanceStaffProfile
from student.models import StudentProfile

from .models import LoginAuditLog, PasswordChangeOTP, User


class AuthAndRolePortalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = "StrongPass!123"

        self.student = User.objects.create_user(
            username="student1",
            email="student1@brilliance.edu",
            password=self.password,
            first_name="Asha",
            last_name="Verma",
            role=User.Role.STUDENT,
        )
        self.teaching = User.objects.create_user(
            username="teach1",
            email="teach1@brilliance.edu",
            password=self.password,
            first_name="Dr. Raj",
            last_name="Sharma",
            role=User.Role.TEACHING_STAFF,
        )
        self.non_teaching = User.objects.create_user(
            username="nonteach1",
            email="nonteach1@brilliance.edu",
            password=self.password,
            first_name="Kiran",
            last_name="Nair",
            role=User.Role.NON_TEACHING_STAFF,
        )
        self.finance = User.objects.create_user(
            username="finance1",
            email="finance1@brilliance.edu",
            password=self.password,
            first_name="Meera",
            last_name="Iyer",
            role=User.Role.FINANCE,
        )
        self.superadmin = User.objects.create_superuser(
            username="superadmin1",
            email="superadmin@brilliance.edu",
            password=self.password,
            first_name="System",
            last_name="Admin",
        )

    def test_login_sections_enforce_role_groups_and_persist_profiles(self):
        # Student cannot sign in under Others section
        bad = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.student.email, "password": self.password, "section": "others"},
            format="json",
        )
        self.assertEqual(bad.status_code, 403)

        # Student signs in under Students section -> creates StudentProfile & LoginAuditLog
        ok_student = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.student.email, "password": self.password, "section": "student"},
            format="json",
        )
        self.assertEqual(ok_student.status_code, 200)
        self.assertEqual(ok_student.data["redirect_url"], "/student/")
        self.assertTrue(StudentProfile.objects.filter(user=self.student).exists())
        self.assertTrue(
            LoginAuditLog.objects.filter(
                user=self.student, event_type=LoginAuditLog.EventType.LOGIN
            ).exists()
        )

        # Teaching & Non-Teaching staff both sign in under Staff section -> separate pages
        ok_teach = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.teaching.email, "password": self.password, "section": "staff"},
            format="json",
        )
        self.assertEqual(ok_teach.status_code, 200)
        self.assertEqual(ok_teach.data["redirect_url"], "/teaching-staff/")
        self.assertTrue(TeachingStaffProfile.objects.filter(user=self.teaching).exists())

        ok_nt = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.non_teaching.email, "password": self.password, "section": "staff"},
            format="json",
        )
        self.assertEqual(ok_nt.status_code, 200)
        self.assertEqual(ok_nt.data["redirect_url"], "/non-teaching-staff/")
        self.assertTrue(NonTeachingStaffProfile.objects.filter(user=self.non_teaching).exists())

        # Finance & Super Admin sign in under Others section -> separate pages
        ok_fin = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.finance.email, "password": self.password, "section": "others"},
            format="json",
        )
        self.assertEqual(ok_fin.status_code, 200)
        self.assertEqual(ok_fin.data["redirect_url"], "/finance/")
        self.assertTrue(FinanceStaffProfile.objects.filter(user=self.finance).exists())

        ok_sa = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.superadmin.email, "password": self.password, "section": "others"},
            format="json",
        )
        self.assertEqual(ok_sa.status_code, 200)
        self.assertEqual(ok_sa.data["redirect_url"], "/super-admin/")

    def test_superadmin_can_switch_users_without_password_and_return(self):
        self.client.post(
            "/api/v1/auth/login/",
            {"email": self.superadmin.email, "password": self.password, "section": "others"},
            format="json",
        )

        # Super Admin shifts to student without password
        res_switch = self.client.post(
            "/api/v1/auth/switch-user/",
            {"target_user_id": str(self.student.id)},
            format="json",
        )
        self.assertEqual(res_switch.status_code, 200)
        self.assertEqual(res_switch.data["redirect_url"], "/student/")
        self.assertTrue(res_switch.data["impersonating"])

        # While impersonating student, Super Admin can also shift directly to finance without password
        res_switch_fin = self.client.post(
            "/api/v1/auth/switch-user/",
            {"target_user_id": str(self.finance.id)},
            format="json",
        )
        self.assertEqual(res_switch_fin.status_code, 200)
        self.assertEqual(res_switch_fin.data["redirect_url"], "/finance/")

        # Super Admin returns to Super Admin page without password
        res_return = self.client.post("/api/v1/auth/return-superadmin/", {}, format="json")
        self.assertEqual(res_return.status_code, 200)
        self.assertEqual(res_return.data["redirect_url"], "/super-admin/")
        self.assertFalse(res_return.data["impersonating"])

    def test_non_superadmin_cannot_switch_without_password(self):
        self.client.post(
            "/api/v1/auth/login/",
            {"email": self.student.email, "password": self.password, "section": "student"},
            format="json",
        )

        # Attempting password-free switch is forbidden
        denied = self.client.post(
            "/api/v1/auth/switch-user/",
            {"target_user_id": str(self.finance.id)},
            format="json",
        )
        self.assertEqual(denied.status_code, 403)

        # Attempting password switch with wrong password fails
        wrong_pw = self.client.post(
            "/api/v1/auth/switch-with-password/",
            {"email": self.finance.email, "password": "wrong-password"},
            format="json",
        )
        self.assertEqual(wrong_pw.status_code, 401)

        # Switching with valid password succeeds
        right_pw = self.client.post(
            "/api/v1/auth/switch-with-password/",
            {"email": self.finance.email, "password": self.password},
            format="json",
        )
        self.assertEqual(right_pw.status_code, 200)
        self.assertEqual(right_pw.data["redirect_url"], "/finance/")

    def test_role_page_isolation_and_finance_fee_persistence(self):
        # Unauthenticated access to protected role page redirects to /login/
        anon = self.client.get("/student/")
        self.assertEqual(anon.status_code, 302)
        self.assertIn("/login/", anon["Location"])

        # Finance logs in, creates a fee record, cannot access /super-admin/
        self.client.post(
            "/api/v1/auth/login/",
            {"email": self.finance.email, "password": self.password, "section": "others"},
            format="json",
        )
        blocked_page = self.client.get("/super-admin/")
        self.assertEqual(blocked_page.status_code, 302)
        self.assertEqual(blocked_page["Location"], "/finance/")

        fee_res = self.client.post(
            "/api/v1/portal/finance/",
            {
                "student_id": str(self.student.id),
                "title": "Tuition Fee",
                "academic_term": "2026-27",
                "total_amount": "50000.00",
                "paid_amount": "25000.00",
            },
            format="json",
        )
        self.assertEqual(fee_res.status_code, 201)
        self.assertTrue(FeeRecord.objects.filter(student=self.student, status=FeeRecord.Status.PARTIAL).exists())
        self.assertEqual(self.client.get("/finance/").status_code, 200)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_bulk_csv_import_credentials_email_and_otp_password_change(self):
        # Role display label is 'Admin'
        self.assertEqual(self.superadmin.get_role_display(), "Admin")

        self.client.post(
            "/api/v1/auth/login/",
            {"identifier": self.superadmin.email, "password": self.password, "section": "others"},
            format="json",
        )

        # Download CSV template
        tmpl = self.client.get("/api/v1/portal/super-admin/import-csv/")
        self.assertEqual(tmpl.status_code, 200)
        self.assertIn("text/csv", tmpl["Content-Type"])

        # Upload CSV containing valid rows + one duplicate email; sends onboarding emails
        csv_content = (
            "email,first_name,last_name,role,temporary_password,phone,roll_number,program,department,employee_id,designation\n"
            "bulk.stu@brilliance.edu,Neha,Kapoor,Student,TempPass!901,+919800001234,BA-2026-090,B.Sc CS,Computer Science,,\n"
            "bulk.teach@brilliance.edu,Arjun,Mehta,Teaching Staff,TempPass!902,+919800005678,,,Physics,FAC-902,Professor\n"
            "student1@brilliance.edu,Dup,User,Student,TempPass!903,,BA-DUP,B.A.,Arts,,\n"
        ).encode("utf-8")
        uploaded = SimpleUploadedFile("users.csv", csv_content, content_type="text/csv")

        imp = self.client.post(
            "/api/v1/portal/super-admin/import-csv/",
            {"file": uploaded, "send_credentials_email": "true"},
            format="multipart",
        )
        self.assertEqual(imp.status_code, 201)
        self.assertEqual(imp.data["created_count"], 2)
        self.assertEqual(imp.data["emails_sent"], 2)
        self.assertEqual(imp.data["skipped_count"], 1)
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("Username: bulk.stu", mail.outbox[0].body)
        self.assertIn("TempPass!901", mail.outbox[0].body)

        imported_stu = User.objects.get(email="bulk.stu@brilliance.edu")
        self.assertEqual(imported_stu.student_profile.roll_number, "BA-2026-090")

        # Admin can also re-send credentials email to an existing user
        resend = self.client.post(
            "/api/v1/portal/super-admin/send-credentials/",
            {"user_id": str(imported_stu.id), "password": "NewInitPass!901"},
            format="json",
        )
        self.assertEqual(resend.status_code, 200)
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn("NewInitPass!901", mail.outbox[2].body)

        # Logout and sign in using USERNAME + Admin-created password -> lands directly on /student/
        self.client.post("/api/v1/auth/logout/", {}, format="json")
        stu_login = self.client.post(
            "/api/v1/auth/login/",
            {"identifier": imported_stu.username, "password": "NewInitPass!901", "section": "student"},
            format="json",
        )
        self.assertEqual(stu_login.status_code, 200)
        self.assertEqual(stu_login.data["redirect_url"], "/student/")
        self.assertEqual(self.client.get("/student/").status_code, 200)

        # Optional password change requires OTP verification first
        no_otp = self.client.post(
            "/api/v1/auth/change-password/",
            {
                "current_password": "NewInitPass!901",
                "otp_code": "000000",
                "new_password": "MyPrivatePass!2026",
                "confirm_password": "MyPrivatePass!2026",
            },
            format="json",
        )
        self.assertEqual(no_otp.status_code, 400)

        # Request OTP via EMAIL
        with patch("accounts.views.secrets.randbelow", return_value=482910):
            otp_req = self.client.post(
                "/api/v1/auth/request-password-otp/",
                {"channel": "EMAIL"},
                format="json",
            )
        self.assertEqual(otp_req.status_code, 200)
        self.assertEqual(len(mail.outbox), 4)
        self.assertIn("482910", mail.outbox[3].body)

        # Wrong OTP fails
        bad_otp = self.client.post(
            "/api/v1/auth/change-password/",
            {
                "current_password": "NewInitPass!901",
                "otp_code": "111111",
                "new_password": "MyPrivatePass!2026",
                "confirm_password": "MyPrivatePass!2026",
            },
            format="json",
        )
        self.assertEqual(bad_otp.status_code, 400)

        # Also verify PHONE OTP generation works for registered phone number
        with patch("accounts.views.secrets.randbelow", return_value=739204):
            phone_otp_req = self.client.post(
                "/api/v1/auth/request-password-otp/",
                {"channel": "PHONE"},
                format="json",
            )
        self.assertEqual(phone_otp_req.status_code, 200)
        self.assertEqual(phone_otp_req.data["channel"], "PHONE")
        self.assertTrue(phone_otp_req.data["destination"].endswith("1234"))

        # Change password using the valid 6-digit OTP
        changed = self.client.post(
            "/api/v1/auth/change-password/",
            {
                "current_password": "NewInitPass!901",
                "otp_code": "739204",
                "new_password": "MyPrivatePass!2026",
                "confirm_password": "MyPrivatePass!2026",
            },
            format="json",
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.data["redirect_url"], "/student/")

        imported_stu.refresh_from_db()
        self.assertTrue(imported_stu.check_password("MyPrivatePass!2026"))
        self.assertTrue(PasswordChangeOTP.objects.filter(user=imported_stu, is_used=True).exists())
        self.assertTrue(
            LoginAuditLog.objects.filter(
                user=imported_stu, event_type=LoginAuditLog.EventType.PASSWORD_CHANGED
            ).exists()
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_excel_multisheet_import_export_cross_dept_and_forgot_password_otp(self):
        self.client.post(
            "/api/v1/auth/login/",
            {"identifier": self.superadmin.email, "password": self.password, "section": "others"},
            format="json",
        )

        # Download 7-sheet Excel template
        tmpl = self.client.get("/api/v1/portal/super-admin/excel-template/")
        self.assertEqual(tmpl.status_code, 200)
        wb_tmpl = load_workbook(io.BytesIO(tmpl.content))
        self.assertEqual(
            wb_tmpl.sheetnames,
            [
                "Students",
                "Teaching Staff",
                "Non-Teaching Staff",
                "Others",
                "Subjects & Enrollments",
                "Fee Records",
                "Salary Records",
            ],
        )

        # Build a 7-sheet workbook with Economics teacher + CS & Physics students + Guardian, Fee & Salary Records
        wb = Workbook()
        ws1 = wb.active
        ws1.title = "Students"
        ws1.append([
            "email", "username", "first_name", "last_name", "phone", "roll_number",
            "program", "department", "semester", "batch_year", "guardian_name",
            "guardian_phone", "guardian_email", "address", "initial_password",
        ])
        ws1.append([
            "cs.stu@brilliance.edu", "cs_stu", "Riya", "Das", "+919900001111", "CS-201",
            "B.Tech", "Computer Science", 3, "2025", "Anil Das", "+919900009999",
            "anil.das@example.com", "22 Park Street", "InitPass!11",
        ])
        ws1.append([
            "phy.stu@brilliance.edu", "phy_stu", "Kabir", "Sen", "+919900002222", "PH-201",
            "B.Sc", "Physics", 3, "2025", "Meena Sen", "+919900008888",
            "meena.sen@example.com", "10 Lake Road", "InitPass!22",
        ])

        ws2 = wb.create_sheet("Teaching Staff")
        ws2.append(["email", "username", "first_name", "last_name", "phone", "employee_id", "department", "designation", "initial_password"])
        ws2.append(["econ.prof@brilliance.edu", "econ_prof", "Dr. Maya", "Rao", "+919900003333", "FAC-ECON-1", "Economics", "Professor", "InitPass!33"])

        ws3 = wb.create_sheet("Non-Teaching Staff")
        ws3.append(["email", "username", "first_name", "last_name", "phone", "employee_id", "unit_name", "designation", "initial_password"])
        ws3.append(["nt.staff@brilliance.edu", "nt_staff", "Suresh", "Kumar", "+919900004444", "NTS-99", "Library", "Librarian", "InitPass!44"])

        ws4 = wb.create_sheet("Others")
        ws4.append(["email", "username", "first_name", "last_name", "role", "phone", "employee_id", "designation", "section", "initial_password"])
        ws4.append(["fin.lead@brilliance.edu", "fin_lead", "Anita", "Roy", "FINANCE", "+919900005555", "FIN-99", "Finance Lead", "Payroll", "InitPass!55"])

        ws5 = wb.create_sheet("Subjects & Enrollments")
        ws5.append(["subject_code", "subject_title", "subject_department", "is_elective", "credits", "academic_term", "section_label", "teacher_email", "student_email"])
        ws5.append(["ECON-205", "Behavioral Economics", "Economics", "TRUE", 3, "2026-27", "A", "econ.prof@brilliance.edu", "cs.stu@brilliance.edu"])
        ws5.append(["ECON-205", "Behavioral Economics", "Economics", "TRUE", 3, "2026-27", "A", "econ.prof@brilliance.edu", "phy.stu@brilliance.edu"])

        ws6 = wb.create_sheet("Fee Records")
        ws6.append(["student_roll_number", "title", "academic_term", "total_amount", "paid_amount", "due_date"])
        ws6.append(["CS-201", "Semester 3 Tuition", "2026-27", "60000.00", "40000.00", "2026-12-20"])

        ws7 = wb.create_sheet("Salary Records")
        ws7.append(["staff_email", "title", "pay_period", "base_salary", "allowances", "deductions", "net_salary", "paid_amount", "status", "payment_date"])
        ws7.append(["econ.prof@brilliance.edu", "November 2026 Salary", "2026-11", "80000.00", "5000.00", "2000.00", "", "83000.00", "", "2026-11-28"])
        ws7.append(["nt.staff@brilliance.edu", "November 2026 Salary", "2026-11", "1990000.00", "19000000.00", "0.00", "", "190000191.00", "", ""])

        buf = io.BytesIO()
        wb.save(buf)
        xlsx_file = SimpleUploadedFile(
            "college_import.xlsx",
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

        imp = self.client.post(
            "/api/v1/portal/super-admin/import-csv/",
            {"file": xlsx_file, "send_credentials_email": "true"},
            format="multipart",
        )
        self.assertEqual(imp.status_code, 201)
        self.assertEqual(imp.data["created_count"], 5)
        self.assertEqual(imp.data["offerings_created"], 1)
        self.assertEqual(imp.data["enrollments_created"], 2)
        self.assertEqual(imp.data["fees_synced"], 1)
        self.assertEqual(imp.data["salaries_synced"], 2)

        # Re-importing modified workbook (existing users + new fee row, 0 new users) updates cleanly with 201
        ws6.append(["CS-201", "Lab Fee", "2026-27", "5000.00", "5000.00", "2026-12-25"])
        buf2 = io.BytesIO()
        wb.save(buf2)
        xlsx_file2 = SimpleUploadedFile(
            "college_import_update.xlsx",
            buf2.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        imp2 = self.client.post(
            "/api/v1/portal/super-admin/import-csv/",
            {"file": xlsx_file2, "send_credentials_email": "false"},
            format="multipart",
        )
        self.assertEqual(imp2.status_code, 201)
        self.assertGreaterEqual(imp2.data["updated_count"], 5)
        self.assertEqual(imp2.data["fees_synced"], 2)

        # Verify export returns all 7 sheets, includes guardian, fee & salary data, and does NOT expose plaintext passwords
        exp = self.client.get("/api/v1/portal/super-admin/export-excel/")
        self.assertEqual(exp.status_code, 200)
        wb_exp = load_workbook(io.BytesIO(exp.content))
        self.assertEqual(
            wb_exp.sheetnames,
            [
                "Students",
                "Teaching Staff",
                "Non-Teaching Staff",
                "Others",
                "Subjects & Enrollments",
                "Fee Records",
                "Salary Records",
            ],
        )
        exported_text = " ".join(
            str(cell)
            for name in wb_exp.sheetnames
            for row in wb_exp[name].iter_rows(values_only=True)
            for cell in row
            if cell is not None
        )
        self.assertNotIn("InitPass!11", exported_text)
        self.assertIn("Password Set (Hashed)", exported_text)
        self.assertIn("Anil Das", exported_text)
        self.assertIn("Semester 3 Tuition", exported_text)
        self.assertIn("November 2026 Salary", exported_text)

        fee_rows = list(wb_exp["Fee Records"].iter_rows(values_only=True))
        self.assertEqual(fee_rows[0][0], "student_roll_number")
        self.assertEqual(fee_rows[1][0], "CS-201")

        # Verify Economics teacher sees both CS and Physics students under ECON-205 and their own salary record
        self.client.post("/api/v1/auth/logout/", {}, format="json")
        self.client.post(
            "/api/v1/auth/login/",
            {"identifier": "econ_prof", "password": "InitPass!33", "section": "staff"},
            format="json",
        )
        teach_dash = self.client.get("/api/v1/portal/teaching-staff/")
        self.assertEqual(teach_dash.status_code, 200)
        self.assertEqual(len(teach_dash.data["offerings"]), 1)
        self.assertEqual(teach_dash.data["offerings"][0]["enrolled_count"], 2)
        depts = {s["department"] for s in teach_dash.data["offerings"][0]["students"]}
        self.assertEqual(depts, {"Computer Science", "Physics"})
        self.assertEqual(len(teach_dash.data["salary_records"]), 1)
        self.assertEqual(teach_dash.data["salary_records"][0]["net_salary"], "83000.00")
        self.assertEqual(teach_dash.data["salary_records"][0]["status"], "PAID")

        # Verify CS student sees ECON-205 taught by Economics prof
        self.client.post("/api/v1/auth/logout/", {}, format="json")
        self.client.post(
            "/api/v1/auth/login/",
            {"identifier": "cs_stu", "password": "InitPass!11", "section": "student"},
            format="json",
        )
        stu_dash = self.client.get("/api/v1/portal/student/")
        self.assertEqual(stu_dash.status_code, 200)
        self.assertEqual(len(stu_dash.data["enrollments"]), 1)
        self.assertEqual(stu_dash.data["enrollments"][0]["subject_code"], "ECON-205")
        self.assertEqual(stu_dash.data["enrollments"][0]["teacher_department"], "Economics")

        # Forgot Password (OTP) flow when logged out
        self.client.post("/api/v1/auth/logout/", {}, format="json")
        with patch("accounts.views.secrets.randbelow", return_value=654321):
            fp_req = self.client.post(
                "/api/v1/auth/forgot-password/request-otp/",
                {"identifier": "cs_stu", "channel": "EMAIL"},
                format="json",
            )
        self.assertEqual(fp_req.status_code, 200)

        fp_reset = self.client.post(
            "/api/v1/auth/forgot-password/reset/",
            {
                "identifier": "cs_stu",
                "otp_code": "654321",
                "new_password": "RecoveredPass!2026",
                "confirm_password": "RecoveredPass!2026",
            },
            format="json",
        )
        self.assertEqual(fp_reset.status_code, 200)

        # Student logs in with recovered password
        re_login = self.client.post(
            "/api/v1/auth/login/",
            {"identifier": "cs_stu", "password": "RecoveredPass!2026", "section": "student"},
            format="json",
        )
        self.assertEqual(re_login.status_code, 200)

    def test_live_project_excel_file_auto_syncs_edits_to_website(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx_path = Path(tmpdir) / "college_data.xlsx"

            wb = Workbook()
            ws1 = wb.active
            ws1.title = "Students"
            ws1.append(["email", "username", "first_name", "last_name", "phone", "roll_number", "program", "department", "semester", "batch_year", "cgpa", "attendance_percentage", "enrollment_status", "initial_password", "password_status"])
            ws1.append(["live.stu@brilliance.edu", "live_stu", "Tara", "Patel", "+919811112222", "BA-LIVE-1", "B.Tech AI", "Computer Science", 2, "2026", "3.85", "95.00", "Active", "LivePass!123", ""])
            wb.save(xlsx_path)

            with override_settings(AUTO_SYNC_EXCEL=True, EXCEL_WORKBOOK_PATH=xlsx_path):
                # Signing in triggers auto-sync of college_data.xlsx -> creates student & profile
                login_res = self.client.post(
                    "/api/v1/auth/login/",
                    {"identifier": "live_stu", "password": "LivePass!123", "section": "student"},
                    format="json",
                )
                self.assertEqual(login_res.status_code, 200)

                dash1 = self.client.get("/api/v1/portal/student/")
                self.assertEqual(dash1.status_code, 200)
                self.assertEqual(dash1.data["user"]["profile"]["semester"], 2)
                self.assertEqual(dash1.data["user"]["profile"]["cgpa"], "3.85")

                # Edit the Excel file on disk (bump semester to 3, CGPA to 3.92, last_name to 'Sharma')
                wb2 = load_workbook(xlsx_path)
                ws_edit = wb2["Students"]
                ws_edit.cell(row=2, column=4, value="Sharma")
                ws_edit.cell(row=2, column=9, value=3)
                ws_edit.cell(row=2, column=11, value="3.92")
                wb2.save(xlsx_path)

                # Refreshing the student portal endpoint automatically reflects Excel edits
                dash2 = self.client.get("/api/v1/portal/student/")
                self.assertEqual(dash2.status_code, 200)
                self.assertEqual(dash2.data["user"]["last_name"], "Sharma")
                self.assertEqual(dash2.data["user"]["profile"]["semester"], 3)
                self.assertEqual(dash2.data["user"]["profile"]["cgpa"], "3.92")

                # Deleting a student in DB/Django Admin removes them from college_data.xlsx
                live_user = User.objects.get(email="live.stu@brilliance.edu")
                with self.captureOnCommitCallbacks(execute=True):
                    live_user.delete()

                wb_after_del = load_workbook(xlsx_path)
                stu_emails = [
                    r[0]
                    for r in wb_after_del["Students"].iter_rows(min_row=2, values_only=True)
                    if r and r[0]
                ]
                self.assertNotIn("live.stu@brilliance.edu", stu_emails)

    def test_session_expires_after_inactivity_timeout(self):
        # Log in as student
        res = self.client.post(
            "/api/v1/auth/login/",
            {"identifier": self.student.email, "password": self.password, "section": "student"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me/").status_code, 200)

        # Simulate reopening the website 3 hours later (> 2h timeout)
        session = self.client.session
        session["last_activity_ts"] = int(time.time()) - (3 * 3600)
        session.save()

        me_expired = self.client.get("/api/v1/auth/me/")
        self.assertEqual(me_expired.status_code, 401)

        page_expired = self.client.get("/student/")
        self.assertEqual(page_expired.status_code, 302)
        self.assertIn("/login/", page_expired["Location"])

    def test_finance_salary_creation_non_teaching_view_and_excel_sync(self):
        # Log in as existing finance user
        login_res = self.client.post(
            "/api/v1/auth/login/",
            {"identifier": self.finance.email, "password": self.password, "section": "others"},
            format="json",
        )
        self.assertEqual(login_res.status_code, 200)

        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx_path = Path(tmpdir) / "college_data.xlsx"
            with override_settings(AUTO_SYNC_EXCEL=True, EXCEL_WORKBOOK_PATH=xlsx_path):
                with self.captureOnCommitCallbacks(execute=True):
                    create_res = self.client.post(
                        "/api/v1/portal/finance/",
                        {
                            "record_type": "salary",
                            "staff_id": str(self.non_teaching.id),
                            "title": "December 2026 Salary",
                            "pay_period": "2026-12",
                            "base_salary": "40000.00",
                            "allowances": "3000.00",
                            "deductions": "1500.00",
                            "paid_amount": "20000.00",
                            "payment_date": "2026-12-05",
                        },
                        format="json",
                    )
                self.assertEqual(create_res.status_code, 201)

                # Finance dashboard shows salary summary & record
                fin_dash = self.client.get("/api/v1/portal/finance/")
                self.assertEqual(fin_dash.status_code, 200)
                self.assertEqual(fin_dash.data["salary_summary"]["total_payroll"], "41500.00")
                self.assertEqual(fin_dash.data["salary_summary"]["total_paid"], "20000.00")
                self.assertEqual(len(fin_dash.data["salary_records"]), 1)
                self.assertEqual(fin_dash.data["salary_records"][0]["status"], "PARTIAL")

                # Signal wrote Salary Records sheet to project workbook
                wb = load_workbook(xlsx_path)
                self.assertIn("Salary Records", wb.sheetnames)
                sal_rows = list(wb["Salary Records"].iter_rows(min_row=2, values_only=True))
                self.assertEqual(len(sal_rows), 1)
                self.assertEqual(sal_rows[0][0], self.non_teaching.email)

        # Non-Teaching Staff logs in and sees their own salary record
        self.client.post("/api/v1/auth/logout/", {}, format="json")
        self.client.post(
            "/api/v1/auth/login/",
            {"identifier": self.non_teaching.email, "password": self.password, "section": "staff"},
            format="json",
        )
        nt_dash = self.client.get("/api/v1/portal/non-teaching-staff/")
        self.assertEqual(nt_dash.status_code, 200)
        self.assertEqual(len(nt_dash.data["salary_records"]), 1)
        self.assertEqual(nt_dash.data["salary_records"][0]["title"], "December 2026 Salary")
        self.assertEqual(nt_dash.data["salary_records"][0]["net_salary"], "41500.00")
        self.assertEqual(nt_dash.data["salary_records"][0]["status"], "PARTIAL")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        BREVO_API_KEY="test-brevo-key",
        DEFAULT_FROM_EMAIL="sender@brilliance.edu",
    )
    def test_brevo_https_email_api_delivery_for_otp(self):
        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"messageId":"abc123"}'

        captured = {}

        def _fake_urlopen(req, timeout=10):
            captured["url"] = req.full_url
            captured["headers"] = dict(req.header_items())
            captured["body"] = req.data.decode("utf-8")
            return _FakeResp()

        with (
            patch("accounts.views.secrets.randbelow", return_value=246810),
            patch("accounts.notifications.urllib.request.urlopen", side_effect=_fake_urlopen),
        ):
            res = self.client.post(
                "/api/v1/auth/forgot-password/request-otp/",
                {"identifier": self.student.email, "channel": "EMAIL"},
                format="json",
            )

        self.assertEqual(res.status_code, 200)
        self.assertIn("(brevo)", res.data["message"])
        self.assertEqual(captured["url"], "https://api.brevo.com/v3/smtp/email")
        self.assertIn("246810", captured["body"])
        self.assertIn("sender@brilliance.edu", captured["body"])
