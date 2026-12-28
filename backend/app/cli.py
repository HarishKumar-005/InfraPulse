"""Administrative CLI commands for controlled InfraPulse provisioning."""
from __future__ import annotations

import argparse
import getpass
import sys
import uuid
from collections.abc import Sequence

from app.core.config import get_settings
from app.core.permissions import RoleCode, parse_role_code
from app.db.session import get_session_factory
from app.services.auth_service import AuthService
from app.services.demo_seed_service import (
    DemoPlatformAdminSeedSummary,
    DemoSeedError,
    DemoSeedService,
    DemoSeedSummary,
)
from app.services.membership_service import MembershipService
from app.services.platform_admin_service import PlatformAdminService
from app.services.project_service import ProjectService
from app.storage.s3_compatible_storage import S3CompatibleStorageClient, StorageError


def _run_create_user() -> int:
    email = input("Email: ").strip()
    display_name = input("Display name: ").strip()
    password = getpass.getpass("Password (12-128 characters): ")
    confirm = getpass.getpass("Confirm password: ")

    if password != confirm:
        print("Error: Passwords do not match.", file=sys.stderr)
        return 1

    settings = get_settings()
    session_factory = get_session_factory()
    service = AuthService()

    with session_factory() as session:
        try:
            user = service.create_user_cli(
                session,
                email=email,
                display_name=display_name,
                password=password,
                settings=settings,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    print(
        f"Created active user id={user.id} email={user.email} "
        f"display_name={user.display_name!r} (no project role assigned)."
    )
    return 0


def _run_assign_project_role(
    *,
    project_id_raw: str,
    email: str,
    role_raw: str,
    contractor_id_raw: str | None,
) -> int:
    try:
        project_id = uuid.UUID(project_id_raw)
    except ValueError:
        print(f"Error: Invalid project UUID '{project_id_raw}'.", file=sys.stderr)
        return 1

    try:
        role_code = parse_role_code(role_raw)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    contractor_id: uuid.UUID | None = None
    if contractor_id_raw is not None:
        try:
            contractor_id = uuid.UUID(contractor_id_raw)
        except ValueError:
            print(f"Error: Invalid contractor UUID '{contractor_id_raw}'.", file=sys.stderr)
            return 1

    session_factory = get_session_factory()
    service = MembershipService()

    with session_factory() as session:
        try:
            membership, created_new = service.assign_project_role_cli(
                session,
                project_id=project_id,
                email=email,
                role_code=role_code,
                contractor_id=contractor_id,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    verb = "Assigned" if created_new else "Reactivated"
    print(
        f"{verb} membership id={membership.id} project_id={membership.project_id} "
        f"user={membership.user_email} role={membership.role_code.value} "
        f"contractor_id={membership.contractor_id}"
    )
    return 0


def _run_init_storage() -> int:
    settings = get_settings()
    storage = S3CompatibleStorageClient(settings)
    try:
        storage.ensure_bucket_exists(allow_create=(settings.STORAGE_PROVIDER != "neon_s3"))
    except StorageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Verified private evidence bucket '{storage.bucket_name}'.")
    return 0


def _print_demo_seed_summary(summary: DemoSeedSummary) -> None:
    mode_label = "DRY-RUN PREVIEW (no database changes committed)" if summary.dry_run else "APPLIED"
    print(f"=== InfraPulse Development Demo Seed [{mode_label}] ===")
    print(
        f"Project: {summary.project.name} (id={summary.project.id}, "
        f"status={summary.project.status}, action={summary.project.outcome})"
    )
    print("Contractors:")
    for contractor in summary.contractors:
        print(
            f"  - {contractor.name} (id={contractor.id}, "
            f"status={contractor.status}, action={contractor.outcome})"
        )
    print("Accounts & Role Assignments:")
    for acct in summary.accounts:
        contractor_info = acct.contractor_name or "None (project-wide)"
        print(
            f"  - {acct.email} | role={acct.role_code.value} | "
            f"contractor={contractor_info} | user={acct.user_outcome} | "
            f"membership={acct.membership_outcome}"
        )
    if summary.platform_admin is not None:
        pa = summary.platform_admin
        print(
            f"  - {pa.email} | role={pa.role_code.value} | "
            f"scope=INSTALLATION | user={pa.user_outcome} | "
            f"role_assignment={pa.role_outcome}"
        )
    print(
        f"Activity Compatibility Rules: created={summary.compatibility_rules_created}, "
        f"reused={summary.compatibility_rules_reused}"
    )
    print("Work Zones:")
    for zone in summary.work_zones:
        print(f"  - {zone.name} (id={zone.id}, status={zone.status}, action={zone.outcome})")
    print("Work Packages & Reservations:")
    for wp in summary.work_packages:
        print(f"  - {wp.name} (id={wp.id}, status={wp.status}, action={wp.outcome})")
    print(f"Task Dependency (WP1 -> WP3): action={summary.dependency_outcome}")
    print("Next steps:")
    print("  1. Start/ensure the app is running and open http://localhost:5173/login.")
    print("  2. Sign in with any of the emails above using the password set in your local .env.")
    print("  3. Tip: open separate browser tabs to test different roles side by side.")


def _print_demo_platform_admin_summary(summary: DemoPlatformAdminSeedSummary) -> None:
    mode_label = "DRY-RUN PREVIEW (no database changes committed)" if summary.dry_run else "APPLIED"
    acct = summary.account
    print(f"=== InfraPulse Development Demo Platform Admin [{mode_label}] ===")
    print(
        f"  - {acct.email} (id={acct.user_id}, display_name={acct.display_name!r}) | "
        f"role={acct.role_code.value} | user={acct.user_outcome} | "
        f"role_assignment={acct.role_outcome}"
    )
    print("Next steps:")
    print("  1. Open http://localhost:5173/login and sign in with the email above.")
    print("  2. Open http://localhost:5173/platform-admin to verify Platform Admin access.")


def _run_seed_demo(*, dry_run: bool) -> int:
    settings = get_settings()
    session_factory = get_session_factory()
    service = DemoSeedService()

    with session_factory() as session:
        try:
            summary = service.seed_demo(session, settings=settings, dry_run=dry_run)
            if dry_run:
                session.rollback()
            else:
                session.commit()
        except DemoSeedError as exc:
            session.rollback()
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    _print_demo_seed_summary(summary)
    return 0


def _run_seed_demo_platform_admin(*, dry_run: bool, prompt_password: bool) -> int:
    settings = get_settings()
    session_factory = get_session_factory()
    service = DemoSeedService()

    password_override: str | None = None
    if prompt_password:
        password = getpass.getpass("Demo Platform Admin password (12-128 characters): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1
        password_override = password

    with session_factory() as session:
        try:
            summary = service.seed_demo_platform_admin(
                session,
                settings=settings,
                password_override=password_override,
                dry_run=dry_run,
            )
            if dry_run:
                session.rollback()
            else:
                session.commit()
        except DemoSeedError as exc:
            session.rollback()
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    _print_demo_platform_admin_summary(summary)
    return 0


def _run_create_project(
    *,
    name: str,
    description: str | None,
    admin_email: str,
) -> int:
    session_factory = get_session_factory()
    service = ProjectService()

    with session_factory() as session:
        try:
            project = service.create_project_cli(
                session,
                name=name,
                description=description,
                admin_email=admin_email,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    print(
        f"Created project id={project.id} name={project.name!r} "
        f"status={project.status} initial_admin_email={admin_email.strip().lower()}"
    )
    return 0


def _run_bootstrap_platform_admin(
    *,
    email: str,
    create_if_missing: bool,
    display_name: str | None,
) -> int:
    settings = get_settings()
    session_factory = get_session_factory()
    service = PlatformAdminService()

    password: str | None = None
    resolved_name: str | None = display_name
    if create_if_missing:
        if not resolved_name or not resolved_name.strip():
            resolved_name = input("Display name: ").strip()
        password = getpass.getpass("Password (12-128 characters): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            print("Error: Passwords do not match.", file=sys.stderr)
            return 1

    with session_factory() as session:
        try:
            user, created_user = service.bootstrap_platform_admin_cli(
                session,
                email=email,
                display_name=resolved_name,
                password=password,
                settings=settings,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    action = "Provisioned and bootstrapped" if created_user else "Bootstrapped"
    print(
        f"{action} initial PLATFORM_ADMINISTRATOR user id={user.id} email={user.email} "
        f"display_name={user.display_name!r}."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="InfraPulse controlled administration CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "create-user",
        help="Interactively provision a new active InfraPulse user (without project roles).",
    )

    project_parser = subparsers.add_parser(
        "create-project",
        help="Atomically create a project and assign its initial PROJECT_ADMINISTRATOR.",
    )
    project_parser.add_argument(
        "--name",
        required=True,
        help="Unique project name (1-200 characters).",
    )
    project_parser.add_argument(
        "--admin-email",
        required=True,
        help="Email of an existing active user to bootstrap as PROJECT_ADMINISTRATOR.",
    )
    project_parser.add_argument(
        "--description",
        required=False,
        default=None,
        help="Optional project scope summary.",
    )

    assign_parser = subparsers.add_parser(
        "assign-project-role",
        help="Assign or bootstrap an official role for an existing user on an existing project.",
    )
    assign_parser.add_argument(
        "--project-id",
        required=True,
        help="UUID of an existing InfraPulse project.",
    )
    assign_parser.add_argument(
        "--email",
        required=True,
        help="Email of an existing active InfraPulse user.",
    )
    assign_parser.add_argument(
        "--role",
        required=True,
        choices=[role.value for role in RoleCode],
        help="One of the four official InfraPulse role codes.",
    )
    assign_parser.add_argument(
        "--contractor-id",
        required=False,
        default=None,
        help="UUID of an active contractor (required for contractor-scoped roles only).",
    )
    subparsers.add_parser(
        "init-storage",
        help="Ensure the private SeaweedFS evidence bucket exists.",
    )
    seed_parser = subparsers.add_parser(
        "seed-demo",
        help="Development-only idempotent seeder for 4 demo role users and sample project data.",
    )
    seed_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview demo seeding actions and validations without committing database changes.",
    )
    seed_pa_parser = subparsers.add_parser(
        "seed-demo-platform-admin",
        help=(
            "Development-only idempotent seeder for the dedicated demo "
            "PLATFORM_ADMINISTRATOR account without bypassing bootstrap protections."
        ),
    )
    seed_pa_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview platform admin demo provisioning without committing database changes.",
    )
    seed_pa_parser.add_argument(
        "--prompt-password",
        action="store_true",
        help=(
            "Interactively enter the demo password via getpass instead of "
            "DEMO_PLATFORM_ADMIN_PASSWORD."
        ),
    )
    bootstrap_parser = subparsers.add_parser(
        "bootstrap-platform-admin",
        help=(
            "One-time installation bootstrap for the initial PLATFORM_ADMINISTRATOR "
            "(locked once any active Platform Administrator exists)."
        ),
    )
    bootstrap_parser.add_argument(
        "--email",
        required=True,
        help="Email of the user to bootstrap as initial PLATFORM_ADMINISTRATOR.",
    )
    bootstrap_parser.add_argument(
        "--create-if-missing",
        action="store_true",
        help="Interactively create the user account with getpass if it does not yet exist.",
    )
    bootstrap_parser.add_argument(
        "--display-name",
        required=False,
        default=None,
        help="Display name when creating a new account with --create-if-missing.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "create-user":
        return _run_create_user()
    if args.command == "create-project":
        return _run_create_project(
            name=args.name,
            description=args.description,
            admin_email=args.admin_email,
        )
    if args.command == "assign-project-role":
        return _run_assign_project_role(
            project_id_raw=args.project_id,
            email=args.email,
            role_raw=args.role,
            contractor_id_raw=args.contractor_id,
        )
    if args.command == "init-storage":
        return _run_init_storage()
    if args.command == "seed-demo":
        return _run_seed_demo(dry_run=bool(args.dry_run))
    if args.command == "seed-demo-platform-admin":
        return _run_seed_demo_platform_admin(
            dry_run=bool(args.dry_run),
            prompt_password=bool(args.prompt_password),
        )
    if args.command == "bootstrap-platform-admin":
        return _run_bootstrap_platform_admin(
            email=args.email,
            create_if_missing=bool(args.create_if_missing),
            display_name=args.display_name,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
