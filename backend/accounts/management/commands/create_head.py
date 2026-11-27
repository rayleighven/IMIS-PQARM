"""
Management command to create the initial Head of Office account.
"""

from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model

User = get_user_model()


class Command(BaseCommand):
    help = "Creates the initial Head of Office account with full oversight privileges."

    def add_arguments(self, parser):
        parser.add_argument('--username', type=str, help="Username for the Head account")
        parser.add_argument('--email', type=str, help="Email address for the Head account")
        parser.add_argument('--password', type=str, help="Password for the Head account")
        parser.add_argument('--first-name', type=str, default="", help="First name")
        parser.add_argument('--last-name', type=str, default="", help="Last name")

    def handle(self, *args, **options):
        username = options.get('username')
        email = options.get('email')
        password = options.get('password')
        first_name = options.get('first_name') or ""
        last_name = options.get('last_name') or ""

        # Interactive prompts if arguments were omitted
        if not username:
            username = input("Enter username for Head of Office: ").strip()
            if not username:
                raise CommandError("Username cannot be blank.")

        if User.objects.filter(username__iexact=username).exists():
            raise CommandError(f"A user with username '{username}' already exists.")

        if not email:
            email = input("Enter email address: ").strip()

        if not first_name:
            first_name = input("Enter first name (optional): ").strip()

        if not last_name:
            last_name = input("Enter last name (optional): ").strip()

        if not password:
            while True:
                pw1 = getpass("Enter password (minimum 8 characters): ")
                if len(pw1) < 8:
                    self.stdout.write(self.style.WARNING("Password must be at least 8 characters."))
                    continue
                pw2 = getpass("Confirm password: ")
                if pw1 != pw2:
                    self.stdout.write(self.style.WARNING("Passwords do not match. Please re-enter."))
                    continue
                password = pw1
                break

        # Create head user
        head_user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
            role=User.ROLE_HEAD,
            is_staff=True,
            is_superuser=True
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Head account '{head_user.username}' ({head_user.get_role_display()}) created successfully."
            )
        )
