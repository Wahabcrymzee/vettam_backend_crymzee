from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model
from django.db import transaction

from api.admins.models import AdminProfile

User = get_user_model()


class Command(BaseCommand):
    help = "Create a Super Admin user"

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            type=str,
            required=True,
            help="Email address for the Super Admin",
        )
        parser.add_argument(
            "--password",
            type=str,
            required=True,
            help="Password for the Super Admin",
        )
        parser.add_argument(
            "--first-name",
            type=str,
            required=True,
            help="First name of the Super Admin",
        )
        parser.add_argument(
            "--last-name",
            type=str,
            required=True,
            help="Last name of the Super Admin",
        )

    def handle(self, *args, **options):
        email = options["email"]
        password = options["password"]
        first_name = options["first_name"]
        last_name = options["last_name"]

        # Check if user already exists
        if User.objects.filter(email=email).exists():
            raise CommandError(f"User with email '{email}' already exists.")

        try:
            with transaction.atomic():
                # Create User
                user = User.objects.create(
                    email=email,
                    role=User.Role.ADMIN,
                    username=User.generate_username(email, User.Role.ADMIN),
                    is_verified=True,
                    is_active=True,
                    is_staff=True,
                )
                user.set_password(password)
                user.save()

                # Create AdminProfile
                admin_profile = AdminProfile.objects.create(
                    user=user,
                    admin_role=AdminProfile.AdminRole.SUPER_ADMIN,
                    first_name=first_name,
                    last_name=last_name,
                    is_active=True,
                )

                self.stdout.write(
                    self.style.SUCCESS(
                        f"Successfully created Super Admin: {admin_profile.full_name} ({email})"
                    )
                )

        except Exception as e:
            raise CommandError(f"Error creating Super Admin: {str(e)}")