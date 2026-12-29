import json
from pathlib import Path
import re
from typing import Any

import pytest
from starlette.testclient import TestClient

from src.agent.harness import (
    AgentHarness,
    _coerce_arguments,
    _compact_tool_message_content,
    mcp_tools_to_openai,
)
from src.agent.i18n import load_locale
from src.agent.web import create_app, validate_and_normalize_email


SAMPLE_MCP_TOOLS = [
    {
        "name": "search_catalog",
        "description": "Return all available room categories and extra services.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "register_user",
        "description": "Register a new user.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "first_name": {"type": "string"},
                "last_name": {"type": "string"},
                "email": {"type": "string"},
                "password": {"type": "string"},
            },
            "required": ["first_name", "last_name", "email", "password"],
        },
    },
    {
        "name": "authenticate_user",
        "description": "Authenticate an existing user.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "email": {"type": "string"},
                "password": {"type": "string"},
            },
            "required": ["email", "password"],
        },
    },
    {
        "name": "check_availability",
        "description": "Check room availability.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "check_in_date": {"type": "string"},
                "check_out_date": {"type": "string"},
                "guests": {"type": "integer"},
            },
            "required": ["check_in_date", "check_out_date"],
        },
    },
    {
        "name": "create_booking",
        "description": "Create a booking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "integer"},
                "room_id": {"type": "integer"},
                "check_in_date": {"type": "string"},
                "check_out_date": {"type": "string"},
            },
            "required": ["user_id", "room_id", "check_in_date", "check_out_date"],
        },
    },
    {
        "name": "get_booking_status",
        "description": "Get bookings for a user.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "integer"},
                "booking_id": {"type": "integer"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "add_extra_service",
        "description": "Attach an extra service to a confirmed booking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "booking_id": {"type": "integer"},
                "user_id": {"type": "integer"},
                "service_id": {"type": "integer"},
                "quantity": {"type": "integer"},
            },
            "required": ["booking_id", "user_id", "service_id"],
        },
    },
    {
        "name": "cancel_booking",
        "description": "Cancel a booking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "booking_id": {"type": "integer"},
                "user_id": {"type": "integer"},
            },
            "required": ["booking_id", "user_id"],
        },
    },
    {
        "name": "delete_account",
        "description": "Delete a guest account.",
        "inputSchema": {
            "type": "object",
            "properties": {"user_id": {"type": "integer"}},
            "required": ["user_id"],
        },
    },
]


class FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeLLMClient:
    """Queue-backed fake OpenAI-compatible HTTP client."""

    def __init__(self, responses: list[dict[str, Any] | Exception]) -> None:
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    async def post(self, path: str, json: dict[str, Any]) -> FakeHTTPResponse:
        self.requests.append({"path": path, "json": json})
        if not self._responses:
            raise AssertionError("No fake LLM responses left in queue.")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeHTTPResponse(item)

    async def aclose(self) -> None:
        return None


