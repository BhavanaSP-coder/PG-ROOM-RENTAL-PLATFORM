"""
seed.py - create the database tables and fill them with demo data.

Run from the backend folder:

    python -m app.seed            create/update tables and add demo data (skips if data exists)
    python -m app.seed --reset    delete everything and start again

Tables are created and kept up to date by migrations.init_db(), the same code
that runs when the server starts.

Demo data: the two branches, rooms and beds from the starter's sample data,
one owner account, three demo resident accounts, sample residents in the
occupied beds (these cannot sign in), rent, payments, a booking request,
announcements and a help request.

Demo passwords come from DEMO_OWNER_PASSWORD and DEMO_RESIDENT_PASSWORD in
backend/.env. If they are not set, random ones are made and printed once.
"""
import argparse
import os
import random
import secrets
import sys
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine
from .migrations import init_db
from .models import (
    Announcement,
    Bed,
    Booking,
    Branch,
    BranchAmenity,
    Payment,
    RentCharge,
    Room,
    RoomType,
    Stay,
    SupportReply,
    SupportRequest,
    User,
)
from .security import DISABLED_PASSWORD, hash_password
from .services.payments import create_rent_charge

OWNER_EMAIL = "owner@sgl.example"
OCCUPANT_NAMES = [
    "Ananya Rao", "Kavya Nair", "Neha Shetty", "Pooja Reddy", "Sneha Joshi",
    "Divya Kumar", "Riya Hegde", "Isha Desai", "Nisha Patil", "Tanvi Shah",
    "Aditi Bhat", "Anjali Pillai", "Swathi Rao", "Sahana Gowda", "Priyanka Das",
    "Shreya Kulkarni", "Aparna Menon", "Lakshmi Nair", "Keerthi Reddy", "Bhavya Iyer",
    "Harini Shetty", "Manya Rao", "Vaishnavi Joshi", "Nandini Hegde", "Shruti Patil",
    "Deepa Bhat", "Roshni Shah", "Tejaswini Das", "Sravya Kumar", "Charitha Gowda",
    "Amrutha Pillai", "Mahima Desai", "Akshara Reddy", "Sushmitha Nair", "Archana Iyer",
    "Samhita Rao", "Sangeetha Bhat", "Anu Menon", "Lavanya Shetty", "Monisha Das",
    "Siri Gowda", "Preethi Shah", "Rekha Kumar", "Shalini Patil", "Manasa Reddy",
    "Sowmya Nair", "Chaitra Joshi", "Vani Hegde", "Bhumika Rao", "Anusha Pillai",
]

DEMO_RESIDENTS = [
    # email, name, (branch number, room, bed) or None for someone who has not moved in yet
    ("resident1@sgl.example", "Asha Kulkarni", (1, "104", "Bed A")),
    ("resident2@sgl.example", "Ravi Menon", (2, "102", "Bed A")),
    ("resident3@sgl.example", "Meera Iyer (no room yet)", None),
]

# Same content as frontend/assets/js/sample-data.js. "o" = occupied, "v" = vacant, "m" = maintenance.
BRANCHES = [
    {
        "number": 1,
        "name": "Branch 1",
        "summary": "The larger branch offers three meals daily, with vegetarian meals every day and non-veg on Wednesdays and Sundays.",
        "address": "368, 4th Main Rd, B Block, AECS Layout, Brookefield, Bengaluru, Karnataka 560037",
        "meals": "All three meals daily; veg every day, non-veg on Wednesdays and Sundays",
        "room_types": [
            ("double", "Double sharing", 2, 10500, 10500, False),
            ("triple", "Triple sharing", 3, 7500, 7500, False),
            ("four", "Four sharing", 4, 6500, 6500, False),
        ],
        "amenities": [
            "Wi-Fi in every room", "Three meals a day", "Shared washing machine", "Refrigerator",
            "Self-cooking facilities", "Hot water", "Power backup", "CCTV at entrances", "Room cleaning twice a week",
        ],
        "facilities": ["Lift", "Balcony in every room", "Biometric entry", "Terrace with seating", "Study room"],
        "house_rules": [
            "No curfew", "Visitors only in the lobby, 9 am to 7 pm",
            "No smoking or alcohol on the premises", "One month's notice before moving out",
        ],
        "rooms": [
            ("101", 1, "four", "ovvv"), ("102", 1, "four", "vvvv"), ("103", 1, "double", "oo"),
            ("104", 1, "double", "ov"), ("105", 1, "double", "oo"), ("106", 1, "triple", "ooo"),
            ("107", 1, "triple", "mmm"), ("108", 1, "triple", "ovo"), ("109", 1, "double", "oo"),
            ("110", 1, "double", "vo"), ("201", 2, "four", "ovvv"), ("202", 2, "four", "ovvv"),
            ("203", 2, "double", "oo"), ("204", 2, "double", "oo"), ("205", 2, "double", "ov"),
            ("206", 2, "triple", "ooo"), ("207", 2, "triple", "oov"), ("208", 2, "triple", "ooo"),
            ("209", 2, "double", "oo"),
        ],
    },
    {
        "number": 2,
        "name": "Branch 2",
        "summary": "A comfortable branch with three meals daily, four-sharing and a gym.",
        "address": "364, 4th Main Rd, B Block, AECS Layout, Brookefield, Bengaluru, Karnataka 560037",
        "meals": "All three meals daily; veg every day, non-veg on Wednesdays and Sundays",
        "room_types": [
            ("double", "Double sharing", 2, 10500, 10500, False),
            ("triple", "Triple sharing", 3, 7500, 7500, False),
            ("four", "Four sharing", 4, 6500, 6500, False),
        ],
        "amenities": [
            "Wi-Fi in every room", "Three meals a day", "Shared washing machine", "Refrigerator",
            "Self-cooking facilities", "RO drinking water", "Power backup", "CCTV at entrances",
        ],
        "facilities": ["No lift · stairs access", "One balcony room per floor", "Biometric entry", "Terrace with seating", "Small gym", "Shared kitchenette"],
        "house_rules": [
            "No curfew", "Visitors only in the lobby, 9 am to 7 pm",
            "No smoking or alcohol on the premises", "One month's notice before moving out",
        ],
        "rooms": [
            ("101", 1, "double", "oo"), ("102", 1, "double", "ov"), ("103", 1, "double", "oo"),
            ("104", 1, "double", "oo"), ("105", 1, "double", "oo"), ("106", 1, "double", "mm"),
            ("107", 1, "four", "ooov"), ("201", 2, "double", "oo"), ("202", 2, "double", "oo"),
            ("203", 2, "double", "vo"), ("204", 2, "double", "oo"), ("205", 2, "double", "oo"),
            ("206", 2, "double", "ov"), ("207", 2, "triple", "ooo"),
        ],
    },
]


