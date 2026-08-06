"""Shared LangChain Gemini models and multimodal invocation helper."""

import base64
import io
import logging
import time

from langchain.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from PIL import Image

from .config import GEMINI_API_KEY, PLANNER_MODEL, VALIDATOR_MODEL

log = logging.getLogger(__name__)


planner_llm = ChatGoogleGenerativeAI(
    model=PLANNER_MODEL,
    api_key=GEMINI_API_KEY,
    max_retries=2,
)

validator_llm = ChatGoogleGenerativeAI(
    model=VALIDATOR_MODEL,
    api_key=GEMINI_API_KEY,
    max_retries=2,
)


def invoke_with_image(
    llm: ChatGoogleGenerativeAI,
    prompt: str,
    img: Image.Image,
    role: str,
) -> str:
    """Invoke a LangChain model and log its role and duration."""
    model_name = getattr(llm, "model", "Gemini")
    started = time.perf_counter()
    log.info("[LLM] %s started | model=%s | image=%dx%d", role, model_name, *img.size)

    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    image_base64 = base64.b64encode(buffer.getvalue()).decode("ascii")

    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image", "base64": image_base64, "mime_type": "image/png"},
        ]
    )
    try:
        response = llm.invoke([message]).text
    except Exception as exc:
        log.error(
            "[LLM] %s failed after %.1fs: %s",
            role,
            time.perf_counter() - started,
            exc,
        )
        raise

    log.info("[LLM] %s finished in %.1fs", role, time.perf_counter() - started)
    return response
