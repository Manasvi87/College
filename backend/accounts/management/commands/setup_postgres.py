import os
import sqlite3
from pathlib import Path

import psycopg
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create PostgreSQL database (if missing), run migrations, and migrate existing SQLite data."

    def handle(self, *args, **options):
        password = os.getenv("POSTGRES_PASSWORD", "")
        if not password:
            raise CommandError(
                "POSTGRES_PASSWORD is empty in backend/.env. Set it first and re-run setup_postgres."
            )

        db_name = os.getenv("POSTGRES_DB", "college_db")
        db_user = os.getenv("POSTGRES_USER", "postgres")
        db_host = os.getenv("POSTGRES_HOST", "localhost")
        db_port = os.getenv("POSTGRES_PORT", "5432")

        with psycopg.connect(
            dbname="postgres",
            user=db_user,
            password=password,
            host=db_host,
            port=db_port,
            autocommit=True,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
                if not cur.fetchone():
                    cur.execute(f'CREATE DATABASE "{db_name}"')
                    self.stdout.write(self.style.SUCCESS(f"Created PostgreSQL database '{db_name}'."))
                else:
                    self.stdout.write(f"PostgreSQL database '{db_name}' already exists.")

        call_command("migrate")

        from accounts.models import User

        sqlite_path = Path(settings.BASE_DIR) / "db.sqlite3"
        if sqlite_path.exists() and not User.objects.exists():
            self.stdout.write("Copying existing users from db.sqlite3 into PostgreSQL...")
            sconn = sqlite3.connect(sqlite_path)
            sconn.row_factory = sqlite3.Row
            rows = sconn.execute("SELECT * FROM accounts_user").fetchall()
            for row in rows:
                User.objects.create(
                    id=row["id"],
                    password=row["password"],
                    last_login=row["last_login"],
                    is_superuser=bool(row["is_superuser"]),
                    username=row["username"],
                    first_name=row["first_name"],
                    last_name=row["last_name"],
                    email=row["email"],
                    is_staff=bool(row["is_staff"]),
                    is_active=bool(row["is_active"]),
                    date_joined=row["date_joined"],
                    role=row["role"],
                    phone=row["phone"] if "phone" in row.keys() else "",
                    must_change_password=bool(row["must_change_password"])
                    if "must_change_password" in row.keys()
                    else False,
                )
            sconn.close()
            self.stdout.write(self.style.SUCCESS(f"Migrated {len(rows)} user(s) from SQLite to PostgreSQL."))
