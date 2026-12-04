import base64
import json
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.mail import send_mail


def mask_email(email):
    if not email or "@" not in email:
        return ""
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*"
    else:
        masked_local = local[0] + ("*" * (len(local) - 2)) + local[-1]
    return f"{masked_local}@{domain}"


def mask_phone(phone):
    if not phone:
        return ""
    cleaned = phone.strip()
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    return ("*" * (len(cleaned) - 4)) + cleaned[-4:]


def _is_console_email_backend():
    return "console" in (getattr(settings, "EMAIL_BACKEND", "") or "").lower()


def send_onboarding_credentials_email(user, initial_password, login_url=""):
    subject = "Your Brilliance Academy Login Credentials"
    portal_link = login_url or "http://127.0.0.1:8000/login/"
    body = (
        f"Hello {user.first_name or user.username},\n\n"
        f"Your {user.get_role_display()} account has been created on Brilliance Academy.\n\n"
        f"Login Details:\n"
        f"  Username: {user.username}\n"
        f"  Email:    {user.email}\n"
        f"  Password: {initial_password}\n"
        f"  Login URL: {portal_link}\n\n"
        f"You can sign in using your username or email and the password above.\n"
        f"After signing in, you also have the option to change your password anytime "
        f"(verified via an OTP sent to your registered email or phone number).\n\n"
        f"Regards,\n"
        f"Brilliance Academy Administration"
    )
    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )
        return {
            "sent": True,
            "mode": "console" if _is_console_email_backend() else "smtp",
        }
    except Exception as exc:
        return {"sent": False, "error": str(exc)}


def send_password_change_otp(user, channel, otp_code):
    if channel == "EMAIL":
        subject = "Brilliance Academy Password Change OTP"
        body = (
            f"Hello {user.first_name or user.username},\n\n"
            f"Your 6-digit verification OTP to change your Brilliance Academy password is:\n\n"
            f"    {otp_code}\n\n"
            f"This OTP expires in 10 minutes. If you did not request this, please ignore this email.\n"
        )
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )
            return {
                "sent": True,
                "mode": "console" if _is_console_email_backend() else "smtp",
                "destination": mask_email(user.email),
            }
        except Exception as exc:
            return {"sent": False, "error": str(exc)}

    if channel == "PHONE":
        sid = getattr(settings, "TWILIO_ACCOUNT_SID", "")
        token = getattr(settings, "TWILIO_AUTH_TOKEN", "")
        from_num = getattr(settings, "TWILIO_FROM_NUMBER", "")
        sms_text = (
            f"Brilliance Academy: Your password change OTP is {otp_code}. "
            f"Valid for 10 minutes."
        )

        if sid and token and from_num:
            try:
                url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
                data = urllib.parse.urlencode(
                    {"To": user.phone, "From": from_num, "Body": sms_text}
                ).encode("utf-8")
                auth = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
                req = urllib.request.Request(
                    url,
                    data=data,
                    headers={"Authorization": f"Basic {auth}"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    json.loads(resp.read().decode("utf-8"))
                return {
                    "sent": True,
                    "mode": "sms",
                    "destination": mask_phone(user.phone),
                }
            except Exception as exc:
                return {"sent": False, "error": str(exc)}

        # Console fallback when SMS gateway env vars are not configured
        print(f"[DEV SMS OTP] To {user.phone} ({user.email}): {sms_text}")
        return {
            "sent": True,
            "mode": "console",
            "destination": mask_phone(user.phone),
        }

    return {"sent": False, "error": "Unsupported OTP channel."}