class FakeMCPClient:
    """In-memory fake MCPClient recording tool invocations and activity logs."""

    def __init__(self) -> None:
        self.base_url = "http://fake-mcp:8000"
        self.tool_calls: list[tuple[str, dict[str, Any]]] = []
        self.activity_logs: list[dict[str, Any]] = []
        self._users: dict[str, dict[str, Any]] = {}
        self._bookings: list[dict[str, Any]] = []
        self._next_user_id = 7
        self._next_booking_id = 42

    async def list_tools(self) -> list[dict[str, Any]]:
        return SAMPLE_MCP_TOOLS

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args = dict(arguments or {})
        self.tool_calls.append((name, args))

        if name == "search_catalog":
            return {
                "status": "ok",
                "categories": [
                    {"category_id": 1, "name": "Classic Room Queen Bed", "base_rate": 380.0}
                ],
                "extra_services": [
                    {"service_id": 2, "name": "Aperitivo sulla Terrazza Lounge", "price": 45.0},
                    {
                        "service_id": 4,
                        "name": "Massaggio privato in Area Benessere SPA",
                        "price": 110.0,
                    },
                ],
            }

        if name == "register_user":
            email = args["email"].strip().lower()
            if email in self._users:
                return {"status": "error", "message": "An account with this email already exists."}
            user = {
                "user_id": self._next_user_id,
                "first_name": args["first_name"],
                "last_name": args["last_name"],
                "email": email,
                "phone": args.get("phone"),
            }
            self._next_user_id += 1
            self._users[email] = {"user": user, "password": args["password"]}
            return {"status": "ok", "user": user}

        if name == "authenticate_user":
            email = args["email"].strip().lower()
            record = self._users.get(email)
            if not record or record["password"] != args["password"]:
                return {"status": "error", "message": "Invalid email or password."}
            return {"status": "ok", "user": record["user"]}

        if name == "check_availability":
            return {
                "status": "ok",
                "check_in_date": args["check_in_date"],
                "check_out_date": args["check_out_date"],
                "nights": 2,
                "available_rooms": [
                    {
                        "room_id": 3,
                        "room_number": "103",
                        "category_name": "Classic Room King Bed",
                        "base_rate": 150.0,
                        "nights": 2,
                        "estimated_total": 300.0,
                    }
                ],
            }

        if name == "create_booking":
            booking = {
                "booking_id": self._next_booking_id,
                "user_id": args["user_id"],
                "room_id": args["room_id"],
                "room_number": "103",
                "category_name": "Classic Room King Bed",
                "check_in_date": args["check_in_date"],
                "check_out_date": args["check_out_date"],
                "nights": 2,
                "status": "confirmed",
                "total_amount": 300.0,
                "extra_services": [],
            }
            self._next_booking_id += 1
            self._bookings.append(booking)
            return {"status": "ok", "booking": booking}

        if name == "get_booking_status":
            user_bookings = [
                b for b in self._bookings if b["user_id"] == args["user_id"]
            ]
            if args.get("booking_id") is not None:
                user_bookings = [
                    b for b in user_bookings if b["booking_id"] == args["booking_id"]
                ]
            return {"status": "ok", "bookings": user_bookings}

        if name == "add_extra_service":
            return {
                "status": "ok",
                "booking_id": args["booking_id"],
                "service_id": args["service_id"],
                "service_name": "Massaggio privato in Area Benessere SPA",
                "quantity_added": args.get("quantity", 1),
                "added_cost": 110.0,
                "updated_total_amount": 410.0,
            }

        if name == "cancel_booking":
            for b in self._bookings:
                if b["booking_id"] == args["booking_id"] and b["user_id"] == args["user_id"]:
                    b["status"] = "cancelled"
                    return {"status": "ok", "booking_id": b["booking_id"], "new_status": "cancelled"}
            return {"status": "error", "message": "Booking not found for this user."}

        if name == "delete_account":
            has_confirmed = any(
                b["user_id"] == args["user_id"] and b["status"] == "confirmed"
                for b in self._bookings
            )
            if has_confirmed:
                return {
                    "status": "error",
                    "message": "Cannot delete account while confirmed bookings exist. Cancel them first.",
                }
            return {"status": "ok", "deleted_user_id": args["user_id"]}

        return {"status": "error", "message": f"Unknown tool: {name}"}

    async def log_activity(
        self,
        *,
        user_id: int | None,
        action: str,
        outcome: str,
        input_tokens: int,
        output_tokens: int,
    ) -> None:
        self.activity_logs.append(
            {
                "user_id": user_id,
                "action": action,
                "outcome": outcome,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            }
        )

    async def close(self) -> None:
        return None


def _llm_reply(
    *,
    content: str = "",
    tool_calls: list[dict[str, Any]] | None = None,
    prompt_tokens: int = 100,
    completion_tokens: int = 25,
) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {
        "choices": [{"message": msg}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
        },
    }


