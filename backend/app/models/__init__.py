"""
models - database tables (SQLAlchemy). See ../../docs/data-model.md.

    branches, branch_amenities, room_types, rooms, beds,
    users, user_sessions, bookings, stays, rent_charges, payments,
    announcements, support_requests, support_replies, schema_version

A bed's status (free, occupied, under maintenance) is NOT stored. It is worked
out from rooms, bookings and stays in services/availability.py, so it can never
disagree with them.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    DDL,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


ROLES = ("owner", "resident")
BOOKING_STATUSES = ("requested", "approved", "rejected", "cancelled", "moved_in", "completed")
PAYMENT_STATUSES = ("pending", "success", "failed")
SUPPORT_STATUSES = ("open", "in_progress", "resolved")
OPEN_BOOKING_CONDITION = "status IN ('requested', 'approved')"


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)  # 1 or 2
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(300), default="")
    summary: Mapped[str] = mapped_column(String(500), default="")
    meals: Mapped[str] = mapped_column(String(300), default="")
    facilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    house_rules: Mapped[list[str]] = mapped_column(JSON, default=list)

    amenities: Mapped[list["BranchAmenity"]] = relationship(
        back_populates="branch", cascade="all, delete-orphan", order_by="BranchAmenity.id"
    )
    room_types: Mapped[list["RoomType"]] = relationship(back_populates="branch", order_by="RoomType.id")
    rooms: Mapped[list["Room"]] = relationship(back_populates="branch", order_by="Room.id")

    __table_args__ = (CheckConstraint("number IN (1, 2)", name="ck_branch_number"),)


class BranchAmenity(Base):
    __tablename__ = "branch_amenities"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))

    branch: Mapped[Branch] = relationship(back_populates="amenities")


class FoodMenuDay(Base):
    __tablename__ = "food_menu_days"

    id: Mapped[int] = mapped_column(primary_key=True)
    day_index: Mapped[int] = mapped_column(Integer, unique=True)  # Monday = 0, Sunday = 6
    day_name: Mapped[str] = mapped_column(String(12))
    breakfast: Mapped[str] = mapped_column(String(300))
    lunch: Mapped[str] = mapped_column(String(300))
    dinner: Mapped[str] = mapped_column(String(300))
    has_non_veg: Mapped[bool] = mapped_column(default=False)

    __table_args__ = (CheckConstraint("day_index >= 0 AND day_index <= 6", name="ck_food_menu_day_index"),)


class BranchFoodMenuDay(Base):
    __tablename__ = "branch_food_menu_days"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    day_index: Mapped[int] = mapped_column(Integer)
    day_name: Mapped[str] = mapped_column(String(12))
    breakfast: Mapped[str] = mapped_column(String(300))
    lunch: Mapped[str] = mapped_column(String(300))
    dinner: Mapped[str] = mapped_column(String(300))
    has_non_veg: Mapped[bool] = mapped_column(default=False)
    branch: Mapped[Branch] = relationship()

    __table_args__ = (
        UniqueConstraint("branch_id", "day_index", name="uq_branch_menu_day"),
        CheckConstraint("day_index >= 0 AND day_index <= 6", name="ck_branch_menu_day_index"),
    )


class MaintenanceRequest(Base):
    __tablename__ = "maintenance_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    topic: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    photo_data: Mapped[str | None] = mapped_column(Text)
    photo_media_type: Mapped[str] = mapped_column(String(40), default="")
    photo_path: Mapped[str | None] = mapped_column(String(300))
    assigned_to: Mapped[str] = mapped_column(String(120), default="")
    priority: Mapped[str] = mapped_column(String(12), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped["User"] = relationship()
    branch: Mapped[Branch] = relationship()
    __table_args__ = (
        CheckConstraint("priority IN ('low','normal','high')", name="ck_maintenance_priority"),
        CheckConstraint("status IN ('open','in_progress','resolved')", name="ck_maintenance_status"),
    )


class ResidentRequest(Base):
    __tablename__ = "resident_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    category: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="requested")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped["User"] = relationship()
    branch: Mapped[Branch] = relationship()
    __table_args__ = (
        CheckConstraint("category IN ('leave','room_change','move_out')", name="ck_resident_request_category"),
        CheckConstraint("status IN ('requested','approved','rejected','completed')", name="ck_resident_request_status"),
        CheckConstraint("end_date IS NULL OR start_date IS NULL OR end_date >= start_date", name="ck_resident_request_dates"),
    )


class VisitorLog(Base):
    __tablename__ = "visitor_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    visitor_name: Mapped[str] = mapped_column(String(100))
    visitor_phone: Mapped[str] = mapped_column(String(20), default="")
    purpose: Mapped[str] = mapped_column(String(300), default="")
    expected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped["User"] = relationship()
    branch: Mapped[Branch] = relationship()


class MealFeedback(Base):
    __tablename__ = "meal_feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    meal_date: Mapped[date] = mapped_column(Date)
    meal_type: Mapped[str] = mapped_column(String(12))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped["User"] = relationship()
    branch: Mapped[Branch] = relationship()
    __table_args__ = (
        CheckConstraint("meal_type IN ('breakfast','lunch','dinner')", name="ck_meal_feedback_type"),
        CheckConstraint("rating >= 1 AND rating <= 5", name="ck_meal_feedback_rating"),
    )


class ResidentFoodProfile(Base):
    __tablename__ = "resident_food_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    dietary_preference: Mapped[str] = mapped_column(String(20), default="vegetarian")
    allergies: Mapped[str] = mapped_column(String(1000), default="")
    meal_opt_in: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped["User"] = relationship()
    branch: Mapped[Branch] = relationship()
    __table_args__ = (CheckConstraint("dietary_preference IN ('vegetarian','eggetarian','non_vegetarian')", name="ck_food_profile_preference"),)


class MealServiceLog(Base):
    __tablename__ = "meal_service_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    meal_date: Mapped[date] = mapped_column(Date)
    meal_type: Mapped[str] = mapped_column(String(12))
    servings_prepared: Mapped[int] = mapped_column(Integer)
    servings_leftover: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(String(500), default="")
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    branch: Mapped[Branch] = relationship()
    __table_args__ = (
        CheckConstraint("meal_type IN ('breakfast','lunch','dinner')", name="ck_meal_log_type"),
        CheckConstraint("servings_prepared >= 0 AND servings_leftover >= 0 AND servings_leftover <= servings_prepared", name="ck_meal_log_servings"),
    )


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), index=True)
    category: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    amount: Mapped[int] = mapped_column(Integer)
    spent_on: Mapped[date] = mapped_column(Date)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    branch: Mapped[Branch | None] = relationship()
    creator: Mapped["User"] = relationship()
    __table_args__ = (CheckConstraint("amount > 0", name="ck_expense_amount"),)


class MoveInChecklist(Base):
    __tablename__ = "move_in_checklists"

    id: Mapped[int] = mapped_column(primary_key=True)
    stay_id: Mapped[int] = mapped_column(ForeignKey("stays.id", ondelete="CASCADE"), unique=True, index=True)
    documents_verified: Mapped[bool] = mapped_column(default=False)
    deposit_received: Mapped[bool] = mapped_column(default=False)
    keys_handed_over: Mapped[bool] = mapped_column(default=False)
    room_inspected: Mapped[bool] = mapped_column(default=False)
    notes: Mapped[str] = mapped_column(String(1000), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    stay: Mapped["Stay"] = relationship()


class ResidentNotification(Base):
    __tablename__ = "resident_notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    dedupe_key: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped["User"] = relationship()
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_notification_dedupe"),)


class OutboundDelivery(Base):
    """Durable email/SMS outbox for asynchronous delivery and retries."""

    __tablename__ = "outbound_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    notification_id: Mapped[int | None] = mapped_column(ForeignKey("resident_notifications.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(10))
    recipient: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(180), default="")
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str] = mapped_column(String(500), default="")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    notification: Mapped[ResidentNotification | None] = relationship()

    __table_args__ = (UniqueConstraint("notification_id", "channel", name="uq_delivery_channel"),)


class RoomType(Base):
    __tablename__ = "room_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(100))
    beds_per_room: Mapped[int] = mapped_column(Integer)
    monthly_rent: Mapped[int] = mapped_column(Integer)  # whole rupees
    deposit: Mapped[int] = mapped_column(Integer)
    has_ac: Mapped[bool] = mapped_column(default=False)

    branch: Mapped[Branch] = relationship(back_populates="room_types")

    __table_args__ = (
        UniqueConstraint("branch_id", "key", name="uq_room_type_key"),
        CheckConstraint("beds_per_room >= 1", name="ck_beds_per_room"),
        CheckConstraint("monthly_rent > 0 AND deposit >= 0", name="ck_room_type_money"),
    )


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    room_type_id: Mapped[int] = mapped_column(ForeignKey("room_types.id"))
    number: Mapped[str] = mapped_column(String(20))
    floor: Mapped[int] = mapped_column(Integer)
    under_maintenance: Mapped[bool] = mapped_column(default=False)

    branch: Mapped[Branch] = relationship(back_populates="rooms")
    room_type: Mapped[RoomType] = relationship()
    beds: Mapped[list["Bed"]] = relationship(back_populates="room", order_by="Bed.label")

    __table_args__ = (UniqueConstraint("branch_id", "number", name="uq_room_number"),)


class Bed(Base):
    __tablename__ = "beds"

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    label: Mapped[str] = mapped_column(String(20))  # "Bed A"

    room: Mapped[Room] = relationship(back_populates="beds")

    __table_args__ = (UniqueConstraint("room_id", "label", name="uq_bed_label"),)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(20), default="")
    emergency_contact_name: Mapped[str] = mapped_column(String(100), default="")
    emergency_contact_phone: Mapped[str] = mapped_column(String(20), default="")
    # Only a bcrypt hash is stored. "!" means the account cannot sign in (sample residents).
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20), default="resident")
    is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    staff_permissions: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=True)
    sms_notifications: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (CheckConstraint("role IN ('owner', 'resident')", name="ck_user_role"),)


class UserSession(Base):
    """A signed-in browser. Only a keyed hash of the cookie value is stored."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship()


