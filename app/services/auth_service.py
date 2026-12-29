from datetime import date

from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.user import User, UserRole
from app.repositories.branch_repository import BranchRepository
from app.repositories.user_repository import UserRepository
from app.services.audit_service import log_action

PUBLIC_SELF_REGISTER_ROLES = {
    UserRole.STUDENT.value,
    UserRole.PARENT.value,
    UserRole.TEACHER.value,
}


class AuthError(ValueError):
    """Raised on authentication or registration rule violations."""


def _normalize_code(value: str | None) -> str | None:
    cleaned = (value or "").strip().upper()
    return cleaned or None


def _normalize_email(value: str | None) -> str | None:
    cleaned = (value or "").strip().lower()
    return cleaned or None


def _validate_dob(dob: date | None, *, required: bool) -> date | None:
    if dob is None:
        if required:
            raise AuthError("Date of birth is required.")
        return None
    if dob > date.today():
        raise AuthError("Date of birth cannot be in the future.")
    if dob.year < 1920:
        raise AuthError("Please enter a valid date of birth.")
    return dob


def register_user(
    db: Session,
    *,
    full_name: str,
    password: str,
    role: str,
    branch_id: int | None,
    date_of_birth: date | None = None,
    admission_no: str | None = None,
    employee_id: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    class_name: str | None = None,
    section: str | None = None,
    student_id: str | None = None,
    ip_address: str | None = None,
) -> User:
    normalized_role = (role or UserRole.STUDENT.value).strip().upper()
    if normalized_role not in PUBLIC_SELF_REGISTER_ROLES:
        raise AuthError(
            "Self-registration is restricted to Student, Parent, or Teacher roles. "
            "Admin roles must be assigned by an administrator."
        )

    cleaned_name = (full_name or "").strip()
    if len(cleaned_name) < 2:
        raise AuthError("Full name must be at least 2 characters long.")

    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters long.")

    validated_dob = _validate_dob(date_of_birth, required=True)
    norm_admission = _normalize_code(admission_no)
    norm_employee = _normalize_code(employee_id)
    norm_email = _normalize_email(email)
    norm_student_id = _normalize_code(student_id)

    user_repo = UserRepository(db)

    if normalized_role == UserRole.STUDENT.value:
        if not norm_admission:
            raise AuthError("Admission No is required for student registration.")
        if user_repo.get_by_admission_no(norm_admission):
            raise AuthError("An account with this Admission No already exists.")
        norm_employee = None
        norm_student_id = norm_admission
    elif normalized_role == UserRole.TEACHER.value:
        if not norm_employee:
            raise AuthError("Employee ID is required for teacher registration.")
        if user_repo.get_by_employee_id(norm_employee):
            raise AuthError("An account with this Employee ID already exists.")
        norm_admission = None
        norm_student_id = None
    elif normalized_role == UserRole.PARENT.value:
        if not norm_email:
            raise AuthError("Email address is required for parent registration.")
        # Parents reference their ward's admission no without taking the unique admission_no slot
        if norm_admission and not norm_student_id:
            norm_student_id = norm_admission
        norm_admission = None
        norm_employee = None

    if norm_email and user_repo.get_by_email(norm_email):
        raise AuthError("An account with this email address already exists.")

    if branch_id is not None:
        branch = BranchRepository(db).get_by_id(branch_id)
        if not branch or not branch.is_active:
            raise AuthError("Please select an active school branch.")

    user = User(
        full_name=cleaned_name,
        email=norm_email,
        admission_no=norm_admission,
        employee_id=norm_employee,
        date_of_birth=validated_dob,
        phone=phone.strip() if phone else None,
        password_hash=hash_password(password),
        role=normalized_role,
        branch_id=branch_id,
        class_name=class_name.strip() if class_name else None,
        section=section.strip() if section else None,
        student_id=norm_student_id,
        is_active=True,
    )
    user_repo.create(user)
    log_action(
        db,
        user_id=user.id,
        action="USER_REGISTERED",
        entity_type="user",
        entity_id=user.id,
        metadata={"role": user.role, "branch_id": user.branch_id, "login_id": user.login_id},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    *,
    identifier: str | None = None,
    email: str | None = None,
    password: str,
    ip_address: str | None = None,
) -> User | None:
    login_value = (identifier or email or "").strip()
    if not login_value:
        return None

    user_repo = UserRepository(db)
    user = user_repo.get_by_identifier(login_value)
    if not user or not verify_password(password, user.password_hash):
        log_action(
            db,
            user_id=user.id if user else None,
            action="LOGIN_FAILED",
            entity_type="user",
            entity_id=user.id if user else None,
            metadata={"identifier": login_value.lower()},
            ip_address=ip_address,
        )
        db.commit()
        return None
    if not user.is_active:
        return None

    log_action(
        db,
        user_id=user.id,
        action="LOGIN_SUCCESS",
        entity_type="user",
        entity_id=user.id,
        metadata={"role": user.role, "login_id": user.login_id},
        ip_address=ip_address,
    )
    db.commit()
    return user


