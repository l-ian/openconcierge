from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
from typing import Any
import uuid

import httpx2

from src.agent.i18n import normalize_language, t
from src.agent.mcp_client import MCPClient

logger = logging.getLogger(__name__)

DIRECT_AUTH_TOOLS = {
    "register_user",
    "authenticate_user",
}

AUTH_REQUIRED_TOOLS = {
    "create_booking",
    "get_booking_status",
    "add_extra_service",
    "cancel_booking",
    "delete_account",
}

# Write tools guarded by explicit human-in-the-loop confirmation before execution
WRITE_TOOLS = {
    "create_booking",
    "add_extra_service",
    "cancel_booking",
    "delete_account",
}

# Match <think>...</think> blocks emitted by reasoning models so they can be stripped
THINK_TAG_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL)
# MCP tool parameters whose values should be normalized to ISO YYYY-MM-DD
DATE_PARAM_NAMES = {
    "check_in_date",
    "check_out_date",
    "check_in",
    "check_out",
    "start_date",
    "end_date",
    "date",
}

HOTEL_NAME = "Grand Hotel Partenope"
GUARANTEE_PREAUTH_PERCENT = 30


# Normalize guest-facing or locale-formatted dates to ISO YYYY-MM-DD before
# passing arguments to MCP tools, prioritizing DD/MM/YYYY for Italian and
# MM/DD/YYYY for English.
def _normalize_date_for_tool(value: str, language: str = "it") -> str:
    """Convert locale-formatted date strings to ISO YYYY-MM-DD for MCP tools."""
    stripped = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", stripped):
        return stripped
    formats = (
        ("%m/%d/%Y", "%m-%d-%Y", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y")
        if normalize_language(language) == "en"
        else ("%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y")
    )
    for fmt in formats:
        try:
            return datetime.strptime(stripped, fmt).date().isoformat()
        except ValueError:
            continue
    return value


def _format_date_for_user(iso_date: str, language: str = "it") -> str:
    """Format an ISO YYYY-MM-DD date string for display in the active UI language."""
    try:
        parsed = date.fromisoformat(iso_date)
    except (TypeError, ValueError):
        return str(iso_date)
    return parsed.strftime("%m/%d/%Y" if normalize_language(language) == "en" else "%d/%m/%Y")


def _validate_demo_card(
    payment_guarantee: dict[str, Any] | None,
    language: str,
) -> tuple[bool, str]:
    """Validate simulated guarantee card fields without persisting sensitive data."""
    lang = normalize_language(language)
    if not isinstance(payment_guarantee, dict):
        return False, t(lang, "harness.card_missing")

    cardholder = str(payment_guarantee.get("cardholder", "")).strip()
    digits = re.sub(r"[\s-]+", "", str(payment_guarantee.get("card_number", "")))
    expiry = str(payment_guarantee.get("expiry", "")).strip()
    cvv = str(payment_guarantee.get("cvv", "")).strip()

    if len(cardholder) < 2:
        return False, t(lang, "harness.card_invalid_holder")
    if not re.fullmatch(r"\d{16}", digits):
        return False, t(lang, "harness.card_invalid_number")
    if not re.fullmatch(r"(0[1-9]|1[0-2])/\d{2}", expiry):
        return False, t(lang, "harness.card_invalid_expiry")
    if not re.fullmatch(r"\d{3,4}", cvv):
        return False, t(lang, "harness.card_invalid_cvv")

    return True, digits[-4:]


@dataclass
class AgentSession:
    """In-memory state for a single chat session."""

    session_id: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    user: dict[str, Any] | None = None
    language: str = "it"
    pending_action: dict[str, Any] | None = None
    catalog_consulted: bool = False


def mcp_tools_to_openai(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert MCP tools/list entries into OpenAI function-calling schema."""
    converted: list[dict[str, Any]] = []
    for tool in tools:
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": schema,
                },
            }
        )
    return converted


def _coerce_arguments(
    arguments: dict[str, Any],
    input_schema: dict[str, Any] | None,
    language: str = "it",
) -> dict[str, Any]:
    """Coerce stringified ints/floats and normalize date strings for MCP tools."""
    if not isinstance(arguments, dict):
        return arguments

    props = input_schema.get("properties", {}) if isinstance(input_schema, dict) else {}
    coerced = dict(arguments)
    for key, value in list(coerced.items()):
        if value is None:
            continue

        if isinstance(value, str):
            stripped = value.strip()
            if key in DATE_PARAM_NAMES:
                coerced[key] = _normalize_date_for_tool(stripped, language=language)
                continue

            if key in props:
                prop = props[key]
                expected_types = set()
                if isinstance(prop.get("type"), str):
                    expected_types.add(prop["type"])
                for sub in prop.get("anyOf", []):
                    if isinstance(sub, dict) and isinstance(sub.get("type"), str):
                        expected_types.add(sub["type"])

                if "integer" in expected_types and re.fullmatch(r"-?\d+", stripped):
                    coerced[key] = int(stripped)
                elif "number" in expected_types:
                    try:
                        coerced[key] = float(stripped)
                    except ValueError:
                        pass
    return coerced


def _sanitize_for_ui(arguments: dict[str, Any]) -> dict[str, Any]:
    """Mask sensitive fields before returning tool traces or writing structured logs."""
    sanitized = dict(arguments)
    for secret_key in ("password", "card_number", "cvv"):
        if secret_key in sanitized:
            sanitized[secret_key] = "***"
    return sanitized


def _strip_thinking(text: str) -> str:
    """Remove <think>...</think> blocks if a reasoning model emits them."""
    return THINK_TAG_RE.sub("", text).strip()


def _compact_tool_message_content(
    tool_name: str,
    content: str,
    max_chars: int = 300,
) -> str:
    """Replace oversized tool payloads from completed turns with a compact JSON placeholder."""
    if len(content) <= max_chars:
        return content

    status: str | None = None
    extra_services_summary: list[dict[str, Any]] | None = None
    try:
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            if parsed.get("compacted") is True:
                return content
            if isinstance(parsed.get("status"), str):
                status = parsed["status"]
            if (
                tool_name == "search_catalog"
                and status == "ok"
                and isinstance(parsed.get("extra_services"), list)
            ):
                extra_services_summary = [
                    {
                        "service_id": s.get("service_id"),
                        "name": s.get("name"),
                        "price": s.get("price"),
                    }
                    for s in parsed["extra_services"]
                    if isinstance(s, dict)
                ]
    except json.JSONDecodeError:
        pass

    summary: dict[str, Any] = {
        "compacted": True,
        "tool": tool_name,
        "note": (
            f"Previous {tool_name} output ({len(content)} chars) was compacted to keep "
            "context small. Re-run the tool if you need fresh details."
        ),
    }
    if status is not None:
        summary["status"] = status
    if extra_services_summary is not None:
        summary["extra_services"] = extra_services_summary
    return json.dumps(summary, ensure_ascii=False)


class AgentHarness:
    """Orchestrate conversation state, LLM tool-calling loop, HITL confirmations, and logging."""

    def __init__(
        self,
        mcp_client: MCPClient,
        *,
        llm_base_url: str | None = None,
        llm_model: str | None = None,
        llm_api_key: str | None = None,
        llm_timeout: float | None = None,
        llm_max_tokens: int | None = None,
        max_steps: int = 6,
        max_tool_history_chars: int = 300,
        disable_thinking: bool | None = None,
        trace_log_path: str | Path | None = None,
        llm_http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.mcp = mcp_client
        self.llm_base_url = (
            llm_base_url or os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
        ).rstrip("/")
        self.llm_model = llm_model or os.getenv("LLM_MODEL", "qwen2.5:7b-cpu")
        self.llm_api_key = llm_api_key or os.getenv("LLM_API_KEY", "ollama")
        self.max_steps = max_steps
        self.max_tool_history_chars = max_tool_history_chars
        if disable_thinking is None:
            disable_thinking = os.getenv("LLM_DISABLE_THINKING", "false").lower() in {
                "1",
                "true",
                "yes",
            }
        self.disable_thinking = disable_thinking

        if llm_max_tokens is None:
            raw_max_tokens = os.getenv("LLM_MAX_TOKENS", "1536").strip()
            if raw_max_tokens:
                try:
                    parsed_max = int(raw_max_tokens)
                except ValueError:
                    parsed_max = 1536
                llm_max_tokens = parsed_max if parsed_max > 0 else None
        self.llm_max_tokens = (
            llm_max_tokens if (llm_max_tokens and llm_max_tokens > 0) else None
        )

        # Structured step-by-step JSONL log path (set AGENT_TRACE_LOG="" to disable)
        if trace_log_path is None:
            env_log = os.getenv("AGENT_TRACE_LOG", "logs/agent_trace.jsonl").strip()
            self.trace_log_path: Path | None = Path(env_log) if env_log else None
        elif str(trace_log_path).strip():
            self.trace_log_path = Path(trace_log_path)
        else:
            self.trace_log_path = None

        timeout = llm_timeout or float(os.getenv("LLM_TIMEOUT", "600"))
        self._owns_llm_client = llm_http_client is None
        self._llm_client = llm_http_client or httpx2.AsyncClient(
            base_url=self.llm_base_url,
            timeout=httpx2.Timeout(timeout),
            headers={"Authorization": f"Bearer {self.llm_api_key}"},
        )

        self._sessions: dict[str, AgentSession] = {}
        self._mcp_tools: list[dict[str, Any]] = []
        self._openai_tools: list[dict[str, Any]] = []
        self._tool_schemas: dict[str, dict[str, Any]] = {}

    async def close(self) -> None:
        if self._owns_llm_client:
            await self._llm_client.aclose()

    def _write_trace(self, event: str, session: AgentSession | None = None, **fields: Any) -> None:
        """Append a structured JSONL record for every harness step without exposing secrets."""
        if self.trace_log_path is None:
            return
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "model": self.llm_model,
        }
        if session is not None:
            record["session_id"] = session.session_id
            record["user_id"] = int(session.user["user_id"]) if session.user else None
            record["language"] = session.language
        record.update(fields)
        try:
            self.trace_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.trace_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.warning("Failed to write structured trace log: %s", exc)

    def get_or_create_session(self, session_id: str) -> AgentSession:
        if session_id not in self._sessions:
            self._sessions[session_id] = AgentSession(session_id=session_id)
        return self._sessions[session_id]

    def get_session(self, session_id: str) -> AgentSession | None:
        return self._sessions.get(session_id)

    def get_session_user(self, session_id: str) -> dict[str, Any] | None:
        session = self._sessions.get(session_id)
        return session.user if session else None

    def get_pending_action(self, session_id: str) -> dict[str, Any] | None:
        session = self._sessions.get(session_id)
        return session.pending_action if session else None

    def reset_session(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def _compact_session_tool_outputs(self, session: AgentSession) -> None:
        """Compact bulky tool results once the turn completes so subsequent turns stay lean."""
        for msg in session.messages:
            if msg.get("role") != "tool":
                continue
            content = str(msg.get("content") or "")
            if len(content) > self.max_tool_history_chars:
                msg["content"] = _compact_tool_message_content(
                    str(msg.get("name") or "tool"),
                    content,
                    max_chars=self.max_tool_history_chars,
                )

    @staticmethod
    def _is_auth_error_tool_msg(msg: dict[str, Any]) -> bool:
        if msg.get("role") != "tool":
            return False
        try:
            parsed = json.loads(str(msg.get("content") or ""))
        except json.JSONDecodeError:
            return False
        return (
            isinstance(parsed, dict)
            and parsed.get("status") == "error"
            and parsed.get("code") in {"auth_required", "direct_auth_blocked"}
        )

    def _on_user_authenticated(self, session: AgentSession) -> None:
        """Prune stale pre-login auth error cycles and record authenticated state in history."""
        if not session.user:
            return

        cleaned: list[dict[str, Any]] = []
        msgs = session.messages
        i = 0
        while i < len(msgs):
            msg = msgs[i]
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                j = i + 1
                while j < len(msgs) and msgs[j].get("role") == "tool":
                    j += 1
                if any(self._is_auth_error_tool_msg(m) for m in msgs[i + 1 : j]):
                    i = j
                    if (
                        i < len(msgs)
                        and msgs[i].get("role") == "assistant"
                        and not msgs[i].get("tool_calls")
                    ):
                        i += 1
                    continue
            cleaned.append(msg)
            i += 1

        session.messages = cleaned
        if session.messages:
            full_name = (
                f"{session.user.get('first_name', '')} {session.user.get('last_name', '')}"
            ).strip()
            notice = t(
                session.language,
                "harness.auth_state_synced",
                name=full_name,
                user_id=int(session.user["user_id"]),
            )
            session.messages.append({"role": "assistant", "content": notice})

    async def register_user(
        self,
        session_id: str,
        *,
        first_name: str,
        last_name: str,
        email: str,
        password: str,
        phone: str | None = None,
    ) -> dict[str, Any]:
        """Register a guest directly via MCP and bind the created profile to the session."""
        args: dict[str, Any] = {
            "first_name": first_name.strip(),
            "last_name": last_name.strip(),
            "email": email.strip(),
            "password": password,
        }
        if phone and phone.strip():
            args["phone"] = phone.strip()

        result = await self.mcp.call_tool("register_user", args)
        user_id: int | None = None
        outcome = "error"
        session = self.get_or_create_session(session_id)

        if result.get("status") == "ok" and isinstance(result.get("user"), dict):
            session.user = result["user"]
            user_id = int(session.user["user_id"])
            outcome = "success"
            self._on_user_authenticated(session)

        self._write_trace(
            "direct_auth",
            session,
            tool_name="register_user",
            arguments=_sanitize_for_ui(args),
            outcome=outcome,
        )
        await self.mcp.log_activity(
            user_id=user_id,
            action="register_user",
            outcome=outcome,
            input_tokens=0,
            output_tokens=0,
        )
        return result

    async def authenticate_user(
        self,
        session_id: str,
        *,
        email: str,
        password: str,
    ) -> dict[str, Any]:
        """Authenticate a guest directly via MCP and bind the user profile to the session."""
        args = {"email": email.strip(), "password": password}
        result = await self.mcp.call_tool("authenticate_user", args)
        user_id: int | None = None
        outcome = "error"
        session = self.get_or_create_session(session_id)

        if result.get("status") == "ok" and isinstance(result.get("user"), dict):
            session.user = result["user"]
            user_id = int(session.user["user_id"])
            outcome = "success"
            self._on_user_authenticated(session)

        self._write_trace(
            "direct_auth",
            session,
            tool_name="authenticate_user",
            arguments=_sanitize_for_ui(args),
            outcome=outcome,
        )
        await self.mcp.log_activity(
            user_id=user_id,
            action="authenticate_user",
            outcome=outcome,
            input_tokens=0,
            output_tokens=0,
        )
        return result

    async def logout(self, session_id: str) -> None:
        """Clear authentication state and conversation history for the session."""
        session = self._sessions.pop(session_id, None)
        if session and session.user:
            self._write_trace("logout", session, outcome="success")
            await self.mcp.log_activity(
                user_id=int(session.user["user_id"]),
                action="logout",
                outcome="success",
                input_tokens=0,
                output_tokens=0,
            )

    async def get_user_bookings(self, session_id: str) -> dict[str, Any]:
        """Retrieve all bookings for the authenticated session user via MCP."""
        session = self._sessions.get(session_id)
        if not session or not session.user:
            return {"status": "error", "code": "unauthenticated", "message": "Authentication required."}

        user_id = int(session.user["user_id"])
        result = await self.mcp.call_tool("get_booking_status", {"user_id": user_id})
        outcome = "success" if result.get("status") == "ok" else "error"
        self._write_trace(
            "direct_read",
            session,
            tool_name="get_booking_status",
            arguments={"user_id": user_id},
            outcome=outcome,
        )
        await self.mcp.log_activity(
            user_id=user_id,
            action="get_booking_status",
            outcome=outcome,
            input_tokens=0,
            output_tokens=0,
        )
        return result

    async def delete_user_account(self, session_id: str) -> dict[str, Any]:
        """Delete the authenticated guest's account directly via MCP (UI confirmation modal)."""
        session = self._sessions.get(session_id)
        if not session or not session.user:
            return {"status": "error", "code": "unauthenticated", "message": "Authentication required."}

        user_id = int(session.user["user_id"])
        result = await self.mcp.call_tool("delete_account", {"user_id": user_id})
        outcome = "success" if result.get("status") == "ok" else "error"
        self._write_trace(
            "direct_account_delete",
            session,
            tool_name="delete_account",
            arguments={"user_id": user_id},
            outcome=outcome,
            result_message=result.get("message"),
        )
        if outcome == "success":
            session.user = None
            session.pending_action = None
            session.messages.clear()
            session.catalog_consulted = False

        await self.mcp.log_activity(
            user_id=None if outcome == "success" else user_id,
            action="delete_account",
            outcome=outcome,
            input_tokens=0,
            output_tokens=0,
        )
        return result

    async def _ensure_tools_loaded(self) -> None:
        if not self._mcp_tools:
            self._mcp_tools = await self.mcp.list_tools()
            llm_tools = [
                tool
                for tool in self._mcp_tools
                if tool.get("name") not in DIRECT_AUTH_TOOLS
            ]
            self._openai_tools = mcp_tools_to_openai(llm_tools)
            self._tool_schemas = {
                tool["name"]: tool.get("inputSchema", {}) for tool in self._mcp_tools
            }

    def _build_system_prompt(self, session: AgentSession) -> str:
        lang = normalize_language(session.language)
        today_obj = date.today()
        today_iso = today_obj.isoformat()
        today_display = _format_date_for_user(today_iso, lang)

        if session.user:
            auth_context = (
                f"Authenticated user: user_id={session.user['user_id']}, "
                f"name={session.user.get('first_name', '')} {session.user.get('last_name', '')}, "
                f"email={session.user.get('email', '')}."
            )
        else:
            auth_context = "Authenticated user: None (guest not logged in)."

        lang_name = t(lang, "meta.language_name")
        date_fmt = t(lang, "meta.date_format_example")
        auth_buttons = t(lang, "meta.auth_buttons")
        bookings_button = t(lang, "meta.bookings_button")
        delete_button = t(lang, "meta.delete_button")

        no_think_directive = "\n/no_think" if self.disable_thinking else ""
        return (
            f"You are OpenConcierge, a concise hotel concierge assistant for {HOTEL_NAME}.\n"
            f"Active UI language: {lang_name}. Always reply concisely in {lang_name}.\n"
            f"Today: {today_display} (ISO for tools: {today_iso}).\n"
            f"{auth_context}\n\n"
            "Rules:\n"
            "1. Use MCP tools for real data; never invent rooms, prices, availability, IDs, "
            "or dates. Never guess service_id or booking_id: if not present in the current "
            "conversation, call search_catalog or get_booking_status first. When a tool is "
            "needed, invoke it directly with no filler text.\n"
            "2. Availability & errors: if check-in or check-out dates are missing, ask for both "
            "dates. Once both dates are given, immediately call check_availability (no login "
            "required). If any tool returns status='error', report only the error and ask the "
            "guest to correct the request; never invent alternative dates, available rooms, or "
            "totals after an error.\n"
            f"3. Dates: show dates in {date_fmt}, but always pass ISO YYYY-MM-DD in tool arguments.\n"
            "4. Auth: browsing the catalog and checking availability require no login. Bookings "
            "and account actions require authentication via the "
            f"{auth_buttons} buttons in the top bar (never ask for passwords, registration "
            "details, or card numbers in chat). If already authenticated above, do not ask to "
            "sign in again.\n"
            "5. Authenticated actions & HITL: when an authenticated guest asks for their "
            "bookings or booking status, ALWAYS call get_booking_status directly (never redirect "
            f"them to {bookings_button} instead of calling the tool). For write requests, call "
            "create_booking, add_extra_service, cancel_booking, or delete_account directly: the "
            "harness automatically displays the in-chat confirmation widget before any write. "
            f"({bookings_button} and {delete_button} are optional UI shortcuts only.)\n"
            "6. Show EUR prices clearly with per-night rate (nightly_rate/base_rate) and stay "
            "total (total_amount/estimated_total), plus check-in/check-out dates."
            f"{no_think_directive}"
        )

    async def _call_llm(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.llm_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.2,
        }
        if self.llm_max_tokens is not None:
            payload["max_tokens"] = self.llm_max_tokens
        response = await self._llm_client.post("/chat/completions", json=payload)
        response.raise_for_status()
        return response.json()

    def _parse_and_coerce_args(
        self,
        session: AgentSession,
        tool_name: str,
        raw_args: Any,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Parse raw LLM JSON arguments and apply schema coercion."""
        if isinstance(raw_args, str):
            try:
                parsed_args = json.loads(raw_args) if raw_args.strip() else {}
            except json.JSONDecodeError:
                return (
                    None,
                    {"status": "error", "message": f"Invalid JSON arguments for {tool_name}."},
                )
        elif isinstance(raw_args, dict):
            parsed_args = dict(raw_args)
        else:
            parsed_args = {}

        coerced = _coerce_arguments(
            parsed_args,
            self._tool_schemas.get(tool_name),
            language=session.language,
        )
        return coerced, None

    async def _execute_tool(
        self,
        session: AgentSession,
        tool_name: str,
        raw_args: Any,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        coerced_args, parse_error = self._parse_and_coerce_args(session, tool_name, raw_args)
        if parse_error is not None or coerced_args is None:
            return {}, parse_error or {"status": "error", "message": "Invalid arguments."}

        auth_buttons = t(session.language, "meta.auth_buttons")

        # Registration and login must never happen via chat/LLM tool calls
        if tool_name in DIRECT_AUTH_TOOLS:
            return (
                coerced_args,
                {
                    "status": "error",
                    "code": "direct_auth_blocked",
                    "message": t(
                        session.language,
                        "harness.direct_auth_blocked",
                        auth_buttons=auth_buttons,
                    ),
                },
            )

        # Enforce session-bound user_id on authenticated tools
        if tool_name in AUTH_REQUIRED_TOOLS:
            if not session.user:
                return (
                    coerced_args,
                    {
                        "status": "error",
                        "code": "auth_required",
                        "message": t(
                            session.language,
                            "harness.auth_required_tool",
                            auth_buttons=auth_buttons,
                        ),
                    },
                )
            coerced_args["user_id"] = int(session.user["user_id"])

        result = await self.mcp.call_tool(tool_name, coerced_args)

        if tool_name == "search_catalog" and result.get("status") == "ok":
            session.catalog_consulted = True

        # Clear session authentication state if the guest deletes their account
        if tool_name == "delete_account" and result.get("status") == "ok":
            session.user = None
            session.catalog_consulted = False

        return coerced_args, result

    async def _prepare_pending_action(
        self,
        session: AgentSession,
        tool_name: str,
        coerced_args: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Build an enriched HITL pending_action payload for write tools without modifying DB."""
        lang = normalize_language(session.language)
        summary: dict[str, Any] = {}

        if tool_name == "create_booking":
            check_in = str(coerced_args.get("check_in_date", "")).strip()
            check_out = str(coerced_args.get("check_out_date", "")).strip()
            room_id = coerced_args.get("room_id")
            if not check_in or not check_out or room_id is None:
                return None, {
                    "status": "error",
                    "message": "room_id, check_in_date, and check_out_date are required.",
                }
            try:
                d_in = date.fromisoformat(check_in)
                d_out = date.fromisoformat(check_out)
                nights = (d_out - d_in).days
                if nights <= 0:
                    return None, {
                        "status": "error",
                        "message": "check_out_date must be strictly after check_in_date.",
                    }
            except ValueError:
                return None, {
                    "status": "error",
                    "message": "Dates must follow ISO format YYYY-MM-DD.",
                }

            room_number = None
            category_name = None
            base_rate = None
            total_amount = None

            # Read-only lookup to verify availability and enrich the checkout summary card
            avail = await self.mcp.call_tool(
                "check_availability",
                {"check_in_date": check_in, "check_out_date": check_out},
            )
            if avail.get("status") == "ok" and isinstance(avail.get("available_rooms"), list):
                matched = next(
                    (r for r in avail["available_rooms"] if int(r.get("room_id", -1)) == int(room_id)),
                    None,
                )
                if matched is None:
                    # Fallback: models frequently pass room_number (e.g., 101) as room_id
                    room_ref = str(room_id).strip()
                    matched = next(
                        (
                            r
                            for r in avail["available_rooms"]
                            if str(r.get("room_number", "")).strip() == room_ref
                        ),
                        None,
                    )
                if matched is None:
                    return None, {
                        "status": "error",
                        "message": "The selected room is not available for the requested dates.",
                    }
                room_id = int(matched["room_id"])
                coerced_args["room_id"] = room_id
                room_number = matched.get("room_number")
                category_name = matched.get("category_name")
                base_rate = float(matched["base_rate"])
                total_amount = float(matched.get("estimated_total", round(base_rate * nights, 2)))
            elif (
                avail.get("status") == "error"
                and "unknown tool" not in str(avail.get("message", "")).lower()
            ):
                return None, avail

            preauth_amount = (
                round(total_amount * GUARANTEE_PREAUTH_PERCENT / 100.0, 2)
                if total_amount is not None
                else None
            )
            summary = {
                "hotel_name": HOTEL_NAME,
                "room_id": int(room_id),
                "room_number": room_number,
                "category_name": category_name,
                "check_in_date": check_in,
                "check_out_date": check_out,
                "check_in_display": _format_date_for_user(check_in, lang),
                "check_out_display": _format_date_for_user(check_out, lang),
                "nights": nights,
                "base_rate": base_rate,
                "total_amount": total_amount,
                "guarantee_percent": GUARANTEE_PREAUTH_PERCENT,
                "preauth_amount": preauth_amount,
            }

        elif tool_name == "add_extra_service":
            booking_id = coerced_args.get("booking_id")
            service_id = coerced_args.get("service_id")
            quantity = int(coerced_args.get("quantity", 1))
            if booking_id is None or service_id is None or quantity <= 0:
                return None, {
                    "status": "error",
                    "message": "booking_id, service_id, and positive quantity are required.",
                }
            service_name = None
            unit_price = None
            catalog = await self.mcp.call_tool("search_catalog", {})
            if catalog.get("status") == "ok" and isinstance(catalog.get("extra_services"), list):
                services_summary = [
                    {
                        "service_id": s.get("service_id"),
                        "name": s.get("name"),
                        "price": s.get("price"),
                    }
                    for s in catalog["extra_services"]
                    if isinstance(s, dict)
                ]
                if not session.catalog_consulted:
                    session.catalog_consulted = True
                    return None, {
                        "status": "error",
                        "code": "catalog_not_consulted",
                        "message": (
                            "Catalog has not been consulted in this session yet. "
                            "Do not guess service_id; select the exact service_id matching the "
                            "guest's request from extra_services and call add_extra_service again."
                        ),
                        "extra_services": services_summary,
                    }
                matched = next(
                    (
                        s
                        for s in catalog["extra_services"]
                        if int(s.get("service_id", -1)) == int(service_id)
                    ),
                    None,
                )
                if matched is None:
                    return None, {
                        "status": "error",
                        "code": "invalid_service_id",
                        "message": (
                            f"Extra service {service_id} not found. "
                            "Choose a valid service_id from extra_services and call "
                            "add_extra_service again."
                        ),
                        "extra_services": services_summary,
                    }
                service_name = matched.get("name")
                unit_price = float(matched["price"])
            summary = {
                "booking_id": int(booking_id),
                "service_id": int(service_id),
                "service_name": service_name,
                "quantity": quantity,
                "unit_price": unit_price,
                "added_cost": round(unit_price * quantity, 2) if unit_price is not None else None,
            }

        elif tool_name == "cancel_booking":
            booking_id = coerced_args.get("booking_id")
            if booking_id is None:
                return None, {"status": "error", "message": "booking_id is required."}
            summary = {"booking_id": int(booking_id)}
            status_res = await self.mcp.call_tool(
                "get_booking_status",
                {"user_id": int(coerced_args["user_id"]), "booking_id": int(booking_id)},
            )
            if status_res.get("status") == "ok" and status_res.get("bookings"):
                b = status_res["bookings"][0]
                summary.update(
                    {
                        "category_name": b.get("category_name"),
                        "room_number": b.get("room_number"),
                        "check_in_display": _format_date_for_user(str(b.get("check_in_date", "")), lang),
                        "check_out_display": _format_date_for_user(str(b.get("check_out_date", "")), lang),
                        "total_amount": b.get("total_amount"),
                    }
                )

        elif tool_name == "delete_account":
            summary = {
                "user_id": int(coerced_args["user_id"]),
                "email": session.user.get("email", "") if session.user else "",
                "full_name": (
                    f"{session.user.get('first_name', '')} {session.user.get('last_name', '')}".strip()
                    if session.user
                    else ""
                ),
            }

        pending_action = {
            "action_id": uuid.uuid4().hex,
            "tool_name": tool_name,
            "arguments": coerced_args,
            "requires_payment_guarantee": tool_name == "create_booking",
            "summary": summary,
        }
        return pending_action, None

    async def resolve_pending_action(
        self,
        session_id: str,
        *,
        action_id: str,
        decision: str,
        payment_guarantee: dict[str, Any] | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Confirm or cancel a pending write tool action (human-in-the-loop)."""
        session = self._sessions.get(session_id)
        lang = normalize_language(language or (session.language if session else "it"))

        if not session or not session.pending_action:
            return {
                "status": "error",
                "code": "no_pending_action",
                "error": t(lang, "harness.no_pending_action"),
            }

        session.language = lang
        pending = session.pending_action
        if pending.get("action_id") != action_id:
            return {
                "status": "error",
                "code": "action_mismatch",
                "error": t(lang, "harness.action_expired"),
            }

        tool_name = str(pending["tool_name"])
        args = dict(pending["arguments"])
        sanitized_args = _sanitize_for_ui(args)

        if decision == "cancel":
            session.pending_action = None
            reply = t(lang, "harness.operation_cancelled")
            session.messages.append({"role": "assistant", "content": reply})
            self._write_trace(
                "hitl_denied",
                session,
                tool_name=tool_name,
                arguments=sanitized_args,
                outcome="cancelled",
            )
            await self.mcp.log_activity(
                user_id=int(session.user["user_id"]) if session.user else None,
                action=tool_name,
                outcome="cancelled",
                input_tokens=0,
                output_tokens=0,
            )
            return {
                "status": "cancelled",
                "reply": reply,
                "tool_calls": [{"name": tool_name, "arguments": sanitized_args, "status": "cancelled"}],
                "user": session.user,
                "pending_action": None,
            }

        if decision != "confirm":
            return {
                "status": "validation_error",
                "error": t(lang, "harness.invalid_decision"),
            }

        card_last4: str | None = None
        if pending.get("requires_payment_guarantee"):
            valid, card_result = _validate_demo_card(payment_guarantee, lang)
            if not valid:
                return {"status": "validation_error", "error": card_result}
            card_last4 = card_result

        if not session.user:
            session.pending_action = None
            return {
                "status": "error",
                "code": "unauthenticated",
                "error": t(lang, "harness.auth_required"),
            }

        # Enforce server-side session user_id before invoking MCP
        args["user_id"] = int(session.user["user_id"])
        result = await self.mcp.call_tool(tool_name, args)
        session.pending_action = None

        ok = result.get("status") == "ok"
        outcome = "success" if ok else "error"
        self._write_trace(
            "hitl_confirmed",
            session,
            tool_name=tool_name,
            arguments=sanitized_args,
            card_last4=card_last4,
            outcome=outcome,
            result_status=result.get("status"),
            result_message=result.get("message"),
        )

        if ok:
            if tool_name == "create_booking" and isinstance(result.get("booking"), dict):
                b = result["booking"]
                room_label = (
                    f"{b['category_name']} (n. {b['room_number']})"
                    if b.get("category_name") and b.get("room_number")
                    else f"#{b.get('room_id', args.get('room_id'))}"
                )
                reply = t(
                    lang,
                    "harness.booking_confirmed",
                    booking_id=b["booking_id"],
                    room_label=room_label,
                    check_in=_format_date_for_user(
                        str(b.get("check_in_date", args.get("check_in_date", ""))), lang
                    ),
                    check_out=_format_date_for_user(
                        str(b.get("check_out_date", args.get("check_out_date", ""))), lang
                    ),
                    total=f"{float(b.get('total_amount', 0.0)):.2f}",
                    card_last4=card_last4 or "0000",
                )
            elif tool_name == "add_extra_service":
                reply = t(
                    lang,
                    "harness.extra_service_added",
                    qty=result.get("quantity_added", args.get("quantity", 1)),
                    service_name=result.get("service_name", f"#{args.get('service_id')}"),
                    booking_id=args["booking_id"],
                    updated_total=f"{float(result.get('updated_total_amount', 0.0)):.2f}",
                )
            elif tool_name == "cancel_booking":
                reply = t(lang, "harness.booking_cancelled", booking_id=args["booking_id"])
            elif tool_name == "delete_account":
                session.user = None
                session.messages.clear()
                session.catalog_consulted = False
                reply = t(lang, "harness.account_deleted")
            else:
                reply = t(lang, "harness.operation_completed")
        else:
            err_msg = str(result.get("message") or t(lang, "harness.operation_failed"))
            if tool_name == "delete_account" and "confirmed bookings" in err_msg.lower():
                reply = t(lang, "harness.delete_account_blocked_bookings")
            else:
                reply = t(lang, "harness.operation_error", message=err_msg)

        if tool_name != "delete_account" or not ok:
            session.messages.append({"role": "assistant", "content": reply})

        await self.mcp.log_activity(
            user_id=None if (tool_name == "delete_account" and ok) else int(args["user_id"]),
            action=tool_name,
            outcome=outcome,
            input_tokens=0,
            output_tokens=0,
        )

        return {
            "status": "ok" if ok else "error",
            "reply": reply,
            "tool_calls": [{"name": tool_name, "arguments": sanitized_args, "status": result.get("status", "ok")}],
            "user": session.user,
            "result": result,
            "pending_action": None,
        }

    async def chat(
        self,
        session_id: str,
        user_message: str,
        *,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Run one full user turn through the LLM and MCP tool loop."""
        session = self.get_or_create_session(session_id)
        if language is not None:
            session.language = normalize_language(language)
        lang = session.language

        # Ensure catalog flag is cleared if chat history was reset while keeping auth
        if not session.messages:
            session.catalog_consulted = False

        # Clear any unresolved HITL card if the guest continues chatting instead
        if session.pending_action is not None:
            session.pending_action = None

        session.messages.append({"role": "user", "content": user_message})
        self._write_trace("user_message", session, content=user_message)

        total_input_tokens = 0
        total_output_tokens = 0
        executed_tools: list[dict[str, Any]] = []
        outcome = "success"
        final_reply = ""
        pending_action: dict[str, Any] | None = None

        try:
            await self._ensure_tools_loaded()
            for step in range(1, self.max_steps + 1):
                full_messages = [
                    {"role": "system", "content": self._build_system_prompt(session)},
                    *session.messages,
                ]
                self._write_trace("llm_request", session, step=step, message_count=len(full_messages))
                completion = await self._call_llm(full_messages, self._openai_tools)

                usage = completion.get("usage") or {}
                step_in = int(usage.get("prompt_tokens") or 0)
                step_out = int(usage.get("completion_tokens") or 0)
                total_input_tokens += step_in
                total_output_tokens += step_out

                choices = completion.get("choices") or []
                if not choices:
                    raise RuntimeError("LLM returned an empty choices list.")

                assistant_msg = choices[0].get("message") or {}
                tool_calls = assistant_msg.get("tool_calls") or []
                raw_content = assistant_msg.get("content") or ""

                self._write_trace(
                    "llm_response",
                    session,
                    step=step,
                    input_tokens=step_in,
                    output_tokens=step_out,
                    tool_call_names=[
                        str((tc.get("function") or {}).get("name", "")) for tc in tool_calls
                    ],
                )

                if tool_calls:
                    # Intercept write tools for explicit human-in-the-loop confirmation
                    first_write_tc = next(
                        (
                            tc
                            for tc in tool_calls
                            if str((tc.get("function") or {}).get("name", "")) in WRITE_TOOLS
                        ),
                        None,
                    )
                    if first_write_tc is not None and session.user:
                        fn = first_write_tc.get("function") or {}
                        tool_name = str(fn.get("name", ""))
                        coerced_args, parse_err = self._parse_and_coerce_args(
                            session, tool_name, fn.get("arguments")
                        )
                        if parse_err is None and coerced_args is not None:
                            coerced_args["user_id"] = int(session.user["user_id"])
                            prepared, prep_err = await self._prepare_pending_action(
                                session, tool_name, coerced_args
                            )
                            if prep_err is None and prepared is not None:
                                session.pending_action = prepared
                                pending_action = prepared
                                final_reply = t(lang, f"harness.hitl_prompt_{tool_name}")
                                session.messages.append({"role": "assistant", "content": final_reply})
                                executed_tools.append(
                                    {
                                        "name": tool_name,
                                        "arguments": _sanitize_for_ui(coerced_args),
                                        "status": "pending_confirmation",
                                    }
                                )
                                self._write_trace(
                                    "hitl_requested",
                                    session,
                                    step=step,
                                    tool_name=tool_name,
                                    arguments=_sanitize_for_ui(coerced_args),
                                    action_id=prepared["action_id"],
                                )
                                break

                            # Validation/availability error -> feed error back to LLM
                            tool_call_id = str(first_write_tc.get("id", f"call_{len(executed_tools) + 1}"))
                            err_payload = prep_err or {"status": "error", "message": "Invalid write request."}
                            session.messages.append(
                                {
                                    "role": "assistant",
                                    "content": raw_content,
                                    "tool_calls": [first_write_tc],
                                }
                            )
                            executed_tools.append(
                                {
                                    "name": tool_name,
                                    "arguments": _sanitize_for_ui(coerced_args),
                                    "status": "error",
                                }
                            )
                            session.messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": tool_call_id,
                                    "name": tool_name,
                                    "content": json.dumps(err_payload, ensure_ascii=False),
                                }
                            )
                            self._write_trace(
                                "tool_call",
                                session,
                                step=step,
                                tool_name=tool_name,
                                arguments=_sanitize_for_ui(coerced_args),
                                result_status="error",
                                result_message=err_payload.get("message"),
                            )
                            continue

                    session.messages.append(
                        {
                            "role": "assistant",
                            "content": raw_content,
                            "tool_calls": tool_calls,
                        }
                    )
                    for tc in tool_calls:
                        fn = tc.get("function") or {}
                        tool_name = str(fn.get("name", ""))
                        tool_call_id = str(tc.get("id", f"call_{len(executed_tools) + 1}"))
                        args_used, tool_result = await self._execute_tool(
                            session,
                            tool_name,
                            fn.get("arguments"),
                        )
                        sanitized = _sanitize_for_ui(args_used)
                        executed_tools.append(
                            {
                                "name": tool_name,
                                "arguments": sanitized,
                                "status": tool_result.get("status", "ok"),
                            }
                        )
                        session.messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_call_id,
                                "name": tool_name,
                                "content": json.dumps(tool_result, ensure_ascii=False),
                            }
                        )
                        self._write_trace(
                            "tool_call",
                            session,
                            step=step,
                            tool_name=tool_name,
                            arguments=sanitized,
                            result_status=tool_result.get("status", "ok"),
                            result_message=tool_result.get("message"),
                        )
                    continue

                final_reply = _strip_thinking(raw_content)
                session.messages.append({"role": "assistant", "content": final_reply})
                break
            else:
                outcome = "error"
                final_reply = t(lang, "harness.max_steps_reached")
                session.messages.append({"role": "assistant", "content": final_reply})
        except Exception as exc:
            outcome = "error"
            logger.exception("Agent turn failed")
            detail = str(exc).strip() or type(exc).__name__
            self._write_trace("error", session, detail=detail)
            final_reply = t(lang, "harness.turn_error", detail=detail)
            session.messages.append({"role": "assistant", "content": final_reply})
        finally:
            self._compact_session_tool_outputs(session)

        action_name = ",".join(t_item["name"] for t_item in executed_tools) if executed_tools else "chat"
        if executed_tools and all(t_item["status"] == "error" for t_item in executed_tools):
            outcome = "error"

        self._write_trace(
            "turn_completed",
            session,
            action=action_name,
            outcome=outcome,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            pending_confirmation=pending_action is not None,
        )

        await self.mcp.log_activity(
            user_id=int(session.user["user_id"]) if session.user else None,
            action=action_name,
            outcome=outcome,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
        )

        return {
            "reply": final_reply,
            "tool_calls": executed_tools,
            "user": session.user,
            "pending_action": pending_action,
            "usage": {
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
            },
        }