def _flatten_keys(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in obj.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(_flatten_keys(value, full_key))
        else:
            flat[full_key] = value
    return flat


def test_locale_files_key_and_placeholder_parity():
    it_flat = _flatten_keys(load_locale("it"))
    en_flat = _flatten_keys(load_locale("en"))
    assert set(it_flat.keys()) == set(en_flat.keys())

    placeholder_re = re.compile(r"\{(\w+)\}")
    for key, it_val in it_flat.items():
        en_val = en_flat[key]
        assert type(it_val) is type(en_val), f"Type mismatch on locale key {key}"
        if isinstance(it_val, str):
            assert set(placeholder_re.findall(it_val)) == set(
                placeholder_re.findall(en_val)
            ), f"Placeholder mismatch on locale key {key}"


def test_mcp_tools_to_openai_and_argument_coercion():
    openai_tools = mcp_tools_to_openai(SAMPLE_MCP_TOOLS)
    assert len(openai_tools) == 9
    assert openai_tools[0]["function"]["name"] == "search_catalog"

    schema = {
        "type": "object",
        "properties": {
            "room_id": {"type": "integer"},
            "price": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            "check_in_date": {"type": "string"},
            "check_out_date": {"type": "string"},
            "note": {"type": "string"},
        },
    }
    coerced_it = _coerce_arguments(
        {
            "room_id": "12",
            "price": "45.5",
            "check_in_date": "20/12/2026",
            "check_out_date": "23/12/2026",
            "note": "ok",
        },
        schema,
        language="it",
    )
    assert coerced_it == {
        "room_id": 12,
        "price": 45.5,
        "check_in_date": "2026-12-20",
        "check_out_date": "2026-12-23",
        "note": "ok",
    }

    coerced_en = _coerce_arguments(
        {"check_in_date": "12/20/2026", "check_out_date": "12/23/2026"},
        schema,
        language="en",
    )
    assert coerced_en == {"check_in_date": "2026-12-20", "check_out_date": "2026-12-23"}


def test_email_validation_offline():
    assert validate_and_normalize_email("Mario.Rossi@Example.COM") == "mario.rossi@example.com"
    assert validate_and_normalize_email("mario rossi@example.com") is None
    assert validate_and_normalize_email("mario@@example.com") is None
    assert validate_and_normalize_email("@example.com") is None
    assert validate_and_normalize_email("mario@localhost") is None


@pytest.mark.anyio
async def test_harness_blocks_unauthenticated_booking_and_hides_auth_tools(tmp_path: Path):
    fake_mcp = FakeMCPClient()
    fake_llm = FakeLLMClient(
        [
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "create_booking",
                            "arguments": '{"user_id": 1, "room_id": 3, "check_in_date": "2026-07-10", "check_out_date": "2026-07-12"}',
                        },
                    }
                ],
                prompt_tokens=120,
                completion_tokens=30,
            ),
            _llm_reply(
                content="Devi prima accedere o registrarti usando i pulsanti in alto.",
                prompt_tokens=150,
                completion_tokens=15,
            ),
        ]
    )
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )

    res = await harness.chat("sess-unauth", "Prenota la camera 3", language="it")

    exposed_tool_names = [
        t["function"]["name"] for t in fake_llm.requests[0]["json"]["tools"]
    ]
    assert "register_user" not in exposed_tool_names
    assert "authenticate_user" not in exposed_tool_names
    assert "create_booking" in exposed_tool_names

    assert fake_mcp.tool_calls == []
    assert res["pending_action"] is None
    assert res["tool_calls"][0]["name"] == "create_booking"
    assert res["tool_calls"][0]["status"] == "error"
    assert res["usage"] == {"input_tokens": 270, "output_tokens": 45}


