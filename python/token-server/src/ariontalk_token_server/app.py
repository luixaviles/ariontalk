import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from importlib import resources
from typing import Annotated, Any

from fastapi import Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google import genai
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger("ariontalk_token_server")

PROMPT_TEMPLATE = (
    resources.files("ariontalk_token_server")
    .joinpath("prompts/voice-assistant.md")
    .read_text("utf-8")
)

DEFAULT_MODEL = "gemini-4-live"

LANG_DISPLAY_NAMES: dict[str, str] = {
    "en": "English",
    "es": "Spanish",
    "ja": "Japanese",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "it": "Italian",
    "zh": "Chinese",
    "ko": "Korean",
    "hi": "Hindi",
    "ar": "Arabic",
    "ru": "Russian",
}

HIGHLIGHT_INSTRUCTIONS = (
    "\n## Interactive Highlighting\n\n"
    "You have access to a `highlight_and_scroll` tool that scrolls the user's view "
    "to a specific section or image on the page and highlights it visually.\n\n"
    "**Call `highlight_and_scroll` when you start discussing a specific section or image** "
    'with the element ID shown in brackets in the page content below (e.g. "sec-1", "img-2").\n\n'
    "**Rules:**\n"
    "- Call the tool ONCE when you begin discussing each element — do not repeat for the same "
    "element\n"
    "- Only call it for specific sections or images, not for general page questions\n"
    "- Do NOT verbally mention or reference the scrolling/highlighting in your speech\n"
)

HIGHLIGHT_TOOLS: list[types.Tool] = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="highlight_and_scroll",
                description=(
                    "Scroll to and highlight a section or image on the page. "
                    "Call this when you start discussing a specific section or image."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "elementId": types.Schema(
                            type=types.Type.STRING,
                            description='Element ID like "sec-1" or "img-3"',
                        ),
                    },
                    required=["elementId"],
                ),
                behavior=types.Behavior.BLOCKING,
            )
        ]
    )
]


def get_default_model() -> str:
    return os.environ.get("GEMINI_LIVE_MODEL") or DEFAULT_MODEL


def build_system_prompt(
    page_content: str,
    lang: str,
    page_title: str,
    page_url: str,
    interactive_highlights: bool,
) -> str:
    lang_instruction = (
        "Respond in the same language the user speaks"
        if lang == "auto"
        else f"Respond in {LANG_DISPLAY_NAMES.get(lang, lang)}"
    )
    highlight_block = HIGHLIGHT_INSTRUCTIONS if interactive_highlights else ""

    return (
        PROMPT_TEMPLATE.replace("{{lang}}", lang_instruction)
        .replace("{{highlightInstructions}}", highlight_block)
        .replace("{{pageTitle}}", page_title)
        .replace("{{pageUrl}}", page_url)
        .replace("{{pageContent}}", page_content)
    )


def _normalize_cors_origins(cors_origin: str | list[str] | None) -> list[str]:
    if isinstance(cors_origin, list):
        return cors_origin or ["*"]
    raw = cors_origin if cors_origin is not None else os.environ.get("CORS_ORIGIN", "*")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["*"]


def _default_create_client(api_key: str) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )


class _ClientHolder:
    """Reuses a single GenAI client across requests and closes its async session on shutdown."""

    def __init__(self, factory: Callable[[str], Any]) -> None:
        self._factory = factory
        self._api_key: str | None = None
        self._client: Any = None

    async def get(self, api_key: str) -> Any:
        if self._client is not None and self._api_key != api_key:
            await self.aclose()
        if self._client is None:
            self._client = self._factory(api_key)
            self._api_key = api_key
        return self._client

    async def aclose(self) -> None:
        client, self._client, self._api_key = self._client, None, None
        aio_client = getattr(client, "aio", None) if client is not None else None
        aclose_fn = getattr(aio_client, "aclose", None)
        if callable(aclose_fn):
            await aclose_fn()


class TokenRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    model: str | None = None
    voice: str | None = None
    lang: str | None = None
    page_title: str | None = Field(default=None, alias="pageTitle")
    page_url: str | None = Field(default=None, alias="pageUrl")
    page_content: str | None = Field(default=None, alias="pageContent")
    interactive_highlights: bool | None = Field(default=None, alias="interactiveHighlights")


class TokenResponse(BaseModel):
    token: str
    model: str


class ErrorResponse(BaseModel):
    error: str
    message: str


def create_token_app(
    *,
    cors_origin: str | list[str] | None = None,
    create_client: Callable[[str], Any] | None = None,
) -> FastAPI:
    holder = _ClientHolder(create_client or _default_create_client)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await holder.aclose()

    app = FastAPI(
        title="ArionTalk Token Server",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_normalize_cors_origins(cors_origin),
        allow_methods=["POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                error="Invalid request payload",
                message="Invalid token request payload.",
            ).model_dump(),
        )

    @app.post(
        "/api/token",
        response_model=TokenResponse,
        responses={422: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    async def issue_token(
        payload: Annotated[TokenRequest | None, Body()] = None,
    ) -> TokenResponse | JSONResponse:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            logger.error("GEMINI_API_KEY not set")
            return JSONResponse(
                status_code=500,
                content=ErrorResponse(
                    error="Server configuration error",
                    message="Connection error. Please try again.",
                ).model_dump(),
            )

        req = payload or TokenRequest()
        highlights = req.interactive_highlights is True
        system_instruction = (
            build_system_prompt(
                page_content=req.page_content,
                lang=req.lang or "en",
                page_title=req.page_title or "",
                page_url=req.page_url or "",
                interactive_highlights=highlights,
            )
            if req.page_content
            else None
        )
        model = req.model or get_default_model()

        live_config = types.LiveConnectConfig(
            system_instruction=system_instruction,
            response_modalities=[types.Modality.AUDIO],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=req.voice or "Kore",
                    ),
                ),
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            tools=HIGHLIGHT_TOOLS if highlights else None,
        )

        now = datetime.now(UTC)
        token_config = types.CreateAuthTokenConfig(
            uses=1,
            expire_time=now + timedelta(minutes=30),
            new_session_expire_time=now + timedelta(minutes=2),
            live_connect_constraints=types.LiveConnectConstraints(
                model=model,
                config=live_config,
            ),
        )

        try:
            client = await holder.get(api_key)
            token = await client.aio.auth_tokens.create(config=token_config)
            if not getattr(token, "name", None):
                raise RuntimeError("Empty token returned by Gemini API")

            return TokenResponse(token=token.name, model=model)
        except Exception:
            logger.exception("Token creation failed")
            return JSONResponse(
                status_code=500,
                content=ErrorResponse(
                    error="Token creation failed",
                    message="Connection error. Please try again.",
                ).model_dump(),
            )

    return app