def _month(day: date, offset: int) -> str:
    index = day.year * 12 + (day.month - 1) + offset
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _pay(db: Session, charge: RentCharge, provider: str, when: datetime, failed_first: bool = False) -> None:
    if failed_first:
        db.add(Payment(
            user_id=charge.user_id, rent_charge_id=charge.id, amount=charge.amount, status="failed",
            provider="mock", provider_order_id=f"mock_order_{secrets.token_hex(8)}",
            failure_reason="The (mock) payment provider declined the payment.",
            created_at=when - timedelta(hours=2), verified_at=when - timedelta(hours=2),
        ))
    db.add(Payment(
        user_id=charge.user_id, rent_charge_id=charge.id, amount=charge.amount, status="success",
        provider=provider, provider_order_id=f"{provider}_order_{secrets.token_hex(8)}",
        provider_payment_id=f"{provider}_pay_{secrets.token_hex(8)}", created_at=when, verified_at=when,
    ))
    charge.paid_at = when


def seed(db: Session, owner_password: str, resident_password: str, today: date | None = None) -> None:
    today = today or date.today()
    rng = random.Random(42)
    now = datetime.now(timezone.utc)

    owner = User(name="SGL Owner", email=OWNER_EMAIL, phone="", password_hash=hash_password(owner_password), role="owner")
    db.add(owner)
    resident_hash = hash_password(resident_password)
    demo_users = {}
    for email, name, place in DEMO_RESIDENTS:
        user = User(name=name, email=email, password_hash=resident_hash, role="resident")
        db.add(user)
        demo_users[place] = user

    # Branches, room types, rooms and beds
    beds_to_fill: list[tuple[Bed, RoomType, int, str]] = []
    for spec in BRANCHES:
        branch = Branch(
            number=spec["number"], name=spec["name"], summary=spec["summary"], address=spec["address"],
            meals=spec["meals"], facilities=spec["facilities"], house_rules=spec["house_rules"],
        )
        branch.amenities = [BranchAmenity(name=a) for a in spec["amenities"]]
        db.add(branch)
        types = {}
        for key, label, per_room, rent, deposit, ac in spec["room_types"]:
            types[key] = RoomType(branch=branch, key=key, label=label, beds_per_room=per_room,
                                  monthly_rent=rent, deposit=deposit, has_ac=ac)
            db.add(types[key])
        for number, floor, type_key, beds in spec["rooms"]:
            room = Room(branch=branch, room_type=types[type_key], number=number, floor=floor,
                        under_maintenance="m" in beds)
            db.add(room)
            for i, code in enumerate(beds):
                bed = Bed(room=room, label="Bed " + chr(ord("A") + i))
                db.add(bed)
                if code == "o":
                    beds_to_fill.append((bed, types[type_key], spec["number"], number))
    db.flush()

    # Residents in the occupied beds: the demo residents where planned, sample residents elsewhere
    sample_count = 0
    stays: list[tuple[Stay, bool]] = []
    for bed, room_type, branch_number, room_number in beds_to_fill:
        user = demo_users.get((branch_number, room_number, bed.label))
        is_demo = user is not None
        if user is None:
            sample_count += 1
            name = OCCUPANT_NAMES[(sample_count - 1) % len(OCCUPANT_NAMES)]
            email_name = name.lower().replace(" ", ".")
            user = User(name=name, email=f"{email_name}@sgl.example",
                        password_hash=DISABLED_PASSWORD, role="resident")
            db.add(user)
            db.flush()
        start = today - timedelta(days=rng.randint(45, 400))
        stay = Stay(user_id=user.id, bed_id=bed.id, start_date=start, monthly_rent=room_type.monthly_rent)
        db.add(stay)
        stays.append((stay, is_demo))
    db.flush()

    # Rent for last month (all paid) and this month (most sample residents paid, demo residents not yet)
    last_month, this_month = _month(today, -1), _month(today, 0)
    for stay, is_demo in stays:
        previous = create_rent_charge(db, stay, last_month)
        _pay(db, previous, "mock" if is_demo else "cash", now - timedelta(days=30), failed_first=is_demo)
        current = create_rent_charge(db, stay, this_month)
        if not is_demo and rng.random() < 0.6:
            _pay(db, current, "cash", now - timedelta(days=rng.randint(0, 3)))

    # A former resident's finished stay, so occupancy history is not empty
    former = User(name="Madhuri Rao", email="madhuri.rao@sgl.example",
                  password_hash=DISABLED_PASSWORD, role="resident")
    db.add(former)
    db.flush()
    branch1_room102 = db.scalar(select(Bed).join(Bed.room).join(Room.branch)
                                .where(Branch.number == 1, Room.number == "102"))
    db.add(Stay(user_id=former.id, bed_id=branch1_room102.id, start_date=today - timedelta(days=300),
                end_date=today - timedelta(days=60), monthly_rent=11500))

    # A booking request waiting for the owner
    applicant = User(name="Nandita Shetty", email="nandita.shetty@sgl.example",
                     password_hash=DISABLED_PASSWORD, role="resident")
    db.add(applicant)
    db.flush()
    db.add(Booking(user_id=applicant.id, branch_id=branch1_room102.room.branch_id,
                   room_type_id=branch1_room102.room.room_type_id, bed_id=branch1_room102.id,
                   move_in=today + timedelta(days=14), note="Starting a new job nearby.", status="requested"))

    # Announcements
    branch1, branch2 = db.scalars(select(Branch).order_by(Branch.number)).all()
    db.add_all([
        Announcement(title="Water tank cleaning on Sunday",
                     body="Water will be off from 10 am to 1 pm this Sunday at both branches.",
                     branch_id=None, created_by=owner.id, created_at=now - timedelta(days=2)),
        Announcement(title="New washing machine", body="A second washing machine is now on the terrace.",
                     branch_id=branch1.id, created_by=owner.id, created_at=now - timedelta(days=5)),
        Announcement(title="Gym timings", body="The gym is open from 6 am to 10 pm.",
                     branch_id=branch2.id, created_by=owner.id, created_at=now - timedelta(days=7)),
    ])

    # A help request with a reply
    asha = demo_users[(1, "104", "Bed A")]
    request = SupportRequest(user_id=asha.id, branch_id=branch1.id, topic="Wi-Fi is slow in room 104",
                             message="The Wi-Fi drops every evening after 9 pm.", status="in_progress",
                             created_at=now - timedelta(days=1), updated_at=now - timedelta(hours=20))
    request.replies = [SupportReply(author_id=owner.id, message="Thanks. The technician is coming tomorrow morning.",
                                    created_at=now - timedelta(hours=20))]
    db.add(request)
    db.commit()