class LoginFailure(Base):
    """Failed sign-in timestamp keyed by a non-reversible address/email fingerprint."""

    __tablename__ = "login_failures"

    id: Mapped[int] = mapped_column(primary_key=True)
    bucket_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped[User] = relationship()


class ResidentDocument(Base):
    __tablename__ = "resident_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    category: Mapped[str] = mapped_column(String(30), default="agreement")
    filename: Mapped[str] = mapped_column(String(180))
    media_type: Mapped[str] = mapped_column(String(100))
    file_data: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resident: Mapped[User] = relationship(foreign_keys=[user_id])


class WaitlistEntry(Base):
    __tablename__ = "waitlist_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    room_type_id: Mapped[int | None] = mapped_column(ForeignKey("room_types.id"))
    move_in: Mapped[date] = mapped_column(Date)
    move_out: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(20), default="waiting")
    offered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user: Mapped[User] = relationship()
    branch: Mapped[Branch] = relationship()
    room_type: Mapped[RoomType | None] = relationship()
    __table_args__ = (
        CheckConstraint("status IN ('waiting', 'offered', 'cancelled', 'booked')", name="ck_waitlist_status"),
        CheckConstraint("move_out IS NULL OR move_out > move_in", name="ck_waitlist_dates"),
    )


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    room_type_id: Mapped[int | None] = mapped_column(ForeignKey("room_types.id"))  # preference
    bed_id: Mapped[int | None] = mapped_column(ForeignKey("beds.id"), index=True)  # chosen or assigned bed
    move_in: Mapped[date] = mapped_column(Date)
    move_out: Mapped[date | None] = mapped_column(Date)  # empty = open-ended stay
    status: Mapped[str] = mapped_column(String(20), default="requested")
    note: Mapped[str] = mapped_column(String(500), default="")
    decision_note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship()
    branch: Mapped[Branch] = relationship()
    room_type: Mapped[RoomType | None] = relationship()
    bed: Mapped[Bed | None] = relationship()

    __table_args__ = (
        CheckConstraint(
            "status IN ('requested','approved','rejected','cancelled','moved_in','completed')",
            name="ck_booking_status",
        ),
        CheckConstraint("move_out IS NULL OR move_out > move_in", name="ck_booking_dates"),
        CheckConstraint("status <> 'approved' OR bed_id IS NOT NULL", name="ck_approved_has_bed"),
        # A resident has at most one request that is waiting or approved, even if two arrive at once.
        Index(
            "uq_one_open_booking_per_resident",
            "user_id",
            unique=True,
            sqlite_where=text(OPEN_BOOKING_CONDITION),
            postgresql_where=text(OPEN_BOOKING_CONDITION),
        ),
    )


