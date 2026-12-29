import io
from PIL import Image
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.claim import Claim, ClaimStatus
from app.models.item import Item, ItemStatus, ItemType
from app.models.match import Match
from app.models.notification import Notification
from app.models.user import User, UserRole
from tests.conftest import extract_csrf, login_client


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (24, 24), color=(20, 40, 80))
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_health_and_home(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    assert "KMGS Lost &amp; Found" in home.text
    assert "KMPS Mathura" in home.text


def test_registration_blocks_admin_roles(client):
    reg_page = client.get("/register")
    csrf = extract_csrf(reg_page.text)

    res = client.post(
        "/register",
        data={
            "full_name": "Attempted Admin",
            "date_of_birth": "2000-01-01",
            "email": "attacker@kmgs-demo.edu",
            "password": "Password123!",
            "role": "SUPER_ADMIN",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert res.status_code == 400
    assert "Self-registration is restricted" in res.text


def test_student_admission_no_and_teacher_employee_id_auth(client, db_session):
    branch = db_session.scalar(select(Branch).where(Branch.short_name == "KMPS Mathura"))
    assert branch is not None

    # Student registers using Admission No + Name + Password + DOB (no email required)
    reg_page = client.get("/register")
    csrf = extract_csrf(reg_page.text)
    stu_reg = client.post(
        "/register",
        data={
            "role": "STUDENT",
            "branch_id": str(branch.id),
            "admission_no": "adm-2026-099",
            "full_name": "Riya Singh",
            "date_of_birth": "2013-07-15",
            "password": "Password123!",
            "class_name": "7",
            "section": "A",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert stu_reg.status_code == 303

    stu_user = db_session.scalar(select(User).where(User.admission_no == "ADM-2026-099"))
    assert stu_user is not None
    assert stu_user.email is None
    assert stu_user.date_of_birth.isoformat() == "2013-07-15"

    # Logout and sign back in with lowercase admission no (case-insensitive)
    dash = client.get("/dashboard")
    assert "ADM-2026-099" in dash.text
    client.post("/logout", data={"csrf_token": extract_csrf(dash.text)}, follow_redirects=False)

    login_page = client.get("/login")
    stu_login = client.post(
        "/login",
        data={
            "identifier": "adm-2026-099",
            "password": "Password123!",
            "csrf_token": extract_csrf(login_page.text),
        },
        follow_redirects=False,
    )
    assert stu_login.status_code == 303
    dash2 = client.get("/dashboard")
    assert dash2.status_code == 200
    assert "Riya Singh" in dash2.text

    # Logout and register a Teacher using Employee ID + Name + Password + DOB (no email)
    client.post("/logout", data={"csrf_token": extract_csrf(dash2.text)}, follow_redirects=False)
    reg_page2 = client.get("/register")
    t_reg = client.post(
        "/register",
        data={
            "role": "TEACHER",
            "branch_id": str(branch.id),
            "employee_id": "emp-2026-777",
            "full_name": "Ankit Tiwari",
            "date_of_birth": "1988-11-02",
            "password": "Password123!",
            "csrf_token": extract_csrf(reg_page2.text),
        },
        follow_redirects=False,
    )
    assert t_reg.status_code == 303

    t_user = db_session.scalar(select(User).where(User.employee_id == "EMP-2026-777"))
    assert t_user is not None
    assert t_user.email is None
    assert t_user.date_of_birth.isoformat() == "1988-11-02"

    # Logout and sign back in with Employee ID
    tdash = client.get("/dashboard")
    assert "EMP-2026-777" in tdash.text
    client.post("/logout", data={"csrf_token": extract_csrf(tdash.text)}, follow_redirects=False)

    login_page2 = client.get("/login")
    t_login = client.post(
        "/login",
        data={
            "identifier": "EMP-2026-777",
            "password": "Password123!",
            "csrf_token": extract_csrf(login_page2.text),
        },
        follow_redirects=False,
    )
    assert t_login.status_code == 303
    tdash2 = client.get("/dashboard")
    assert "Ankit Tiwari" in tdash2.text

    # Missing Admission No for student should fail with 400
    client.post("/logout", data={"csrf_token": extract_csrf(tdash2.text)}, follow_redirects=False)
    reg_page3 = client.get("/register")
    bad_stu = client.post(
        "/register",
        data={
            "role": "STUDENT",
            "branch_id": str(branch.id),
            "full_name": "No Adm Student",
            "date_of_birth": "2014-01-01",
            "password": "Password123!",
            "csrf_token": extract_csrf(reg_page3.text),
        },
        follow_redirects=False,
    )
    assert bad_stu.status_code == 400
    assert "Admission No is required" in bad_stu.text


def test_unauthorized_users_cannot_access_admin(client):
    # Anonymous redirected to login
    anon = client.get("/admin", follow_redirects=False)
    assert anon.status_code == 303
    assert "/login" in anon.headers["location"]

    # Student receives 403
    login_client(client, "student@kmgs-demo.edu")
    stu_admin = client.get("/admin")
    assert stu_admin.status_code == 403

    stu_api = client.get("/api/v1/admin/analytics")
    assert stu_api.status_code == 403


def test_branch_admin_isolation_and_super_admin_branch_management(client, db_session):
    vrindavan = db_session.scalar(select(Branch).where(Branch.short_name == "KMPS Vrindavan"))
    mathura = db_session.scalar(select(Branch).where(Branch.short_name == "KMPS Mathura"))
    assert vrindavan and mathura

    # Seeded pending item in Vrindavan: Mathura Branch Admin must NOT be able to approve it
    pending_vrindavan = db_session.scalar(
        select(Item).where(Item.branch_id == vrindavan.id, Item.status == ItemStatus.PENDING_REVIEW.value)
    )
    assert pending_vrindavan is not None

    login_client(client, "admin.mathura@kmgs-demo.edu")
    page = client.get("/admin/items")
    csrf = extract_csrf(page.text)
    cross_approve = client.post(
        f"/admin/items/{pending_vrindavan.id}/approve",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert cross_approve.status_code == 303
    assert "error=" in cross_approve.headers["location"]

    db_session.refresh(pending_vrindavan)
    assert pending_vrindavan.status == ItemStatus.PENDING_REVIEW.value

    # Super Admin creates a dynamic 9th branch and toggles it
    login_client(client, "superadmin@kmgs-demo.edu")
    branches_page = client.get("/admin/branches")
    assert branches_page.status_code == 200
    csrf_super = extract_csrf(branches_page.text)

    create_res = client.post(
        "/admin/branches/create",
        data={
            "name": "Kanha Makhan Public School, Chhata",
            "short_name": "KMPS Chhata",
            "location": "Chhata",
            "csrf_token": csrf_super,
        },
        follow_redirects=False,
    )
    assert create_res.status_code == 303
    new_branch = db_session.scalar(select(Branch).where(Branch.short_name == "KMPS Chhata"))
    assert new_branch is not None and new_branch.is_active is True

    toggle_res = client.post(
        f"/admin/branches/{new_branch.id}/toggle",
        data={"csrf_token": csrf_super},
        follow_redirects=False,
    )
    assert toggle_res.status_code == 303
    db_session.refresh(new_branch)
    assert new_branch.is_active is False


def test_privacy_redacts_sensitive_items_publicly(client):
    search_res = client.get("/items?q=Smartphone")
    assert search_res.status_code == 200
    assert "Smartphone" in search_res.text
    # Sensitive model/case details must NOT leak publicly
    assert "Samsung Galaxy" not in search_res.text
    assert "mountain wallpaper" not in search_res.text


def test_malicious_upload_rejected(client):
    login_client(client, "student@kmgs-demo.edu")
    page = client.get("/items/report/lost")
    csrf = extract_csrf(page.text)

    res = client.post(
        "/items/report/lost",
        data={
            "title": "Test Notebook",
            "category": "Notebook",
            "description": "Blue spiral notebook",
            "branch_id": "1",
            "csrf_token": csrf,
        },
        files={"photo": ("payload.exe", b"MZ-not-an-image", "application/octet-stream")},
    )
    assert res.status_code == 400
    assert "Invalid image format" in res.text


def test_full_end_to_end_acceptance_workflow(client, db_session):
    """Verify the complete Master Prompt Final Acceptance Test."""
    vrindavan = db_session.scalar(select(Branch).where(Branch.short_name == "KMPS Vrindavan"))
    mathura = db_session.scalar(select(Branch).where(Branch.short_name == "KMPS Mathura"))
    assert vrindavan and mathura

    # 1. Student registers and logs in
    reg_page = client.get("/register")
    csrf_reg = extract_csrf(reg_page.text)
    reg_res = client.post(
        "/register",
        data={
            "full_name": "Meera Gupta",
            "admission_no": "KMGS-VND-1008",
            "date_of_birth": "2012-03-20",
            "email": "meera.student@kmgs-demo.edu",
            "phone": "+91-98888-00001",
            "password": "StudentPass123!",
            "role": "STUDENT",
            "branch_id": str(vrindavan.id),
            "class_name": "8",
            "section": "A",
            "csrf_token": csrf_reg,
        },
        follow_redirects=False,
    )
    assert reg_res.status_code == 303
    meera = db_session.scalar(select(User).where(User.email == "meera.student@kmgs-demo.edu"))
    assert meera is not None and meera.role == UserRole.STUDENT.value

    # 2. Student reports a lost black water bottle at KMPS Vrindavan
    lost_page = client.get("/items/report/lost")
    csrf_lost = extract_csrf(lost_page.text)
    lost_res = client.post(
        "/items/report/lost",
        data={
            "title": "Black Cello Water Bottle",
            "category": "Water Bottle",
            "color": "Black",
            "brand": "Cello",
            "branch_id": str(vrindavan.id),
            "lost_location": "Library Corridor",
            "description": "Black Cello insulated flask with yellow star sticker",
            "csrf_token": csrf_lost,
        },
        follow_redirects=False,
    )
    assert lost_res.status_code == 303
    lost_item = db_session.scalar(
        select(Item).where(Item.reported_by == meera.id, Item.type == ItemType.LOST.value)
    )
    assert lost_item is not None

    # 3. Another user (teacher at Mathura) reports a black Cello bottle as FOUND in Mathura
    login_client(client, "teacher@kmgs-demo.edu")
    found_page = client.get("/items/report/found")
    csrf_found = extract_csrf(found_page.text)
    found_res = client.post(
        "/items/report/found",
        data={
            "title": "Black Cello Water Bottle",
            "category": "Water Bottle",
            "color": "Black",
            "brand": "Cello",
            "branch_id": str(mathura.id),
            "found_location": "Library Hall",
            "description": "Black Cello water bottle with sticker",
            "csrf_token": csrf_found,
        },
        files={"photo": ("bottle.png", _make_png_bytes(), "image/png")},
        follow_redirects=False,
    )
    assert found_res.status_code == 303
    found_item = db_session.scalar(
        select(Item).where(Item.title == "Black Cello Water Bottle", Item.type == ItemType.FOUND.value)
    )
    assert found_item is not None
    assert found_item.status == ItemStatus.PENDING_REVIEW.value
    assert found_item.image_path is not None

    # Before approval, found item must NOT appear in public search
    pre_search = client.get("/items?q=Cello")
    assert found_item.item_code not in pre_search.text

    # 4. Mathura Branch Admin approves the pending found report
    login_client(client, "admin.mathura@kmgs-demo.edu")
    admin_items = client.get("/admin/items?status=PENDING_REVIEW")
    assert found_item.item_code in admin_items.text
    csrf_admin = extract_csrf(admin_items.text)

    approve_res = client.post(
        f"/admin/items/{found_item.id}/approve",
        data={"csrf_token": csrf_admin},
        follow_redirects=False,
    )
    assert approve_res.status_code == 303
    db_session.refresh(found_item)
    assert found_item.status == ItemStatus.PUBLISHED.value

    # 5. Cross-branch search now finds the item
    post_search = client.get("/items?q=Cello")
    assert found_item.item_code in post_search.text

    # 6. SmartMatch created a match and notified Meera across branches!
    match_record = db_session.scalar(
        select(Match).where(Match.lost_item_id == lost_item.id, Match.found_item_id == found_item.id)
    )
    assert match_record is not None and match_record.score >= 70

    notif = db_session.scalar(
        select(Notification).where(
            Notification.user_id == meera.id,
            Notification.related_item_id == found_item.id,
        )
    )
    assert notif is not None

    # 7. Meera logs in, sees notification & match, and submits a claim
    login_client(client, "meera.student@kmgs-demo.edu", "StudentPass123!")
    dash = client.get("/dashboard")
    assert "Possible Match" in dash.text

    claim_page = client.get(f"/items/{found_item.id}/claim")
    assert claim_page.status_code == 200
    csrf_claim = extract_csrf(claim_page.text)
    claim_res = client.post(
        f"/items/{found_item.id}/claim",
        data={
            "claim_reason": "I lost my black Cello bottle on the same day.",
            "verification_answer": "It has a yellow star sticker near the base.",
            "lost_when": "Today afternoon",
            "csrf_token": csrf_claim,
        },
        follow_redirects=False,
    )
    assert claim_res.status_code == 303
    claim = db_session.scalar(select(Claim).where(Claim.item_id == found_item.id, Claim.claimant_id == meera.id))
    assert claim is not None and claim.status == ClaimStatus.PENDING.value

    # 8. Mathura Branch Admin reviews and approves claim -> READY_FOR_COLLECTION
    login_client(client, "admin.mathura@kmgs-demo.edu")
    claim_detail = client.get(f"/claims/{claim.id}")
    assert claim_detail.status_code == 200
    csrf_review = extract_csrf(claim_detail.text)
    rev_res = client.post(
        f"/admin/claims/{claim.id}/review",
        data={"action": "APPROVE", "review_notes": "Verified yellow star sticker.", "csrf_token": csrf_review},
        follow_redirects=False,
    )
    assert rev_res.status_code == 303
    db_session.refresh(claim)
    db_session.refresh(found_item)
    assert claim.status == ClaimStatus.APPROVED.value
    assert found_item.status == ItemStatus.READY_FOR_COLLECTION.value

    # 9. Admin records physical handover -> RETURNED
    item_detail = client.get(f"/items/{found_item.item_code}")
    csrf_handover = extract_csrf(item_detail.text)
    handover_res = client.post(
        f"/admin/items/{found_item.id}/handover",
        data={
            "returned_to": "Meera Gupta (Class 8-A)",
            "handover_notes": "Collected with school ID verification.",
            "csrf_token": csrf_handover,
        },
        follow_redirects=False,
    )
    assert handover_res.status_code == 303
    db_session.refresh(found_item)
    assert found_item.status == ItemStatus.RETURNED.value
    assert found_item.returned_to == "Meera Gupta (Class 8-A)"

    # 10. Audit log recorded the entire process & QR endpoint returns PNG
    actions = {
        row.action
        for row in db_session.scalars(select(AuditLog)).all()
    }
    assert {"LOST_ITEM_CREATED", "FOUND_ITEM_CREATED", "FOUND_ITEM_APPROVED", "CLAIM_SUBMITTED", "CLAIM_APPROVED", "ITEM_RETURNED"}.issubset(actions)

    qr_res = client.get(f"/items/{found_item.item_code}/qr")
    assert qr_res.status_code == 200
    assert qr_res.headers["content-type"] == "image/png"
    assert qr_res.content[:4] == b"\x89PNG"

    # 11. Analytics reflects returned item
    analytics_res = client.get("/admin/analytics")
    assert analytics_res.status_code == 200
    assert "Return Rate" in analytics_res.text
