from contextlib import asynccontextmanager
import os
from pathlib import Path
import uuid

from email_validator import EmailNotValidError, validate_email
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

from src.agent.harness import AgentHarness
from src.agent.i18n import load_locale, normalize_language, t
from src.agent.mcp_client import MCPClient

STATIC_DIR = Path(__file__).parent / "static"


def validate_and_normalize_email(email: str) -> str | None:
    """Validate email syntax offline and return the normalized lowercase address."""
    try:
        info = validate_email(email, check_deliverability=False)
        return info.normalized.lower()
    except EmailNotValidError:
        return None


def create_app(harness: AgentHarness | None = None) -> Starlette:
    """Create the Starlette web application for the OpenConcierge UI and API."""
    mcp_url = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000")
    owns_harness = harness is None

    @asynccontextmanager
    async def lifespan(app: Starlette):
        if owns_harness:
            mcp_client = MCPClient(base_url=mcp_url)
            app.state.mcp_client = mcp_client
            app.state.harness = AgentHarness(mcp_client=mcp_client)
        else:
            app.state.mcp_client = None
            app.state.harness = harness
        try:
            yield
        finally:
            if owns_harness:
                await app.state.harness.close()
                await app.state.mcp_client.close()

    async def index(request: Request) -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    async def health(request: Request) -> JSONResponse:
        active_harness: AgentHarness = request.app.state.harness
        return JSONResponse(
            {
                "status": "ok",
                "model": active_harness.llm_model,
                "mcp_url": active_harness.mcp.base_url,
            }
        )

    async def locale_endpoint(request: Request) -> JSONResponse:
        lang = normalize_language(request.path_params.get("lang"))
        catalog = load_locale(lang)
        return JSONResponse({"lang": lang, "ui": catalog["ui"]})

    async def session_endpoint(request: Request) -> JSONResponse:
        session_id = request.query_params.get("session_id", "").strip()
        active_harness: AgentHarness = request.app.state.harness
        if not session_id:
            return JSONResponse(
                {
                    "session_id": uuid.uuid4().hex,
                    "user": None,
                    "pending_action": None,
                }
            )
        session = active_harness.get_session(session_id)
        return JSONResponse(
            {
                "session_id": session_id,
                "user": session.user if session else None,
                "pending_action": session.pending_action if session else None,
            }
        )

    async def register_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"error": t("en", "web.invalid_json")}, status_code=400)

        lang = normalize_language(payload.get("lang"))
        first_name = str(payload.get("first_name", "")).strip()
        last_name = str(payload.get("last_name", "")).strip()
        raw_email = str(payload.get("email", "")).strip()
        password = str(payload.get("password", ""))
        phone = str(payload.get("phone", "")).strip() or None

        if not first_name or not last_name or not raw_email or not password:
            return JSONResponse({"error": t(lang, "web.register_required_fields")}, status_code=400)

        email = validate_and_normalize_email(raw_email)
        if not email:
            return JSONResponse({"error": t(lang, "web.invalid_email")}, status_code=400)

        session_id = str(payload.get("session_id") or uuid.uuid4().hex)
        active_harness: AgentHarness = request.app.state.harness
        active_harness.get_or_create_session(session_id).language = lang
        try:
            result = await active_harness.register_user(
                session_id,
                first_name=first_name,
                last_name=last_name,
                email=email,
                password=password,
                phone=phone,
            )
        except Exception as exc:
            detail = str(exc).strip() or type(exc).__name__
            return JSONResponse(
                {"error": t(lang, "web.register_unreachable", detail=detail)},
                status_code=502,
            )

        if result.get("status") != "ok":
            message = str(result.get("message") or t(lang, "web.register_failed"))
            if "already exists" in message.lower():
                return JSONResponse({"error": t(lang, "web.email_already_exists")}, status_code=409)
            return JSONResponse({"error": message}, status_code=400)

        return JSONResponse(
            {"status": "ok", "session_id": session_id, "user": result["user"]},
            status_code=201,
        )

    async def login_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"error": t("en", "web.invalid_json")}, status_code=400)

        lang = normalize_language(payload.get("lang"))
        email = str(payload.get("email", "")).strip()
        password = str(payload.get("password", ""))

        if not email or not password:
            return JSONResponse({"error": t(lang, "web.login_required_fields")}, status_code=400)

        session_id = str(payload.get("session_id") or uuid.uuid4().hex)
        active_harness: AgentHarness = request.app.state.harness
        active_harness.get_or_create_session(session_id).language = lang
        try:
            result = await active_harness.authenticate_user(
                session_id,
                email=email,
                password=password,
            )
        except Exception as exc:
            detail = str(exc).strip() or type(exc).__name__
            return JSONResponse(
                {"error": t(lang, "web.login_unreachable", detail=detail)},
                status_code=502,
            )

        if result.get("status") != "ok":
            return JSONResponse({"error": t(lang, "web.invalid_credentials")}, status_code=401)

        return JSONResponse({"status": "ok", "session_id": session_id, "user": result["user"]})

    async def logout_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        session_id = str(payload.get("session_id", "")).strip()
        if session_id:
            await request.app.state.harness.logout(session_id)
        return JSONResponse({"status": "ok", "session_id": uuid.uuid4().hex, "user": None})

    async def delete_account_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        session_id = str(
            payload.get("session_id") or request.query_params.get("session_id") or ""
        ).strip()
        lang = normalize_language(payload.get("lang") or request.query_params.get("lang"))

        active_harness: AgentHarness = request.app.state.harness
        result = await active_harness.delete_user_account(session_id)
        if result.get("status") != "ok":
            if result.get("code") == "unauthenticated":
                return JSONResponse({"error": t(lang, "web.delete_auth_required")}, status_code=401)
            msg = str(result.get("message") or "")
            if "confirmed bookings" in msg.lower():
                return JSONResponse({"error": t(lang, "web.delete_blocked_bookings")}, status_code=409)
            return JSONResponse({"error": msg or t(lang, "web.delete_failed")}, status_code=400)

        return JSONResponse(
            {
                "status": "ok",
                "session_id": uuid.uuid4().hex,
                "user": None,
                "deleted_user_id": result.get("deleted_user_id"),
            }
        )

    async def bookings_endpoint(request: Request) -> JSONResponse:
        session_id = request.query_params.get("session_id", "").strip()
        lang = normalize_language(request.query_params.get("lang"))
        active_harness: AgentHarness = request.app.state.harness
        result = await active_harness.get_user_bookings(session_id)

        if result.get("status") != "ok":
            if result.get("code") == "unauthenticated":
                return JSONResponse({"error": t(lang, "web.bookings_auth_required")}, status_code=401)
            return JSONResponse(
                {"error": str(result.get("message") or t(lang, "web.bookings_failed"))},
                status_code=400,
            )

        return JSONResponse({"status": "ok", "bookings": result.get("bookings", [])})

    async def chat_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"error": t("en", "web.invalid_json")}, status_code=400)

        lang = normalize_language(payload.get("lang"))
        message = str(payload.get("message", "")).strip()
        if not message:
            return JSONResponse({"error": t(lang, "web.message_required")}, status_code=400)

        session_id = str(payload.get("session_id") or uuid.uuid4().hex)
        active_harness: AgentHarness = request.app.state.harness
        result = await active_harness.chat(
            session_id=session_id,
            user_message=message,
            language=lang,
        )
        result["session_id"] = session_id
        return JSONResponse(result)

    async def confirm_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"error": t("en", "web.invalid_json")}, status_code=400)

        lang = normalize_language(payload.get("lang"))
        session_id = str(payload.get("session_id", "")).strip()
        action_id = str(payload.get("action_id", "")).strip()
        decision = str(payload.get("decision", "")).strip().lower()
        payment_guarantee = payload.get("payment_guarantee")

        if not session_id or not action_id or decision not in {"confirm", "cancel"}:
            return JSONResponse({"error": t(lang, "web.invalid_confirm_params")}, status_code=400)

        active_harness: AgentHarness = request.app.state.harness
        result = await active_harness.resolve_pending_action(
            session_id,
            action_id=action_id,
            decision=decision,
            payment_guarantee=payment_guarantee,
            language=lang,
        )
        result["session_id"] = session_id

        if result.get("status") == "validation_error":
            return JSONResponse(result, status_code=400)
        if result.get("code") == "unauthenticated":
            return JSONResponse(result, status_code=401)
        if result.get("code") in {"no_pending_action", "action_mismatch"}:
            return JSONResponse(result, status_code=409)
        return JSONResponse(result)

    async def reset_endpoint(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        session_id = str(payload.get("session_id", "")).strip()
        lang = normalize_language(payload.get("lang"))
        active_harness: AgentHarness = request.app.state.harness
        new_session_id = uuid.uuid4().hex
        user = None

        if session_id:
            old_session = active_harness.get_session(session_id)
            if old_session is not None:
                user = old_session.user
                lang = old_session.language
            active_harness.reset_session(session_id)
            new_session = active_harness.get_or_create_session(new_session_id)
            new_session.user = user
            new_session.language = lang

        return JSONResponse({"status": "ok", "session_id": new_session_id, "user": user})

    return Starlette(
        routes=[
            Route("/", index, methods=["GET"]),
            Route("/health", health, methods=["GET"]),
            Route("/api/locales/{lang}", locale_endpoint, methods=["GET"]),
            Route("/api/session", session_endpoint, methods=["GET"]),
            Route("/api/auth/register", register_endpoint, methods=["POST"]),
            Route("/api/auth/login", login_endpoint, methods=["POST"]),
            Route("/api/auth/logout", logout_endpoint, methods=["POST"]),
            Route("/api/auth/account", delete_account_endpoint, methods=["DELETE"]),
            Route("/api/bookings", bookings_endpoint, methods=["GET"]),
            Route("/api/chat", chat_endpoint, methods=["POST"]),
            Route("/api/confirm", confirm_endpoint, methods=["POST"]),
            Route("/api/reset", reset_endpoint, methods=["POST"]),
            Mount("/static", app=StaticFiles(directory=STATIC_DIR), name="static"),
        ],
        lifespan=lifespan,
    )


app = create_app()

if __name__ == "__main__":
    host = os.getenv("WEB_HOST", "0.0.0.0")
    port = int(os.getenv("WEB_PORT", "8080"))
    uvicorn.run(app, host=host, port=port)
