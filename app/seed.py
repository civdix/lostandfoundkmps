"""Idempotent seed script for KMGS Lost & Found.

Seeds:
- 8 official KMGS branches (dynamically stored in DB; admins can add/edit/deactivate more)
- 20 item categories
- Demo accounts with obviously fake demo credentials (for testing/evaluation only)
- Sample lost & found items across branches when the database has no items
"""

from datetime import date, timedelta
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.branch import Branch
from app.models.category import Category
from app.models.item import Item, ItemStatus, ItemType, ItemVisibility
from app.models.user import User, UserRole
from app.services.matching_service import find_possible_matches

INITIAL_BRANCHES = [
    {
        "name": "Kanha Makhan Public School, Mathura",
        "short_name": "KMPS Mathura",
        "location": "Mathura",
        "address": "NH-2, Masani Link Road, Mathura, UP",
        "contact_email": "kmps.mathura@kmgs-demo.edu",
        "contact_phone": "+91-00000-00001",
    },
    {
        "name": "Kanha Makhan Public School, Vrindavan",
        "short_name": "KMPS Vrindavan",
        "location": "Vrindavan",
        "address": "Chhatikara Road, Vrindavan, Mathura, UP",
        "contact_email": "kmps.vrindavan@kmgs-demo.edu",
        "contact_phone": "+91-00000-00002",
    },
    {
        "name": "Kanha Makhan Millennium School, Mathura",
        "short_name": "KMMS Mathura",
        "location": "Mathura",
        "address": "Goverdhan Road, Mathura, UP",
        "contact_email": "kmms.mathura@kmgs-demo.edu",
        "contact_phone": "+91-00000-00003",
    },
    {
        "name": "Kanha Makhan Kids Pride, Mathura",
        "short_name": "KMKP Mathura",
        "location": "Mathura",
        "address": "Dampier Nagar, Mathura, UP",
        "contact_email": "kmkp.mathura@kmgs-demo.edu",
        "contact_phone": "+91-00000-00004",
    },
    {
        "name": "Kanha Makhan Public School, Township",
        "short_name": "KMPS Township",
        "location": "Township, Mathura",
        "address": "Mathura Refinery Township Road, Mathura, UP",
        "contact_email": "kmps.township@kmgs-demo.edu",
        "contact_phone": "+91-00000-00005",
    },
    {
        "name": "Kanha Makhan Public School, Kosikalan",
        "short_name": "KMPS Kosi",
        "location": "Kosikalan",
        "address": "GT Road, Kosikalan, Mathura, UP",
        "contact_email": "kmps.kosi@kmgs-demo.edu",
        "contact_phone": "+91-00000-00006",
    },
    {
        "name": "Kanha Makhan Public School, Jaigurudev",
        "short_name": "KMPS Jaigurudev",
        "location": "Jaigurudev, Mathura",
        "address": "Near Jaigurudev Ashram, NH-19, Mathura, UP",
        "contact_email": "kmps.jaigurudev@kmgs-demo.edu",
        "contact_phone": "+91-00000-00007",
    },
    {
        "name": "Kanha Makhan Millennium School, Vrindavan",
        "short_name": "KMMS Vrindavan",
        "location": "Vrindavan",
        "address": "Sunrakh Road, Vrindavan, Mathura, UP",
        "contact_email": "kmms.vrindavan@kmgs-demo.edu",
        "contact_phone": "+91-00000-00008",
    },
]

INITIAL_CATEGORIES = [
    ("Water Bottle", "Insulated flasks, plastic bottles, sippers", False),
    ("Lunch Box", "Tiffin boxes, food containers, lunch bags", False),
    ("School Bag", "Backpacks, trolley bags, tuition bags", False),
    ("Books", "Textbooks, reference books, library books", False),
    ("Notebook", "Class notebooks, practical files, registers", False),
    ("Stationery", "Pencil boxes, geometry sets, calculators, pens", False),
    ("ID Card", "Student or staff school identity cards", True),
    ("Clothing", "Blazers, sweaters, jackets, sports uniforms, caps", False),
    ("Shoes", "School shoes, sports shoes, socks", False),
    ("Watch", "Wristwatches and smart bands", True),
    ("Spectacles", "Eyeglasses, sunglasses, spectacle cases", False),
    ("Electronics", "Power banks, USB drives, tablets, chargers", True),
    ("Mobile Phone", "Smartphones and feature phones", True),
    ("Earphones", "Wired or wireless earbuds and headphones", True),
    ("Sports Equipment", "Cricket gear, footballs, badminton rackets, skates", False),
    ("Keys", "House keys, cycle locks, locker keys", True),
    ("Wallet", "Wallets, purses, bus passes", True),
    ("Jewellery", "Bangles, rings, chains, earrings", True),
    ("Toys", "Small toys and games", False),
    ("Other", "Miscellaneous personal belongings", False),
]


