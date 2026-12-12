"""
serializers.py - turn database rows into the JSON the API sends back.

Kept in one place so it is easy to see exactly what each kind of user can
receive. Public data (branches, rooms, bed status) never includes who lives
in a bed.
"""
from datetime import date

from .models import Announcement, Booking, Branch, Payment, RentCharge, Room, RoomType, Stay, SupportRequest, User
from .services.availability import branch_counts
from .services.payments import charge_status


def user_out(user: User) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email, "phone": user.phone,
            "emergency_contact_name": user.emergency_contact_name,
            "emergency_contact_phone": user.emergency_contact_phone,
            "role": "staff" if user.is_staff else user.role,
            "permissions": list(user.staff_permissions or []) if user.is_staff else []}


def room_type_out(rt: RoomType) -> dict:
    return {
        "id": rt.id,
        "branch_id": rt.branch_id,
        "key": rt.key,
        "label": rt.label,
        "beds_per_room": rt.beds_per_room,
        "monthly_rent": rt.monthly_rent,
        "deposit": rt.deposit,
        "has_ac": rt.has_ac,
    }


def room_out(room: Room, statuses: dict[int, str]) -> dict:
    return {
        "id": room.id,
        "branch_id": room.branch_id,
        "number": room.number,
        "floor": room.floor,
        "room_type_id": room.room_type_id,
        "room_type_key": room.room_type.key,
        "under_maintenance": room.under_maintenance,
        "beds": [{"id": bed.id, "label": bed.label, "status": statuses[bed.id]} for bed in room.beds],
    }


def branch_out(branch: Branch, statuses: dict[int, str]) -> dict:
    return {
        "id": branch.id,
        "number": branch.number,
        "slug": f"branch-{branch.number}",
        "name": branch.name,
        "address": branch.address,
        "summary": branch.summary,
        "meals": branch.meals,
        "facilities": list(branch.facilities or []),
        "house_rules": list(branch.house_rules or []),
        "amenities": [a.name for a in branch.amenities],
        "room_types": [room_type_out(rt) for rt in branch.room_types],
        "rooms": [room_out(room, statuses) for room in branch.rooms],
        "counts": branch_counts(branch, statuses),
    }


def bed_place(bed) -> dict:
    room = bed.room
    return {
        "bed_id": bed.id,
        "bed_label": bed.label,
        "room_id": room.id,
        "room_number": room.number,
        "floor": room.floor,
        "branch_id": room.branch_id,
        "room_type": room_type_out(room.room_type),
    }


def booking_out(b: Booking) -> dict:
    return {
        "id": b.id,
        "user": {"id": b.user.id, "name": b.user.name, "email": b.user.email},
        "branch_id": b.branch_id,
        "room_type_id": b.room_type_id,
        "bed": bed_place(b.bed) if b.bed else None,
        "move_in": b.move_in,
        "move_out": b.move_out,
        "status": b.status,
        "note": b.note,
        "decision_note": b.decision_note,
        "created_at": b.created_at,
        "decided_at": b.decided_at,
    }


def stay_out(s: Stay) -> dict:
    return {
        "id": s.id,
        "user": {"id": s.user.id, "name": s.user.name},
        "booking_id": s.booking_id,
        "place": bed_place(s.bed),
        "start_date": s.start_date,
        "end_date": s.end_date,
        "monthly_rent": s.monthly_rent,
        "current": s.start_date <= date.today() and (s.end_date is None or s.end_date > date.today()),
    }


def payment_out(p: Payment) -> dict:
    return {
        "id": p.id,
        "user_id": p.user_id,
        "rent_charge_id": p.rent_charge_id,
        "period": p.rent_charge.period,
        "amount": p.amount,
        "status": p.status,
        "provider": p.provider,
        "payment_method": p.payment_method,
        "is_mock": p.provider == "mock",
        "provider_order_id": p.provider_order_id,
        "provider_payment_id": p.provider_payment_id,
        "failure_reason": p.failure_reason,
        "created_at": p.created_at,
        "verified_at": p.verified_at,
    }


def charge_out(c: RentCharge) -> dict:
    return {
        "id": c.id,
        "user": {"id": c.user.id, "name": c.user.name},
        "stay_id": c.stay_id,
        "branch_id": c.stay.bed.room.branch_id,
        "room_number": c.stay.bed.room.number,
        "period": c.period,
        "amount": c.amount,
        "due_date": c.due_date,
        "status": charge_status(c),
        "paid_at": c.paid_at,
        "payments": [payment_out(p) for p in c.payments],
    }


def announcement_out(a: Announcement) -> dict:
    return {
        "id": a.id,
        "title": a.title,
        "body": a.body,
        "branch_id": a.branch_id,
        "audience": a.branch.name if a.branch else "Both branches",
        "created_at": a.created_at,
    }


def support_out(r: SupportRequest) -> dict:
    return {
        "id": r.id,
        "user": {"id": r.user.id, "name": r.user.name},
        "branch_id": r.branch_id,
        "topic": r.topic,
        "category": r.category,
        "priority": r.priority,
        "assigned_to": r.assigned_to,
        "has_photo": bool(r.photo_path or r.photo_data),
        "message": r.message,
        "status": r.status,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
        "replies": [
            {
                "id": reply.id,
                "author": reply.author.name,
                "from_owner": reply.author.role == "owner",
                "message": reply.message,
                "created_at": reply.created_at,
            }
            for reply in r.replies
        ],
    }