def _password(var: str) -> tuple[str, bool]:
    value = os.getenv(var, "")
    if value and not value.startswith("replace-with"):
        if len(value) < 8:
            sys.exit(f"{var} must be at least 8 characters.")
        return value, False
    return secrets.token_urlsafe(9), True


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the SGL database and demo data.")
    parser.add_argument("--reset", action="store_true", help="delete all data and start again")
    args = parser.parse_args()

    if args.reset:
        Base.metadata.drop_all(engine)
    init_db(engine)

    with SessionLocal() as db:
        if db.scalar(select(Branch)) is not None:
            print("The database already has data. Nothing was changed. Use --reset to start again.")
            return
        owner_password, owner_generated = _password("DEMO_OWNER_PASSWORD")
        resident_password, resident_generated = _password("DEMO_RESIDENT_PASSWORD")
        seed(db, owner_password, resident_password)

    print(f"Database ready: {engine.url.render_as_string(hide_password=True)}")
    print("Demo accounts:")
    print(f"  owner      {OWNER_EMAIL}")
    for email, name, _place in DEMO_RESIDENTS:
        print(f"  resident   {email}   ({name})")
    if owner_generated or resident_generated:
        print("\nDEMO_OWNER_PASSWORD / DEMO_RESIDENT_PASSWORD were not set in backend/.env,")
        print("so these random passwords were made. They are shown only now:")
        if owner_generated:
            print(f"  owner password:     {owner_password}")
        if resident_generated:
            print(f"  resident password:  {resident_password}")
    else:
        print("Passwords: the DEMO_OWNER_PASSWORD and DEMO_RESIDENT_PASSWORD values in backend/.env.")


if __name__ == "__main__":
    main()
