from django.urls import path

from .views import (
    AcademicsManageView,
    BulkImportUsersView,
    ChangePasswordView,
    CsrfCookieView,
    ExcelExportView,
    ExcelTemplateView,
    FinanceDashboardView,
    LoginView,
    LogoutView,
    MeView,
    NonTeachingStaffDashboardView,
    PasswordSwitchAccountView,
    ProfileUpdateView,
    ProjectExcelSyncView,
    RequestForgotPasswordOTPView,
    RequestPasswordOTPView,
    ResetPasswordWithOTPView,
    ReturnToSuperAdminView,
    SendCredentialsEmailView,
    StudentDashboardView,
    SuperAdminSwitchUserView,
    SuperAdminUsersView,
    TeachingStaffDashboardView,
)


urlpatterns = [
    path("auth/csrf/", CsrfCookieView.as_view(), name="api-csrf"),
    path("auth/login/", LoginView.as_view(), name="api-login"),
    path("auth/logout/", LogoutView.as_view(), name="api-logout"),
    path("auth/me/", MeView.as_view(), name="api-me"),
    path("auth/request-password-otp/", RequestPasswordOTPView.as_view(), name="api-request-password-otp"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="api-change-password"),
    path(
        "auth/forgot-password/request-otp/",
        RequestForgotPasswordOTPView.as_view(),
        name="api-forgot-password-request-otp",
    ),
    path(
        "auth/forgot-password/reset/",
        ResetPasswordWithOTPView.as_view(),
        name="api-forgot-password-reset",
    ),
    path("auth/switch-user/", SuperAdminSwitchUserView.as_view(), name="api-switch-user"),
    path("auth/return-superadmin/", ReturnToSuperAdminView.as_view(), name="api-return-superadmin"),
    path(
        "auth/switch-with-password/",
        PasswordSwitchAccountView.as_view(),
        name="api-switch-with-password",
    ),
    path("portal/profile/", ProfileUpdateView.as_view(), name="api-portal-profile"),
    path("portal/student/", StudentDashboardView.as_view(), name="api-portal-student"),
    path(
        "portal/teaching-staff/",
        TeachingStaffDashboardView.as_view(),
        name="api-portal-teaching-staff",
    ),
    path(
        "portal/non-teaching-staff/",
        NonTeachingStaffDashboardView.as_view(),
        name="api-portal-non-teaching-staff",
    ),
    path("portal/finance/", FinanceDashboardView.as_view(), name="api-portal-finance"),
    path("portal/academics/", AcademicsManageView.as_view(), name="api-portal-academics"),
    path(
        "portal/super-admin/users/",
        SuperAdminUsersView.as_view(),
        name="api-portal-super-admin-users",
    ),
    path(
        "portal/super-admin/import-csv/",
        BulkImportUsersView.as_view(),
        name="api-portal-super-admin-import-csv",
    ),
    path(
        "portal/super-admin/excel-template/",
        ExcelTemplateView.as_view(),
        name="api-portal-super-admin-excel-template",
    ),
    path(
        "portal/super-admin/export-excel/",
        ExcelExportView.as_view(),
        name="api-portal-super-admin-export-excel",
    ),
    path(
        "portal/super-admin/send-credentials/",
        SendCredentialsEmailView.as_view(),
        name="api-portal-super-admin-send-credentials",
    ),
    path(
        "portal/super-admin/project-excel/",
        ProjectExcelSyncView.as_view(),
        name="api-portal-super-admin-project-excel",
    ),
]
