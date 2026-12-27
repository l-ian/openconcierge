import sqlite3
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from src.db import database as database_mod
from src.db import seed as seed_mod
from src.mcp import server as server_mod


MCP_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


@pytest.fixture(scope="module")
def mcp_client():
    """Start the Starlette/MCP lifespan once per test module."""
    with TestClient(server_mod.app, base_url="http://127.0.0.1:8000") as client:
        yield client


@pytest.fixture()
def test_env(
    mcp_client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Provide an isolated, seeded SQLite database for each test."""
    db_file = tmp_path / "test_openconcierge.db"

    def _get_test_connection() -> sqlite3.Connection:
        conn = sqlite3.connect(db_file)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    monkeypatch.setattr(database_mod, "DB_PATH", str(db_file))
    monkeypatch.setattr(database_mod, "get_connection", _get_test_connection)
    monkeypatch.setattr(seed_mod, "get_connection", _get_test_connection)
    monkeypatch.setattr(server_mod, "get_connection", _get_test_connection)
    monkeypatch.setattr(server_mod.db, "db_path", str(db_file))

    seed_mod.seed_db()
    yield mcp_client, db_file


def mcp_request(
    client: TestClient,
    method: str,
    params: dict[str, Any] | None = None,
    request_id: int = 1,
) -> dict[str, Any]:
    """Send a JSON-RPC request to the /mcp endpoint and return the parsed payload."""
    response = client.post(
        "/mcp",
        headers=MCP_HEADERS,
        json={
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": params or {},
        },
    )
    assert response.status_code == 200
    return response.json()


def call_tool(
    client: TestClient,
    name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke an MCP tool and return its structuredContent dictionary."""
    payload = mcp_request(
        client,
        method="tools/call",
        params={"name": name, "arguments": arguments or {}},
    )
    assert "result" in payload
    assert payload["result"]["isError"] is False
    return payload["result"]["structuredContent"]


def _register_sample_user(
    client: TestClient,
    email: str = "mario.rossi@example.com",
    password: str = "PasswordSicura123!",
) -> int:
    res = call_tool(
        client,
        "register_user",
        {
            "first_name": "Mario",
            "last_name": "Rossi",
            "email": email,
            "password": password,
            "phone": "+39 081 000000",
        },
    )
    assert res["status"] == "ok"
    return int(res["user"]["user_id"])


def test_list_tools_exposes_all_nine_tools(test_env):
    client, _ = test_env
    payload = mcp_request(client, method="tools/list")
    tool_names = {tool["name"] for tool in payload["result"]["tools"]}
    assert tool_names == {
        "search_catalog",
        "check_availability",
        "register_user",
        "authenticate_user",
        "delete_account",
        "create_booking",
        "get_booking_status",
        "add_extra_service",
        "cancel_booking",
    }


def test_search_catalog_returns_seeded_data(test_env):
    client, _ = test_env
    res = call_tool(client, "search_catalog")
    assert res["status"] == "ok"
    assert len(res["categories"]) == 9
    assert len(res["extra_services"]) == 6


def test_user_registration_and_authentication(test_env):
    client, _ = test_env
    user_id = _register_sample_user(client)
    assert user_id == 1

    # Duplicate email (different case/whitespace) must fail
    dup = call_tool(
        client,
        "register_user",
        {
            "first_name": "Mario",
            "last_name": "Rossi",
            "email": "  MARIO.ROSSI@EXAMPLE.COM ",
            "password": "AnotherPassword!",
        },
    )
    assert dup["status"] == "error"

    # Valid authentication succeeds and does not expose password_hash
    auth_ok = call_tool(
        client,
        "authenticate_user",
        {"email": "mario.rossi@example.com", "password": "PasswordSicura123!"},
    )
    assert auth_ok["status"] == "ok"
    assert auth_ok["user"]["user_id"] == user_id
    assert "password_hash" not in auth_ok["user"]

    # Wrong password must fail
    auth_fail = call_tool(
        client,
        "authenticate_user",
        {"email": "mario.rossi@example.com", "password": "WrongPassword"},
    )
    assert auth_fail["status"] == "error"


def test_availability_and_booking_overlap_boundaries(test_env):
    client, _ = test_env
    user_id = _register_sample_user(client)

    # Validation checks
    bad_dates = call_tool(
        client,
        "check_availability",
        {"check_in_date": "2026-07-10", "check_out_date": "2026-07-10", "guests": 2},
    )
    assert bad_dates["status"] == "error"

    bad_guests = call_tool(
        client,
        "check_availability",
        {"check_in_date": "2026-07-10", "check_out_date": "2026-07-12", "guests": 0},
    )
    assert bad_guests["status"] == "error"

    # Filter for 3 guests: only Junior Suite (401, 402) and Presidential Suite (701)
    avail_3 = call_tool(
        client,
        "check_availability",
        {"check_in_date": "2026-07-10", "check_out_date": "2026-07-12", "guests": 3},
    )
    assert avail_3["status"] == "ok"
    assert avail_3["nights"] == 2
    assert {r["room_number"] for r in avail_3["available_rooms"]} == {"401", "402", "701"}

    room = avail_3["available_rooms"][0]
    room_id = room["room_id"]
    expected_total = round(room["base_rate"] * 2, 2)

    # Create confirmed booking (July 10 -> July 12)
    booking = call_tool(
        client,
        "create_booking",
        {
            "user_id": user_id,
            "room_id": room_id,
            "check_in_date": "2026-07-10",
            "check_out_date": "2026-07-12",
        },
    )
    assert booking["status"] == "ok"
    assert booking["booking"]["total_amount"] == expected_total

    # Overlapping booking (July 11 -> July 13) must fail
    overlap = call_tool(
        client,
        "create_booking",
        {
            "user_id": user_id,
            "room_id": room_id,
            "check_in_date": "2026-07-11",
            "check_out_date": "2026-07-13",
        },
    )
    assert overlap["status"] == "error"

    # Adjacent booking (July 12 -> July 14) must succeed
    adjacent = call_tool(
        client,
        "create_booking",
        {
            "user_id": user_id,
            "room_id": room_id,
            "check_in_date": "2026-07-12",
            "check_out_date": "2026-07-14",
        },
    )
    assert adjacent["status"] == "ok"


def test_extra_services_accumulation_and_ownership(test_env):
    client, _ = test_env
    user_id = _register_sample_user(client, email="owner@example.com")
    other_user_id = _register_sample_user(client, email="other@example.com")

    catalog = call_tool(client, "search_catalog")
    service = catalog["extra_services"][0]
    service_id = service["service_id"]
    service_price = float(service["price"])

    avail = call_tool(
        client,
        "check_availability",
        {"check_in_date": "2026-08-01", "check_out_date": "2026-08-03", "guests": 2},
    )
    room = avail["available_rooms"][0]
    booking = call_tool(
        client,
        "create_booking",
        {
            "user_id": user_id,
            "room_id": room["room_id"],
            "check_in_date": "2026-08-01",
            "check_out_date": "2026-08-03",
        },
    )["booking"]
    booking_id = booking["booking_id"]
    initial_total = float(booking["total_amount"])

    # Another user cannot modify this booking
    forbidden = call_tool(
        client,
        "add_extra_service",
        {
            "booking_id": booking_id,
            "user_id": other_user_id,
            "service_id": service_id,
            "quantity": 1,
        },
    )
    assert forbidden["status"] == "error"

    # Add service twice to verify ON CONFLICT quantity accumulation
    first_add = call_tool(
        client,
        "add_extra_service",
        {
            "booking_id": booking_id,
            "user_id": user_id,
            "service_id": service_id,
            "quantity": 1,
        },
    )
    assert first_add["status"] == "ok"
    assert first_add["updated_total_amount"] == round(initial_total + service_price, 2)

    second_add = call_tool(
        client,
        "add_extra_service",
        {
            "booking_id": booking_id,
            "user_id": user_id,
            "service_id": service_id,
            "quantity": 2,
        },
    )
    assert second_add["status"] == "ok"
    assert second_add["updated_total_amount"] == round(initial_total + service_price * 3, 2)

    # Verify booking status includes nightly_rate, nights, and accumulated extra service quantity
    status = call_tool(
        client,
        "get_booking_status",
        {"user_id": user_id, "booking_id": booking_id},
    )
    assert status["status"] == "ok"
    assert status["bookings"][0]["nightly_rate"] == float(room["base_rate"])
    assert status["bookings"][0]["nights"] == 2
    attached = status["bookings"][0]["extra_services"]
    assert len(attached) == 1
    assert attached[0]["service_id"] == service_id
    assert attached[0]["quantity"] == 3


def test_cancel_booking_delete_account_and_activity_log_retention(test_env):
    client, db_file = test_env
    user_id = _register_sample_user(client)

    # Invalid activity log payload returns HTTP 400
    bad_log = client.post("/internal/activity-log", json={"user_id": user_id})
    assert bad_log.status_code == 400

    # Valid activity log returns HTTP 201
    ok_log = client.post(
        "/internal/activity-log",
        json={
            "user_id": user_id,
            "action": "create_booking",
            "outcome": "success",
            "input_tokens": 210,
            "output_tokens": 85,
        },
    )
    assert ok_log.status_code == 201
    log_id = ok_log.json()["log_id"]

    # Create a confirmed booking
    avail = call_tool(
        client,
        "check_availability",
        {"check_in_date": "2026-09-10", "check_out_date": "2026-09-12", "guests": 2},
    )
    room_id = avail["available_rooms"][0]["room_id"]
    booking_id = call_tool(
        client,
        "create_booking",
        {
            "user_id": user_id,
            "room_id": room_id,
            "check_in_date": "2026-09-10",
            "check_out_date": "2026-09-12",
        },
    )["booking"]["booking_id"]

    # Account deletion must be blocked while a confirmed booking exists
    blocked_delete = call_tool(client, "delete_account", {"user_id": user_id})
    assert blocked_delete["status"] == "error"

    # Cancel booking
    cancelled = call_tool(
        client,
        "cancel_booking",
        {"booking_id": booking_id, "user_id": user_id},
    )
    assert cancelled["status"] == "ok"
    assert cancelled["new_status"] == "cancelled"

    # Re-cancelling must fail
    re_cancel = call_tool(
        client,
        "cancel_booking",
        {"booking_id": booking_id, "user_id": user_id},
    )
    assert re_cancel["status"] == "error"

    # Room must be available again after cancellation
    avail_after = call_tool(
        client,
        "check_availability",
        {"check_in_date": "2026-09-10", "check_out_date": "2026-09-12", "guests": 2},
    )
    assert room_id in {r["room_id"] for r in avail_after["available_rooms"]}

    # Account deletion now succeeds
    deleted = call_tool(client, "delete_account", {"user_id": user_id})
    assert deleted["status"] == "ok"
    assert deleted["deleted_user_id"] == user_id

    # Verify ON DELETE SET NULL preserved the activity log
    conn = sqlite3.connect(db_file)
    log_row = conn.execute(
        "SELECT user_id, requested_action, input_tokens, output_tokens FROM activity_log WHERE log_id = ?",
        (log_id,),
    ).fetchone()
    user_count = conn.execute("SELECT COUNT(*) FROM user").fetchone()[0]
    booking_count = conn.execute("SELECT COUNT(*) FROM booking").fetchone()[0]
    conn.close()

    assert user_count == 0
    assert booking_count == 0
    assert log_row == (None, "create_booking", 210, 85)