@pytest.mark.anyio
async def test_harness_hitl_booking_checkout_confirm_deny_and_trace_log(tmp_path: Path):
    trace_file = tmp_path / "agent_trace.jsonl"
    fake_mcp = FakeMCPClient()
    fake_llm = FakeLLMClient(
        [
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_auth",
                        "type": "function",
                        "function": {
                            "name": "authenticate_user",
                            "arguments": '{"email": "anna@example.com", "password": "SecretPassword123"}',
                        },
                    }
                ],
                prompt_tokens=100,
                completion_tokens=20,
            ),
            _llm_reply(
                content="Usa il pulsante Accedi in alto.",
                prompt_tokens=120,
                completion_tokens=12,
            ),
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_book_1",
                        "type": "function",
                        "function": {
                            "name": "create_booking",
                            "arguments": '{"user_id": 999, "room_id": "3", "check_in_date": "01/08/2026", "check_out_date": "03/08/2026"}',
                        },
                    }
                ],
                prompt_tokens=300,
                completion_tokens=40,
            ),
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_book_2",
                        "type": "function",
                        "function": {
                            "name": "create_booking",
                            "arguments": '{"user_id": 999, "room_id": "3", "check_in_date": "01/08/2026", "check_out_date": "03/08/2026"}',
                        },
                    }
                ],
                prompt_tokens=310,
                completion_tokens=42,
            ),
        ]
    )
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=trace_file,
        llm_http_client=fake_llm,
    )

    blocked = await harness.chat("sess-1", "Accedi come anna@example.com", language="it")
    assert blocked["tool_calls"][0]["status"] == "error"
    assert blocked["tool_calls"][0]["arguments"]["password"] == "***"
    assert fake_mcp.tool_calls == []

    reg = await harness.register_user(
        "sess-1",
        first_name="Anna",
        last_name="Bianchi",
        email="anna@example.com",
        password="SecretPassword123",
    )
    assert reg["status"] == "ok"

    turn2 = await harness.chat("sess-1", "Prenota la camera 3", language="it")
    assert turn2["pending_action"] is not None
    assert turn2["pending_action"]["tool_name"] == "create_booking"
    assert turn2["pending_action"]["requires_payment_guarantee"] is True
    assert turn2["pending_action"]["summary"]["total_amount"] == 300.0
    assert not any(name == "create_booking" for name, _ in fake_mcp.tool_calls)

    denied = await harness.resolve_pending_action(
        "sess-1",
        action_id=turn2["pending_action"]["action_id"],
        decision="cancel",
        language="it",
    )
    assert denied["status"] == "cancelled"
    assert not any(name == "create_booking" for name, _ in fake_mcp.tool_calls)

    turn3 = await harness.chat("sess-1", "Ok prenota la camera 3", language="it")
    action_id = turn3["pending_action"]["action_id"]

    bad_card = await harness.resolve_pending_action(
        "sess-1",
        action_id=action_id,
        decision="confirm",
        payment_guarantee={"cardholder": "Anna", "card_number": "123", "expiry": "12/28", "cvv": "123"},
        language="it",
    )
    assert bad_card["status"] == "validation_error"
    assert not any(name == "create_booking" for name, _ in fake_mcp.tool_calls)

    confirmed = await harness.resolve_pending_action(
        "sess-1",
        action_id=action_id,
        decision="confirm",
        payment_guarantee={
            "cardholder": "Anna Bianchi",
            "card_number": "4242 4242 4242 4242",
            "expiry": "12/28",
            "cvv": "987",
        },
        language="it",
    )
    assert confirmed["status"] == "ok"
    assert "4242" in confirmed["reply"]
    assert fake_mcp.tool_calls[-1] == (
        "create_booking",
        {
            "user_id": 7,
            "room_id": 3,
            "check_in_date": "2026-08-01",
            "check_out_date": "2026-08-03",
        },
    )

    raw_trace = trace_file.read_text(encoding="utf-8")
    assert "SecretPassword123" not in raw_trace
    assert "4242 4242 4242 4242" not in raw_trace
    assert '"cvv": "987"' not in raw_trace
    events = [json.loads(line)["event"] for line in raw_trace.splitlines()]
    assert "hitl_requested" in events
    assert "hitl_denied" in events
    assert "hitl_confirmed" in events


