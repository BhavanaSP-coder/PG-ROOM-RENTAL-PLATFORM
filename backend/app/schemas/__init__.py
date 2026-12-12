"""
schemas - checks for the data the browser sends (Pydantic models).

Every request body is checked here before it reaches the database. Unknown
fields are rejected (extra="forbid"), so for example a payment request that
tries to send a card number is refused instead of silently accepted.
Invalid data gets a 422 answer that names the field.

The *Filter types at the end are the allowed values of ?status= query filters.
"""
import datetime as dt
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Period = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- auth
def _fits_bcrypt(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password is too long (at most 72 bytes).")
    return value


NewPassword = Annotated[str, Field(min_length=8, max_length=72)]


class RegisterIn(Input):
    name: ShortText
    email: EmailStr
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9+\- ]{0,20}$")] = ""
    password: NewPassword

    _password_fits_bcrypt = field_validator("password")(_fits_bcrypt)


class LoginIn(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class ChangePasswordIn(Input):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: NewPassword

    _password_fits_bcrypt = field_validator("new_password")(_fits_bcrypt)


class PasswordResetRequestIn(Input):
    email: EmailStr


class PasswordResetIn(Input):
    token: Annotated[str, StringConstraints(min_length=20, max_length=200)]
    new_password: NewPassword

    _password_fits_bcrypt = field_validator("new_password")(_fits_bcrypt)


STAFF_PERMISSIONS = ("residents", "bookings", "rooms", "payments", "complaints", "operations", "menus", "reports", "announcements")


class StaffCreateIn(Input):
    name: ShortText
    email: EmailStr
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""
    password: NewPassword
    permissions: list[Literal["residents", "bookings", "rooms", "payments", "complaints", "operations", "menus", "reports", "announcements"]] = Field(default_factory=list, max_length=9)

    _password_fits_bcrypt = field_validator("password")(_fits_bcrypt)


class StaffUpdateIn(Input):
    permissions: list[Literal["residents", "bookings", "rooms", "payments", "complaints", "operations", "menus", "reports", "announcements"]] | None = Field(default=None, max_length=9)
    is_active: bool | None = None


class NotificationPreferencesIn(Input):
    email_notifications: bool
    sms_notifications: bool


class WaitlistIn(Input):
    branch_id: int
    room_type_id: int | None = None
    move_in: date
    move_out: date | None = None
    note: OptionalText = ""

    @model_validator(mode="after")
    def valid_dates(self):
        if self.move_in < date.today():
            raise ValueError("move_in cannot be in the past.")
        if self.move_out and self.move_out <= self.move_in:
            raise ValueError("move_out must be after move_in.")
        return self


class ResidentDocumentIn(Input):
    category: Literal["agreement", "identity", "receipt", "other"] = "agreement"
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
    media_type: Annotated[str, StringConstraints(pattern=r"^(application/pdf|image/(jpeg|png|webp))$")]
    file_data: str = Field(max_length=8_500_000)

    @field_validator("file_data")
    @classmethod
    def document_data_url(cls, value):
        import base64
        if not value.startswith(("data:application/pdf;base64,", "data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")):
            raise ValueError("Upload a PDF, JPG, PNG or WebP file.")
        try:
            raw = base64.b64decode(value.split(",", 1)[1], validate=True)
        except Exception:
            raise ValueError("The uploaded file could not be read.") from None
        if len(raw) > 6_000_000:
            raise ValueError("Files must be smaller than 6 MB.")
        return value


# ---------------------------------------------------------------- branches and rooms
class BranchUpdate(Input):
    name: ShortText | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    summary: OptionalText | None = None
    meals: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    facilities: list[ShortText] | None = Field(default=None, max_length=50)
    house_rules: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]] | None = (
        Field(default=None, max_length=50)
    )
    amenities: list[ShortText] | None = Field(default=None, max_length=50)


class RoomTypeIn(Input):
    key: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z0-9-]{1,40}$")]
    label: ShortText
    beds_per_room: int = Field(ge=1, le=12)
    monthly_rent: int = Field(gt=0, le=1_000_000)
    deposit: int = Field(ge=0, le=1_000_000)
    has_ac: bool = False


class RoomTypeUpdate(Input):
    label: ShortText | None = None
    monthly_rent: int | None = Field(default=None, gt=0, le=1_000_000)
    deposit: int | None = Field(default=None, ge=0, le=1_000_000)
    has_ac: bool | None = None


class RoomIn(Input):
    branch_id: int
    room_type_id: int
    number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    floor: int = Field(ge=0, le=50)
    beds: int | None = Field(default=None, ge=1, le=12, description="Defaults to the room type's beds per room")


class RoomUpdate(Input):
    room_type_id: int | None = None
    floor: int | None = Field(default=None, ge=0, le=50)
    under_maintenance: bool | None = None


# ---------------------------------------------------------------- bookings and stays
class BookingIn(Input):
    branch_id: int
    room_type_id: int | None = None
    bed_id: int | None = None
    move_in: date
    move_out: date | None = None
    note: OptionalText = ""

    @model_validator(mode="after")
    def check(self):
        if self.move_out is not None and self.move_out <= self.move_in:
            raise ValueError("move_out must be after move_in.")
        if self.move_in < date.today():
            raise ValueError("move_in cannot be in the past.")
        if self.room_type_id is None and self.bed_id is None:
            raise ValueError("Choose a bed (bed_id) or at least a room type (room_type_id).")
        return self


class ApproveIn(Input):
    bed_id: int | None = Field(default=None, description="Needed when the request named only a room type")
    note: OptionalText = ""


class RejectIn(Input):
    reason: OptionalText = ""


class MoveInIn(Input):
    date: dt.date | None = Field(default=None, description="Defaults to today")