class Stay(Base):
    """One row per stay in one bed. A room change ends one stay and starts another."""

    __tablename__ = "stays"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    bed_id: Mapped[int] = mapped_column(ForeignKey("beds.id"), index=True)
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)  # empty = still living there
    monthly_rent: Mapped[int] = mapped_column(Integer)  # rent agreed at move-in

    user: Mapped["User"] = relationship()
    bed: Mapped[Bed] = relationship()
    booking: Mapped[Booking | None] = relationship()

    __table_args__ = (CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_stay_dates"),)


class RentCharge(Base):
    """Rent owed for one month of one stay."""

    __tablename__ = "rent_charges"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    stay_id: Mapped[int] = mapped_column(ForeignKey("stays.id"))
    period: Mapped[str] = mapped_column(String(7))  # "2026-10"
    amount: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship()
    stay: Mapped[Stay] = relationship()
    payments: Mapped[list["Payment"]] = relationship(back_populates="rent_charge", order_by="Payment.id")

    __table_args__ = (
        UniqueConstraint("stay_id", "period", name="uq_rent_period"),
        CheckConstraint("amount > 0", name="ck_rent_amount"),
    )


class Payment(Base):
    """One attempt to pay a rent charge. No card details are ever stored."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    rent_charge_id: Mapped[int] = mapped_column(ForeignKey("rent_charges.id"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    provider: Mapped[str] = mapped_column(String(20))  # payment processor or cash
    payment_method: Mapped[str] = mapped_column(String(20), default="")  # upi, card, or netbanking
    provider_order_id: Mapped[str] = mapped_column(String(64), unique=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(64))
    failure_reason: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship()
    rent_charge: Mapped[RentCharge] = relationship(back_populates="payments")

    __table_args__ = (
        CheckConstraint("status IN ('pending','success','failed')", name="ck_payment_status"),
        CheckConstraint("amount > 0", name="ck_payment_amount"),
    )


class SchemaVersion(Base):
    """One row: the number of the newest step in migrations.py this database has had."""

    __tablename__ = "schema_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Announcement(Base):
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))  # empty = both branches
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    branch: Mapped[Branch | None] = relationship()


class SupportRequest(Base):
    __tablename__ = "support_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"))
    topic: Mapped[str] = mapped_column(String(150))
    category: Mapped[str] = mapped_column(String(40), default="general")
    priority: Mapped[str] = mapped_column(String(12), default="normal")
    assigned_to: Mapped[str] = mapped_column(String(120), default="")
    message: Mapped[str] = mapped_column(Text)
    photo_data: Mapped[str | None] = mapped_column(Text)
    photo_media_type: Mapped[str] = mapped_column(String(40), default="")
    photo_path: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped["User"] = relationship()
    branch: Mapped[Branch | None] = relationship()
    replies: Mapped[list["SupportReply"]] = relationship(
        back_populates="request", order_by="SupportReply.id", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("status IN ('open','in_progress','resolved')", name="ck_support_status"),
        CheckConstraint("priority IN ('low','normal','high')", name="ck_support_priority"),
    )


class SupportReply(Base):
    __tablename__ = "support_replies"

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("support_requests.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    request: Mapped[SupportRequest] = relationship(back_populates="replies")
    author: Mapped["User"] = relationship()


# ----------------------------------------------------------------------
# Double-booking guard inside the database itself (SQLite).
#
# The approval code already checks for overlaps inside a locked transaction.
# These triggers are a second line of defence: even a buggy query or a manual
# UPDATE cannot leave two approved bookings or two stays on the same bed for
# overlapping dates, or one resident with two stays at the same time. Dates
# are stored as ISO text, so text comparison works; an empty end date means
# "open-ended".
# (On PostgreSQL the equivalent is an exclusion constraint on (bed_id, daterange).)
# ----------------------------------------------------------------------
_FAR = "'9999-12-31'"

_BOOKING_CHECK = f"""
    SELECT RAISE(ABORT, 'double booking: bed already taken for these dates')
    WHERE EXISTS (
        SELECT 1 FROM bookings b
        WHERE b.bed_id = NEW.bed_id AND b.id <> NEW.id AND b.status = 'approved'
          AND b.move_in < COALESCE(NEW.move_out, {_FAR})
          AND NEW.move_in < COALESCE(b.move_out, {_FAR})
    ) OR EXISTS (
        SELECT 1 FROM stays s
        WHERE s.bed_id = NEW.bed_id AND (s.booking_id IS NULL OR s.booking_id <> NEW.id)
          AND s.start_date < COALESCE(NEW.move_out, {_FAR})
          AND NEW.move_in < COALESCE(s.end_date, {_FAR})
    );
"""

_STAY_CHECK = f"""
    SELECT RAISE(ABORT, 'double booking: bed already occupied for these dates')
    WHERE EXISTS (
        SELECT 1 FROM stays s
        WHERE s.bed_id = NEW.bed_id AND s.id <> NEW.id
          AND s.start_date < COALESCE(NEW.end_date, {_FAR})
          AND NEW.start_date < COALESCE(s.end_date, {_FAR})
    ) OR EXISTS (
        SELECT 1 FROM bookings b
        WHERE b.bed_id = NEW.bed_id AND b.status = 'approved'
          AND (NEW.booking_id IS NULL OR b.id <> NEW.booking_id)
          AND b.move_in < COALESCE(NEW.end_date, {_FAR})
          AND NEW.start_date < COALESCE(b.move_out, {_FAR})
    );
"""

_RESIDENT_STAY_CHECK = f"""
    SELECT RAISE(ABORT, 'overlapping stays: this resident already lives somewhere on these dates')
    WHERE EXISTS (
        SELECT 1 FROM stays s
        WHERE s.user_id = NEW.user_id AND s.id <> NEW.id
          AND s.start_date < COALESCE(NEW.end_date, {_FAR})
          AND NEW.start_date < COALESCE(s.end_date, {_FAR})
    );
"""

TRIGGERS = [
    f"""CREATE TRIGGER IF NOT EXISTS trg_booking_no_overlap_ins BEFORE INSERT ON bookings
        WHEN NEW.status = 'approved' BEGIN {_BOOKING_CHECK} END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_booking_no_overlap_upd
        BEFORE UPDATE OF status, bed_id, move_in, move_out ON bookings
        WHEN NEW.status = 'approved' BEGIN {_BOOKING_CHECK} END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_stay_no_overlap_ins BEFORE INSERT ON stays
        BEGIN {_STAY_CHECK} END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_stay_no_overlap_upd BEFORE UPDATE OF bed_id, start_date, end_date ON stays
        BEGIN {_STAY_CHECK} END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_resident_stay_no_overlap_ins BEFORE INSERT ON stays
        BEGIN {_RESIDENT_STAY_CHECK} END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_resident_stay_no_overlap_upd
        BEFORE UPDATE OF user_id, start_date, end_date ON stays
        BEGIN {_RESIDENT_STAY_CHECK} END""",
]

# "IF NOT EXISTS": runs after every create_all, so a database made by an older version gets new triggers too.
for _sql in TRIGGERS:
    event.listen(Base.metadata, "after_create", DDL(_sql).execute_if(dialect="sqlite"))