@pytest.mark.anyio
async def test_bilingual_system_prompt_and_error_fallbacks(tmp_path: Path):
    fake_mcp = FakeMCPClient()
    fake_llm = FakeLLMClient(
        [
            RuntimeError("upstream down"),
            RuntimeError("upstream down"),
        ]
    )
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )

    res_it = await harness.chat("sess-it", "Ciao", language="it")
    assert "Si è verificato un errore" in res_it["reply"]
    assert "Accedi" in fake_llm.requests[0]["json"]["messages"][0]["content"]

    res_en = await harness.chat("sess-en", "Hello", language="en")
    assert "An error occurred" in res_en["reply"]
    assert "Sign in" in fake_llm.requests[1]["json"]["messages"][0]["content"]


def test_web_endpoints_locales_auth_bookings_account_chat_confirm_and_reset(tmp_path: Path):
    fake_mcp = FakeMCPClient()
    fake_llm = FakeLLMClient(
        [
            _llm_reply(content="Ciao! Come posso aiutarti?", prompt_tokens=50, completion_tokens=10),
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_b",
                        "type": "function",
                        "function": {
                            "name": "create_booking",
                            "arguments": '{"room_id": 3, "check_in_date": "2026-12-20", "check_out_date": "2026-12-22"}',
                        },
                    }
                ],
                prompt_tokens=90,
                completion_tokens=20,
            ),
        ]
    )
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )
    app = create_app(harness=harness)

    with TestClient(app) as client:
        index_res = client.get("/")
        assert index_res.status_code == 200
        assert "OpenConcierge" in index_res.text
        assert 'id="auth-modal"' in index_res.text
        assert 'id="bookings-modal"' in index_res.text
        assert 'id="delete-account-modal"' in index_res.text
        assert "/static/styles.css" in index_res.text
        assert "/static/app.js" in index_res.text

        css_res = client.get("/static/styles.css")
        assert css_res.status_code == 200
        assert "text/css" in css_res.headers["content-type"]

        js_res = client.get("/static/app.js")
        assert js_res.status_code == 200
        assert "javascript" in js_res.headers["content-type"]

        loc_it = client.get("/api/locales/it")
        assert loc_it.status_code == 200
        assert loc_it.json()["ui"]["login"] == "Accedi"

        loc_en = client.get("/api/locales/en")
        assert loc_en.status_code == 200
        assert loc_en.json()["ui"]["login"] == "Sign in"

        health_res = client.get("/health")
        assert health_res.status_code == 200
        assert health_res.json()["model"] == "qwen2.5:7b-cpu"

        assert client.get("/api/bookings?session_id=unknown&lang=en").status_code == 401
        assert client.delete("/api/auth/account?session_id=unknown&lang=en").status_code == 401

        bad_reg = client.post(
            "/api/auth/register",
            json={
                "first_name": "Mario",
                "last_name": "Rossi",
                "email": "mario rossi@example.com",
                "password": "Password123!",
                "lang": "en",
            },
        )
        assert bad_reg.status_code == 400
        assert "valid email" in bad_reg.json()["error"].lower()

        reg_res = client.post(
            "/api/auth/register",
            json={
                "first_name": "Mario",
                "last_name": "Rossi",
                "email": "Mario@Example.com",
                "password": "Password123!",
                "lang": "it",
            },
        )
        assert reg_res.status_code == 201
        session_id = reg_res.json()["session_id"]

        dup_res = client.post(
            "/api/auth/register",
            json={
                "first_name": "Mario",
                "last_name": "Rossi",
                "email": "mario@example.com",
                "password": "Password123!",
            },
        )
        assert dup_res.status_code == 409

        sess_res = client.get(f"/api/session?session_id={session_id}")
        assert sess_res.status_code == 200
        assert sess_res.json()["user"]["email"] == "mario@example.com"

        logout_res = client.post("/api/auth/logout", json={"session_id": session_id})
        assert logout_res.status_code == 200
        new_sid = logout_res.json()["session_id"]

        assert (
            client.post(
                "/api/auth/login",
                json={"session_id": new_sid, "email": "mario@example.com", "password": "wrong"},
            ).status_code
            == 401
        )
        login_res = client.post(
            "/api/auth/login",
            json={"session_id": new_sid, "email": "mario@example.com", "password": "Password123!"},
        )
        assert login_res.status_code == 200

        chat_res = client.post("/api/chat", json={"session_id": new_sid, "message": "Ciao", "lang": "it"})
        assert chat_res.status_code == 200
        assert chat_res.json()["reply"] == "Ciao! Come posso aiutarti?"

        book_chat = client.post(
            "/api/chat",
            json={"session_id": new_sid, "message": "Prenota la camera 3", "lang": "it"},
        )
        assert book_chat.status_code == 200
        pending = book_chat.json()["pending_action"]
        assert pending is not None

        confirm_res = client.post(
            "/api/confirm",
            json={
                "session_id": new_sid,
                "action_id": pending["action_id"],
                "decision": "confirm",
                "lang": "it",
                "payment_guarantee": {
                    "cardholder": "Mario Rossi",
                    "card_number": "4242 4242 4242 4242",
                    "expiry": "12/28",
                    "cvv": "123",
                },
            },
        )
        assert confirm_res.status_code == 200
        assert confirm_res.json()["status"] == "ok"

        bookings_res = client.get(f"/api/bookings?session_id={new_sid}&lang=it")
        assert bookings_res.status_code == 200
        bookings = bookings_res.json()["bookings"]
        assert len(bookings) == 1
        assert bookings[0]["status"] == "confirmed"

        blocked_del = client.delete(f"/api/auth/account?session_id={new_sid}&lang=it")
        assert blocked_del.status_code == 409

        fake_mcp._bookings[0]["status"] = "cancelled"
        ok_del = client.delete(f"/api/auth/account?session_id={new_sid}&lang=it")
        assert ok_del.status_code == 200
        assert ok_del.json()["user"] is None

        reset_res = client.post("/api/reset", json={"session_id": ok_del.json()["session_id"], "lang": "en"})
        assert reset_res.status_code == 200