def seed_database(db: Session) -> dict[str, int]:
    """Seed branches, categories, demo users, and sample items idempotently."""
    branches_by_short: dict[str, Branch] = {}
    created_branches = 0

    for b_data in INITIAL_BRANCHES:
        existing = db.scalar(select(Branch).where(Branch.name == b_data["name"]))
        if not existing:
            existing = Branch(**b_data, is_active=True)
            db.add(existing)
            db.flush()
            created_branches += 1
        branches_by_short[existing.short_name] = existing

    created_categories = 0
    for name, desc, is_sensitive in INITIAL_CATEGORIES:
        existing_cat = db.scalar(select(Category).where(Category.name == name))
        if not existing_cat:
            db.add(Category(name=name, description=desc, is_sensitive=is_sensitive, is_active=True))
            created_categories += 1
    db.flush()

    demo_users_spec = [
        {
            "full_name": "KMGS Central Super Admin",
            "email": "superadmin@kmgs-demo.edu",
            "phone": "+91-90000-00000",
            "password": "DemoPassword123!",
            "role": UserRole.SUPER_ADMIN.value,
            "branch_id": None,
            "class_name": None,
            "section": None,
            "student_id": None,
        },
        {
            "full_name": "Vrindavan Branch Admin",
            "email": "admin.vrindavan@kmgs-demo.edu",
            "phone": "+91-90000-00001",
            "password": "DemoPassword123!",
            "role": UserRole.BRANCH_ADMIN.value,
            "branch_id": branches_by_short["KMPS Vrindavan"].id,
            "class_name": None,
            "section": None,
            "student_id": None,
        },
        {
            "full_name": "Mathura Branch Admin",
            "email": "admin.mathura@kmgs-demo.edu",
            "phone": "+91-90000-00002",
            "password": "DemoPassword123!",
            "role": UserRole.BRANCH_ADMIN.value,
            "branch_id": branches_by_short["KMPS Mathura"].id,
            "class_name": None,
            "section": None,
            "student_id": None,
        },
        {
            "full_name": "Priya Verma (Teacher)",
            "email": "teacher@kmgs-demo.edu",
            "phone": "+91-90000-00003",
            "password": "DemoPassword123!",
            "role": UserRole.TEACHER.value,
            "branch_id": branches_by_short["KMPS Mathura"].id,
            "class_name": None,
            "section": None,
            "student_id": None,
            "admission_no": None,
            "employee_id": "EMP-MTR-1001",
            "date_of_birth": date(1990, 8, 24),
        },
        {
            "full_name": "Aarav Sharma",
            "email": "student@kmgs-demo.edu",
            "phone": "+91-90000-00004",
            "password": "DemoPassword123!",
            "role": UserRole.STUDENT.value,
            "branch_id": branches_by_short["KMPS Vrindavan"].id,
            "class_name": "6",
            "section": "B",
            "student_id": "KMGS-VND-0642",
            "admission_no": "KMGS-VND-0642",
            "employee_id": None,
            "date_of_birth": date(2014, 5, 12),
        },
        {
            "full_name": "Rajesh Sharma (Parent)",
            "email": "parent@kmgs-demo.edu",
            "phone": "+91-90000-00005",
            "password": "DemoPassword123!",
            "role": UserRole.PARENT.value,
            "branch_id": branches_by_short["KMPS Vrindavan"].id,
            "class_name": "6",
            "section": "B",
            "student_id": None,
        },
    ]

    users_by_email: dict[str, User] = {}
    created_users = 0
    for u_spec in demo_users_spec:
        existing_u = db.scalar(select(User).where(User.email == u_spec["email"]))
        if not existing_u:
            existing_u = User(
                full_name=u_spec["full_name"],
                email=u_spec["email"],
                phone=u_spec["phone"],
                password_hash=hash_password(u_spec["password"]),
                role=u_spec["role"],
                branch_id=u_spec["branch_id"],
                class_name=u_spec["class_name"],
                section=u_spec["section"],
                student_id=u_spec["student_id"],
                admission_no=u_spec.get("admission_no"),
                employee_id=u_spec.get("employee_id"),
                date_of_birth=u_spec.get("date_of_birth"),
                is_active=True,
            )
            db.add(existing_u)
            db.flush()
            created_users += 1
        else:
            # Backfill new auth fields on existing seeded accounts idempotently
            if u_spec.get("admission_no") and not existing_u.admission_no:
                existing_u.admission_no = u_spec["admission_no"]
            if u_spec.get("employee_id") and not existing_u.employee_id:
                existing_u.employee_id = u_spec["employee_id"]
            if u_spec.get("date_of_birth") and not existing_u.date_of_birth:
                existing_u.date_of_birth = u_spec["date_of_birth"]
            db.flush()
        users_by_email[existing_u.email] = existing_u

    created_items = 0
    existing_item_count = int(db.scalar(select(func.count(Item.id))) or 0)
    if existing_item_count == 0:
        today = date.today()
        student = users_by_email["student@kmgs-demo.edu"]
        teacher = users_by_email["teacher@kmgs-demo.edu"]
        admin_mathura = users_by_email["admin.mathura@kmgs-demo.edu"]

        sample_items = [
            Item(
                item_code="KMGS-LF-2026-000001",
                type=ItemType.FOUND.value,
                title="Blue School Bag",
                description="Navy blue backpack with geometry box and science notebook inside.",
                category="School Bag",
                brand="Skybags",
                color="Blue",
                size="Medium",
                reported_by=teacher.id,
                branch_id=branches_by_short["KMPS Mathura"].id,
                found_location="Assembly Ground",
                found_date=today - timedelta(days=1),
                approximate_time="08:45 AM",
                status=ItemStatus.PUBLISHED.value,
                visibility=ItemVisibility.PUBLIC.value,
            ),
            Item(
                item_code="KMGS-LF-2026-000002",
                type=ItemType.FOUND.value,
                title="Samsung Galaxy Smartphone with cracked blue case",
                description="Found near bus parking gate with blue silicone case and mountain wallpaper.",
                category="Mobile Phone",
                brand="Samsung",
                color="Blue",
                reported_by=admin_mathura.id,
                branch_id=branches_by_short["KMPS Township"].id,
                found_location="Bus Parking Gate 2",
                found_date=today - timedelta(days=1),
                approximate_time="02:15 PM",
                additional_details="Wallpaper is snowy mountain peak; black lock screen.",
                status=ItemStatus.PUBLISHED.value,
                visibility=ItemVisibility.RESTRICTED.value,
            ),
            Item(
                item_code="KMGS-LF-2026-000003",
                type=ItemType.FOUND.value,
                title="Black Wildcraft Water Bottle",
                description="Matte black insulated steel bottle found near basketball court.",
                category="Water Bottle",
                brand="Wildcraft",
                color="Black",
                size="1 Litre",
                reported_by=teacher.id,
                branch_id=branches_by_short["KMMS Mathura"].id,
                found_location="Basketball Court",
                found_date=today,
                approximate_time="11:30 AM",
                status=ItemStatus.PUBLISHED.value,
                visibility=ItemVisibility.PUBLIC.value,
            ),
            Item(
                item_code="KMGS-LF-2026-000004",
                type=ItemType.FOUND.value,
                title="Milton Steel Lunch Box",
                description="Silver 3-container tiffin box inside a grey cloth pouch.",
                category="Lunch Box",
                brand="Milton",
                color="Silver",
                reported_by=teacher.id,
                branch_id=branches_by_short["KMPS Vrindavan"].id,
                found_location="Canteen Area",
                found_date=today,
                approximate_time="12:15 PM",
                status=ItemStatus.PENDING_REVIEW.value,
                visibility=ItemVisibility.PUBLIC.value,
            ),
            Item(
                item_code="KMGS-LF-2026-000005",
                type=ItemType.LOST.value,
                title="Black Wildcraft Water Bottle",
                description="Black insulated bottle with small red sticker near the cap.",
                category="Water Bottle",
                brand="Wildcraft",
                color="Black",
                size="1 Litre",
                reported_by=student.id,
                branch_id=branches_by_short["KMPS Vrindavan"].id,
                lost_location="Basketball Court",
                lost_date=today,
                approximate_time="12:30 PM",
                status=ItemStatus.PUBLISHED.value,
                visibility=ItemVisibility.PUBLIC.value,
            ),
        ]
        for s_item in sample_items:
            db.add(s_item)
            created_items += 1
        db.flush()

        # Run initial SmartMatch for the seeded lost item
        for s_item in sample_items:
            if s_item.type == ItemType.LOST.value:
                find_possible_matches(db, s_item, notify=True)

    db.commit()
    return {
        "branches_created": created_branches,
        "categories_created": created_categories,
        "users_created": created_users,
        "items_created": created_items,
    }


def main() -> None:
    db = SessionLocal()
    try:
        summary = seed_database(db)
        print("KMGS Lost & Found seed completed:", summary)
    finally:
        db.close()


if __name__ == "__main__":
    main()