def admin_create_user(
    db: Session,
    *,
    actor: User,
    full_name: str,
    password: str,
    role: str,
    branch_id: int | None,
    email: str | None = None,
    admission_no: str | None = None,
    employee_id: str | None = None,
    date_of_birth: date | None = None,
    phone: str | None = None,
    class_name: str | None = None,
    section: str | None = None,
    student_id: str | None = None,
    ip_address: str | None = None,
) -> User:
    normalized_role = role.strip().upper()
    valid_roles = {r.value for r in UserRole}
    if normalized_role not in valid_roles:
        raise AuthError("Invalid role specified.")

    if actor.role == UserRole.BRANCH_ADMIN.value:
        if normalized_role in {UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value}:
            raise AuthError("Branch Admins cannot assign administrative roles.")
        branch_id = actor.branch_id

    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters long.")

    validated_dob = _validate_dob(date_of_birth, required=False)
    norm_email = _normalize_email(email)
    norm_admission = _normalize_code(admission_no)
    norm_employee = _normalize_code(employee_id)
    norm_student_id = _normalize_code(student_id)

    if normalized_role == UserRole.STUDENT.value and not (norm_admission or norm_email):
        raise AuthError("Please provide an Admission No (or Email) for the student.")
    if normalized_role == UserRole.TEACHER.value and not (norm_employee or norm_email):
        raise AuthError("Please provide an Employee ID (or Email) for the teacher.")
    if normalized_role not in {UserRole.STUDENT.value, UserRole.TEACHER.value} and not norm_email:
        raise AuthError("Email address is required for this role.")

    user_repo = UserRepository(db)
    if norm_email and user_repo.get_by_email(norm_email):
        raise AuthError("Email already exists.")
    if norm_admission and user_repo.get_by_admission_no(norm_admission):
        raise AuthError("Admission No already exists.")
    if norm_employee and user_repo.get_by_employee_id(norm_employee):
        raise AuthError("Employee ID already exists.")

    if norm_admission and not norm_student_id:
        norm_student_id = norm_admission

    user = User(
        full_name=full_name.strip(),
        email=norm_email,
        admission_no=norm_admission,
        employee_id=norm_employee,
        date_of_birth=validated_dob,
        phone=phone.strip() if phone else None,
        password_hash=hash_password(password),
        role=normalized_role,
        branch_id=branch_id,
        class_name=class_name.strip() if class_name else None,
        section=section.strip() if section else None,
        student_id=norm_student_id,
        is_active=True,
    )
    user_repo.create(user)
    log_action(
        db,
        user_id=actor.id,
        action="USER_CREATED_BY_ADMIN",
        entity_type="user",
        entity_id=user.id,
        metadata={"role": user.role, "branch_id": user.branch_id, "login_id": user.login_id},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(user)
    return user