@pytest.mark.anyio
async def test_auth_sync_prunes_stale_auth_errors_and_updates_history(tmp_path: Path):
    fake_mcp = FakeMCPClient()
    fake_llm = FakeLLMClient(
        [
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "create_booking",
                            "arguments": '{"room_id": 3, "check_in_date": "2027-03-10", "check_out_date": "2027-03-13"}',
                        },
                    }
                ]
            ),
            _llm_reply(content="Devi prima accedere o registrarti."),
            _llm_reply(content="Ecco le tue prenotazioni."),
        ]
    )
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )

    await harness.chat("sess-auth-sync", "Prenota la camera 103", language="it")
    reg = await harness.register_user(
        "sess-auth-sync",
        first_name="Mario",
        last_name="Rossi",
        email="mario@example.com",
        password="Password123!",
    )
    assert reg["status"] == "ok"

    session = harness.get_session("sess-auth-sync")
    assert session is not None
    assert not any(m.get("role") == "tool" for m in session.messages)
    assert any("Mario Rossi" in str(m.get("content", "")) for m in session.messages)

    await harness.chat("sess-auth-sync", "Qual è lo stato delle mie prenotazioni?", language="it")
    sent_messages = fake_llm.requests[-1]["json"]["messages"]
    assert all("Devi prima accedere" not in str(m.get("content", "")) for m in sent_messages)


