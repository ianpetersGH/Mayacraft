"""LLM test endpoint: one tiny completion through the configured provider."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from mayacraft.providers import make_provider

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/llm/test")
def test_llm(request: Request) -> JSONResponse:
    """Test the selected provider once, e.g. `POST /api/llm/test` -> status, provider, reply."""
    config = request.app.state.config
    try:
        provider = make_provider(config.llm)
        reply = provider.complete(
            [{"role": "user", "content": "Reply with OK."}],
            timeout_s=config.limits.llm_timeout_s,
        )
    except Exception as error:
        logger.exception("LLM test failed for provider %s", config.llm.provider)
        diagnostic = f"{type(error).__name__}: {error}"
        bounded = diagnostic if len(diagnostic) <= 500 else diagnostic[:497] + "..."
        return JSONResponse({"error": bounded}, status_code=502)
    return JSONResponse({"status": "ok", "provider": config.llm.provider, "reply": reply})
