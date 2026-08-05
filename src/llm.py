"""Shared LangChain Gemini models and multimodal invocation helper."""

import base64
import io

from langchain.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from PIL import Image

from .config import GEMINI_API_KEY, PLANNER_MODEL, VALIDATOR_MODEL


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


def invoke_with_image(llm: ChatGoogleGenerativeAI, prompt: str, img: Image.Image) -> str:
    """Invoke a LangChain chat model with a prompt and an inline PNG image."""
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    image_base64 = base64.b64encode(buffer.getvalue()).decode("ascii")

    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image", "base64": image_base64, "mime_type": "image/png"},
        ]
    )
    return llm.invoke([message]).text