class MoveOutIn(Input):
    date: dt.date | None = Field(default=None, description="Defaults to today")


# ---------------------------------------------------------------- rent and payments
class GenerateRentIn(Input):
    period: Period = Field(description="Month, as YYYY-MM")


class CheckoutIn(Input):
    rent_charge_id: int
    payment_method: Literal["upi", "card", "netbanking"] = "upi"


class RazorpayVerifyIn(Input):
    payment_record_id: int = Field(gt=0)
    razorpay_order_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    razorpay_payment_id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    razorpay_signature: Annotated[str, StringConstraints(min_length=32, max_length=128)]


class ResidentProfileUpdate(Input):
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9+()\- ]{0,20}$")] = ""
    emergency_contact_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    emergency_contact_phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9+()\- ]{0,20}$")] = ""


class MockCompleteIn(Input):
    outcome: Literal["success", "failure"] = Field(
        description="MOCK ONLY: pretend the payment provider reported this result"
    )


# ---------------------------------------------------------------- announcements and help center
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class AnnouncementIn(Input):
    title: Title
    body: LongText
    branch_id: int | None = Field(default=None, description="Empty means both branches")


class AnnouncementUpdate(Input):
    title: Title | None = None
    body: LongText | None = None
    branch_id: int | None = Field(default=None, description="Send null to show the notice at both branches")


class SupportIn(Input):
    topic: Title
    category: Literal["maintenance", "food", "cleanliness", "payment", "general"] = "general"
    priority: Literal["low", "normal", "high"] = "normal"
    message: LongText
    photo_data: str | None = Field(default=None, max_length=2_000_000)

    @field_validator("photo_data")
    @classmethod
    def support_image_data_url(cls, value):
        if value is None:
            return value
        import base64
        if not value.startswith(("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")):
            raise ValueError("Upload a JPG, PNG or WebP image.")
        try:
            raw = base64.b64decode(value.split(",", 1)[1], validate=True)
        except Exception:
            raise ValueError("The uploaded image could not be read.") from None
        if len(raw) > 1_400_000:
            raise ValueError("Image must be smaller than 1.4 MB.")
        return value


class SupportReplyIn(Input):
    message: LongText


class SupportUpdate(Input):
    status: Literal["open", "in_progress", "resolved"] | None = None
    assigned_to: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None

    @model_validator(mode="after")
    def has_change(self):
        if self.status is None and self.assigned_to is None:
            raise ValueError("Provide a status or assignee.")
        return self


# ---------------------------------------------------------------- allowed ?status= filters
BookingStatusFilter = Literal["requested", "approved", "rejected", "cancelled", "moved_in", "completed"]
RentStatusFilter = Literal["due", "overdue", "paid"]
PaymentStatusFilter = Literal["pending", "success", "failed"]
SupportStatusFilter = Literal["open", "in_progress", "resolved"]

# ---------------------------------------------------------------- resident workflows, menus and operations
class BranchMenuDayUpdate(Input):
    breakfast: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    lunch: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    dinner: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    has_non_veg: bool = False


class MaintenanceIn(Input):
    topic: ShortText
    description: LongText
    priority: Literal["low", "normal", "high"] = "normal"
    photo_data: str | None = Field(default=None, max_length=2_000_000)

    @field_validator("photo_data")
    @classmethod
    def image_data_url(cls, value):
        if value is None:
            return value
        import base64
        if not value.startswith(("data:image/jpeg;base64,", "data:image/png;base64,", "data:image/webp;base64,")):
            raise ValueError("Upload a JPG, PNG or WebP image.")
        try:
            raw = base64.b64decode(value.split(",", 1)[1], validate=True)
        except Exception:
            raise ValueError("The uploaded image could not be read.") from None
        if len(raw) > 1_400_000:
            raise ValueError("Image must be smaller than 1.4 MB.")
        return value


class MaintenanceUpdate(Input):
    status: Literal["open", "in_progress", "resolved"] | None = None
    assigned_to: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None

    @model_validator(mode="after")
    def has_change(self):
        if self.status is None and self.assigned_to is None:
            raise ValueError("Provide a status or assignee.")
        return self


class MoveInChecklistUpdate(Input):
    documents_verified: bool
    deposit_received: bool
    keys_handed_over: bool
    room_inspected: bool
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class ResidentRequestIn(Input):
    category: Literal["leave", "room_change", "move_out"]
    message: LongText
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def valid_dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        return self


class ResidentRequestUpdate(Input):
    status: Literal["requested", "approved", "rejected", "completed"]


class VisitorIn(Input):
    visitor_name: ShortText
    visitor_phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    expected_at: dt.datetime


class MealFeedbackIn(Input):
    meal_date: date
    meal_type: Literal["breakfast", "lunch", "dinner"]
    rating: int = Field(ge=1, le=5)
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class ExpenseIn(Input):
    branch_id: int | None = None
    category: ShortText
    description: LongText
    amount: int = Field(gt=0, le=10_000_000)
    spent_on: date


class NotificationBroadcastIn(Input):
    title: Title
    body: LongText
    branch_id: int | None = None

class ResidentFoodProfileIn(Input):
    dietary_preference: Literal["vegetarian", "eggetarian", "non_vegetarian"]
    allergies: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    meal_opt_in: bool = True


class MealServiceLogIn(Input):
    branch_id: int
    meal_date: date
    meal_type: Literal["breakfast", "lunch", "dinner"]
    servings_prepared: int = Field(ge=0, le=10000)
    servings_leftover: int = Field(ge=0, le=10000)
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""

    @model_validator(mode="after")
    def valid_servings(self):
        if self.servings_leftover > self.servings_prepared:
            raise ValueError("Leftovers cannot exceed the number of servings prepared.")
        return self