@pytest.mark.anyio
async def test_add_extra_service_requires_catalog_lookup_and_valid_service_id(tmp_path: Path):
    fake_mcp = FakeMCPClient()
    fake_llm = FakeLLMClient(
        [
            # Step 1: model guesses service_id=2 after reset without consulting catalog
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_guess",
                        "type": "function",
                        "function": {
                            "name": "add_extra_service",
                            "arguments": '{"booking_id": 42, "service_id": 2, "quantity": 1}',
                        },
                    }
                ]
            ),
            # Step 2: after receiving real catalog in error payload, model selects service_id=4
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_fixed",
                        "type": "function",
                        "function": {
                            "name": "add_extra_service",
                            "arguments": '{"booking_id": 42, "service_id": 4, "quantity": 1}',
                        },
                    }
                ]
            ),
            # Second turn: invalid service_id is rejected even after catalog was consulted
            _llm_reply(
                tool_calls=[
                    {
                        "id": "call_invalid",
                        "type": "function",
                        "function": {
                            "name": "add_extra_service",
                            "arguments": '{"booking_id": 42, "service_id": 99, "quantity": 1}',
                        },
                    }
                ]
            ),
            _llm_reply(content="Servizio non trovato."),
        ]
    )
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )
    await harness.register_user(
        "sess-extra",
        first_name="Mario",
        last_name="Rossi",
        email="mario@example.com",
        password="Password123!",
    )

    res = await harness.chat("sess-extra", "Aggiungi la SPA alla prenotazione 42", language="it")
    assert res["pending_action"] is not None
    assert res["pending_action"]["tool_name"] == "add_extra_service"
    assert res["pending_action"]["summary"]["service_id"] == 4
    assert "SPA" in res["pending_action"]["summary"]["service_name"]
    assert res["tool_calls"][0]["status"] == "error"
    assert res["tool_calls"][1]["status"] == "pending_confirmation"

    res_bad = await harness.chat("sess-extra", "Aggiungi il servizio 99", language="it")
    assert res_bad["pending_action"] is None
    assert res_bad["tool_calls"][0]["status"] == "error"


def test_search_catalog_compaction_preserves_extra_services():
    payload = json.dumps(
        {
            "status": "ok",
            "categories": [{"category_id": i, "description": "x" * 100} for i in range(9)],
            "extra_services": [
                {"service_id": 4, "name": "Massaggio privato in Area Benessere SPA", "price": 110.0}
            ],
        }
    )
    compacted = _compact_tool_message_content("search_catalog", payload, max_chars=300)
    parsed = json.loads(compacted)
    assert parsed["compacted"] is True
    assert parsed["extra_services"] == [
        {"service_id": 4, "name": "Massaggio privato in Area Benessere SPA", "price": 110.0}
    ]
    assert _compact_tool_message_content("search_catalog", compacted, max_chars=300) == compacted


@pytest.mark.anyio
async def test_harness_stops_at_max_steps(tmp_path: Path):
    fake_mcp = FakeMCPClient()
    loop_reply = _llm_reply(
        tool_calls=[
            {
                "id": "call_loop",
                "type": "function",
                "function": {"name": "search_catalog", "arguments": "{}"},
            }
        ],
        prompt_tokens=50,
        completion_tokens=10,
    )
    fake_llm = FakeLLMClient([loop_reply, loop_reply])
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        max_steps=2,
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )

    res = await harness.chat("sess-max-steps", "Mostrami il catalogo", language="it")
    assert "numero massimo di passaggi" in res["reply"]
    assert len(res["tool_calls"]) == 2
    assert fake_mcp.activity_logs[-1]["outcome"] == "error"


@pytest.mark.anyio
async def test_harness_handles_unreachable_mcp_server(tmp_path: Path):
    class BrokenMCPClient(FakeMCPClient):
        async def list_tools(self) -> list[dict[str, Any]]:
            raise RuntimeError("MCP connection refused")

    fake_mcp = BrokenMCPClient()
    fake_llm = FakeLLMClient([])
    harness = AgentHarness(
        fake_mcp,
        llm_model="qwen2.5:7b-cpu",
        trace_log_path=tmp_path / "trace.jsonl",
        llm_http_client=fake_llm,
    )

    res = await harness.chat("sess-mcp-down", "Ciao", language="it")
    assert "MCP connection refused" in res["reply"]
    assert fake_mcp.activity_logs[-1]["outcome"] == "error"
