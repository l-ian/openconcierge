from mcp.server.transport_security import TransportSecuritySettings
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import hmac
import os
import sqlite3
from typing import Any

from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse
import uvicorn

from src.db.database import DB_PATH, get_connection, init_db


class Database:
    """Encapsulate exclusive access to the SQLite database (Single Writer)."""

    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        init_db()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute_query(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def execute_write(self, query: str, params: tuple[Any, ...] = ()) -> int:
        with self.connection() as conn:
            cursor = conn.execute(query, params)
            return int(cursor.lastrowid or 0)


db = Database()
mcp = MCPServer("OpenConcierge")


def _hash_password(plain_password: str) -> str:
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return f"{salt}${digest}"


def _verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        salt, stored_digest = password_hash.split("$", 1)
    except ValueError:
        return False
    computed = hashlib.pbkdf2_hmac(
        "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return hmac.compare_digest(computed, stored_digest)


def _parse_date_range(check_in_date: str, check_out_date: str) -> tuple[date, date, int]:
    try:
        check_in = date.fromisoformat(check_in_date)
        check_out = date.fromisoformat(check_out_date)
    except ValueError as exc:
        raise ValueError("Dates must follow the ISO format YYYY-MM-DD.") from exc

    nights = (check_out - check_in).days
    if nights <= 0:
        raise ValueError("check_out_date must be strictly after check_in_date.")
    return check_in, check_out, nights


def write_activity(
    user_id: int | None,
    action: str,
    outcome: str,
    input_tokens: int,
    output_tokens: int,
) -> dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    log_id = db.execute_write(
        """
        INSERT INTO activity_log (
            user_id, timestamp, requested_action, outcome, input_tokens, output_tokens
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, timestamp, action, outcome, input_tokens, output_tokens),
    )
    return {"status": "ok", "log_id": log_id}


# --- Catalog & Availability Tools ---


@mcp.tool()
def search_catalog() -> dict[str, Any]:
    """Return all available room categories and extra services."""
    categories = db.execute_query(
        """
        SELECT category_id, name, max_occupancy, base_rate, description
        FROM room_category
        ORDER BY category_id
        """
    )
    services = db.execute_query(
        """
        SELECT service_id, name, price, description
        FROM extra_service
        ORDER BY service_id
        """
    )
    return {"status": "ok", "categories": categories, "extra_services": services}


@mcp.tool()
def check_availability(
    check_in_date: str,
    check_out_date: str,
    guests: int = 1,
    category_id: int | None = None,
) -> dict[str, Any]:
    """Check available rooms for a date range (YYYY-MM-DD), guest count, and optional category_id."""
    if guests <= 0:
        return {"status": "error", "message": "guests must be a positive integer."}

    try:
        _, _, nights = _parse_date_range(check_in_date, check_out_date)
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}

    # Omit category descriptions here (already exposed by search_catalog) to keep
    # multi-room availability payloads compact for local LLM inference.
    query = """
        SELECT
            r.room_id,
            r.room_number,
            rc.category_id,
            rc.name AS category_name,
            rc.max_occupancy,
            rc.base_rate
        FROM room r
        JOIN room_category rc ON r.category_id = rc.category_id
        WHERE rc.max_occupancy >= ?
          AND r.room_id NOT IN (
              SELECT b.room_id
              FROM booking b
              WHERE b.status = 'confirmed'
                AND b.check_in_date < ?
                AND b.check_out_date > ?
          )
    """
    params: list[Any] = [guests, check_out_date, check_in_date]

    if category_id is not None:
        query += " AND rc.category_id = ?"
        params.append(category_id)

    query += " ORDER BY rc.base_rate ASC, r.room_number ASC"

    rooms = db.execute_query(query, tuple(params))
    for room in rooms:
        room["nights"] = nights
        room["estimated_total"] = round(float(room["base_rate"]) * nights, 2)

    return {
        "status": "ok",
        "check_in_date": check_in_date,
        "check_out_date": check_out_date,
        "nights": nights,
        "available_rooms": rooms,
    }


# --- User Account Tools ---


@mcp.tool()
def register_user(
    first_name: str,
    last_name: str,
    email: str,
    password: str,
    phone: str | None = None,
) -> dict[str, Any]:
    """Register a new hotel guest account and return the created user profile."""
    normalized_email = email.strip().lower()
    if not first_name.strip() or not last_name.strip() or not normalized_email or not password:
        return {
            "status": "error",
            "message": "first_name, last_name, email, and password are required.",
        }

    password_hash = _hash_password(password)
    try:
        user_id = db.execute_write(
            """
            INSERT INTO user (first_name, last_name, email, password_hash, phone)
            VALUES (?, ?, ?, ?, ?)
            """,
            (first_name.strip(), last_name.strip(), normalized_email, password_hash, phone),
        )
    except sqlite3.IntegrityError:
        return {"status": "error", "message": "An account with this email already exists."}

    return {
        "status": "ok",
        "user": {
            "user_id": user_id,
            "first_name": first_name.strip(),
            "last_name": last_name.strip(),
            "email": normalized_email,
            "phone": phone,
        },
    }


@mcp.tool()
def authenticate_user(email: str, password: str) -> dict[str, Any]:
    """Verify guest credentials by email and password and return the user profile on success."""
    normalized_email = email.strip().lower()
    rows = db.execute_query(
        """
        SELECT user_id, first_name, last_name, email, password_hash, phone
        FROM user
        WHERE email = ?
        """,
        (normalized_email,),
    )
    if not rows or not _verify_password(password, rows[0]["password_hash"]):
        return {"status": "error", "message": "Invalid email or password."}

    user = rows[0]
    return {
        "status": "ok",
        "user": {
            "user_id": user["user_id"],
            "first_name": user["first_name"],
            "last_name": user["last_name"],
            "email": user["email"],
            "phone": user["phone"],
        },
    }


@mcp.tool()
def delete_account(user_id: int) -> dict[str, Any]:
    """Delete a guest account if no active confirmed bookings exist."""
    with db.connection() as conn:
        user = conn.execute(
            "SELECT user_id FROM user WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if user is None:
            return {"status": "error", "message": "User not found."}

        active_booking = conn.execute(
            """
            SELECT booking_id
            FROM booking
            WHERE user_id = ? AND status = 'confirmed'
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if active_booking is not None:
            return {
                "status": "error",
                "message": "Cannot delete account while confirmed bookings exist. Cancel them first.",
            }

        conn.execute(
            """
            DELETE FROM booking_service
            WHERE booking_id IN (SELECT booking_id FROM booking WHERE user_id = ?)
            """,
            (user_id,),
        )
        conn.execute("DELETE FROM booking WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user WHERE user_id = ?", (user_id,))

    return {"status": "ok", "deleted_user_id": user_id}


# --- Booking Management Tools ---


@mcp.tool()
def create_booking(
    user_id: int,
    room_id: int,
    check_in_date: str,
    check_out_date: str,
) -> dict[str, Any]:
    """Create a confirmed booking for an authenticated user and an available room."""
    try:
        _, _, nights = _parse_date_range(check_in_date, check_out_date)
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}

    with db.connection() as conn:
        user = conn.execute("SELECT user_id FROM user WHERE user_id = ?", (user_id,)).fetchone()
        if user is None:
            return {"status": "error", "message": "User not found."}

        room = conn.execute(
            """
            SELECT r.room_id, r.room_number, rc.name AS category_name, rc.base_rate
            FROM room r
            JOIN room_category rc ON r.category_id = rc.category_id
            WHERE r.room_id = ?
            """,
            (room_id,),
        ).fetchone()
        if room is None:
            room = conn.execute(
                """
                SELECT r.room_id, r.room_number, rc.name AS category_name, rc.base_rate
                FROM room r
                JOIN room_category rc ON r.category_id = rc.category_id
                WHERE CAST(r.room_number AS TEXT) = ?
                """,
                (str(room_id).strip(),),
            ).fetchone()
        if room is None:
            return {"status": "error", "message": "Room not found."}

        resolved_room_id = int(room["room_id"])

        conflict = conn.execute(
            """
            SELECT booking_id
            FROM booking
            WHERE room_id = ?
              AND status = 'confirmed'
              AND check_in_date < ?
              AND check_out_date > ?
            LIMIT 1
            """,
            (resolved_room_id, check_out_date, check_in_date),
        ).fetchone()
        if conflict is not None:
            return {
                "status": "error",
                "message": "The selected room is not available for the requested dates.",
            }

        total_amount = round(float(room["base_rate"]) * nights, 2)
        cursor = conn.execute(
            """
            INSERT INTO booking (
                user_id, room_id, check_in_date, check_out_date, status, total_amount
            )
            VALUES (?, ?, ?, ?, 'confirmed', ?)
            """,
            (user_id, resolved_room_id, check_in_date, check_out_date, total_amount),
        )
        booking_id = int(cursor.lastrowid or 0)

    return {
        "status": "ok",
        "booking": {
            "booking_id": booking_id,
            "user_id": user_id,
            "room_id": resolved_room_id,
            "room_number": room["room_number"],
            "category_name": room["category_name"],
            "check_in_date": check_in_date,
            "check_out_date": check_out_date,
            "nights": nights,
            "status": "confirmed",
            "total_amount": total_amount,
        },
    }


@mcp.tool()
def get_booking_status(user_id: int, booking_id: int | None = None) -> dict[str, Any]:
    """Retrieve bookings and attached extra services for a user, optionally filtered by booking_id."""
    query = """
        SELECT
            b.booking_id,
            b.user_id,
            b.room_id,
            r.room_number,
            rc.name AS category_name,
            rc.base_rate AS nightly_rate,
            b.check_in_date,
            b.check_out_date,
            b.status,
            b.total_amount
        FROM booking b
        JOIN room r ON b.room_id = r.room_id
        JOIN room_category rc ON r.category_id = rc.category_id
        WHERE b.user_id = ?
    """
    params: list[Any] = [user_id]
    if booking_id is not None:
        query += " AND b.booking_id = ?"
        params.append(booking_id)

    query += " ORDER BY b.check_in_date DESC, b.booking_id DESC"

    bookings = db.execute_query(query, tuple(params))
    if booking_id is not None and not bookings:
        return {"status": "error", "message": "Booking not found for this user."}

    for booking in bookings:
        try:
            _, _, nights = _parse_date_range(
                str(booking["check_in_date"]), str(booking["check_out_date"])
            )
            booking["nights"] = nights
        except ValueError:
            booking["nights"] = None

        booking["extra_services"] = db.execute_query(
            """
            SELECT
                bs.service_id,
                es.name,
                es.price AS unit_price,
                bs.quantity,
                bs.added_at
            FROM booking_service bs
            JOIN extra_service es ON bs.service_id = es.service_id
            WHERE bs.booking_id = ?
            ORDER BY bs.added_at ASC
            """,
            (booking["booking_id"],),
        )

    return {"status": "ok", "bookings": bookings}


@mcp.tool()
def add_extra_service(
    booking_id: int,
    user_id: int,
    service_id: int,
    quantity: int = 1,
) -> dict[str, Any]:
    """Attach an extra service to a confirmed booking owned by the user and update total_amount."""
    if quantity <= 0:
        return {"status": "error", "message": "quantity must be a positive integer."}

    with db.connection() as conn:
        booking = conn.execute(
            """
            SELECT booking_id, status, total_amount
            FROM booking
            WHERE booking_id = ? AND user_id = ?
            """,
            (booking_id, user_id),
        ).fetchone()
        if booking is None:
            return {"status": "error", "message": "Booking not found for this user."}
        if booking["status"] != "confirmed":
            return {
                "status": "error",
                "message": "Extra services can only be added to confirmed bookings.",
            }

        service = conn.execute(
            "SELECT service_id, name, price FROM extra_service WHERE service_id = ?",
            (service_id,),
        ).fetchone()
        if service is None:
            return {"status": "error", "message": "Extra service not found."}

        conn.execute(
            """
            INSERT INTO booking_service (booking_id, service_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(booking_id, service_id) DO UPDATE SET
                quantity = booking_service.quantity + excluded.quantity,
                added_at = CURRENT_TIMESTAMP
            """,
            (booking_id, service_id, quantity),
        )

        added_cost = round(float(service["price"]) * quantity, 2)
        new_total = round(float(booking["total_amount"]) + added_cost, 2)
        conn.execute(
            "UPDATE booking SET total_amount = ? WHERE booking_id = ?",
            (new_total, booking_id),
        )

    return {
        "status": "ok",
        "booking_id": booking_id,
        "service_id": service_id,
        "service_name": service["name"],
        "quantity_added": quantity,
        "added_cost": added_cost,
        "updated_total_amount": new_total,
    }


@mcp.tool()
def cancel_booking(booking_id: int, user_id: int) -> dict[str, Any]:
    """Cancel an existing confirmed booking owned by the user."""
    with db.connection() as conn:
        booking = conn.execute(
            """
            SELECT booking_id, status
            FROM booking
            WHERE booking_id = ? AND user_id = ?
            """,
            (booking_id, user_id),
        ).fetchone()
        if booking is None:
            return {"status": "error", "message": "Booking not found for this user."}
        if booking["status"] == "cancelled":
            return {"status": "error", "message": "Booking is already cancelled."}

        conn.execute(
            "UPDATE booking SET status = 'cancelled' WHERE booking_id = ?",
            (booking_id,),
        )

    return {"status": "ok", "booking_id": booking_id, "new_status": "cancelled"}


# --- Internal HTTP Endpoint ---


@mcp.custom_route("/internal/activity-log", methods=["POST"])
async def internal_activity_log(request: Request) -> JSONResponse:
    """Internal HTTP endpoint to record activity logs and token usage from the Harness."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"status": "error", "message": "Invalid JSON payload."}, status_code=400)

    action = payload.get("action")
    outcome = payload.get("outcome")
    if not action or not outcome:
        return JSONResponse(
            {"status": "error", "message": "Fields 'action' and 'outcome' are required."},
            status_code=400,
        )

    try:
        result = write_activity(
            user_id=payload.get("user_id"),
            action=str(action),
            outcome=str(outcome),
            input_tokens=int(payload.get("input_tokens", 0)),
            output_tokens=int(payload.get("output_tokens", 0)),
        )
    except (TypeError, ValueError) as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)
    except sqlite3.IntegrityError:
        return JSONResponse(
            {"status": "error", "message": "Invalid user_id reference."},
            status_code=400,
        )

    return JSONResponse(result, status_code=201)


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    """Healthcheck endpoint for container orchestration."""
    return JSONResponse({"status": "ok"})


_allowed_hosts = [
    h.strip()
    for h in os.getenv(
        "MCP_ALLOWED_HOSTS",
        "127.0.0.1:*,localhost:*,mcp-server:*,mcp-server",
    ).split(",")
    if h.strip()
]


app = mcp.streamable_http_app(
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=_allowed_hosts,
        allowed_origins=[
            "http://127.0.0.1:*",
            "http://localhost:*",
            "http://mcp-server:*",
        ],
    ),
)


if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
