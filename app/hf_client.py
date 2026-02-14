from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Optional

from huggingface_hub import InferenceClient
from huggingface_hub.utils import HfHubHTTPError

from .config import settings


@dataclass
class HFResult:
    kind: str  # chat|image|video
    text: Optional[str] = None
    bytes_data: Optional[bytes] = None
    file_ext: Optional[str] = None


def _client() -> InferenceClient:
    # Inference Providers: provider can be "auto" or a specific provider.
    # Token can be a HF user token (routes through HF and bills your account).
    return InferenceClient(
        provider=settings.HF_PROVIDER,
        token=settings.HF_TOKEN,
        timeout=settings.HF_TIMEOUT,
    )


def generate_chat(prompt: str, max_tokens: int = 350) -> HFResult:
    client = _client()
    try:
        out = client.chat_completion(
            messages=[{"role": "user", "content": prompt}],
            model=settings.HF_CHAT_MODEL,
            max_tokens=max_tokens,
        )
        text = out.choices[0].message.content if out and out.choices else ""
        return HFResult(kind="chat", text=text)
    except HfHubHTTPError as e:
        raise RuntimeError(f"HF chat error: {e}") from e
    except Exception as e:
        raise RuntimeError(f"HF chat error: {e}") from e


def generate_image(prompt: str) -> HFResult:
    client = _client()
    try:
        img = client.text_to_image(prompt, model=settings.HF_IMAGE_MODEL)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return HFResult(kind="image", bytes_data=buf.getvalue(), file_ext="png")
    except HfHubHTTPError as e:
        raise RuntimeError(f"HF image error: {e}") from e
    except Exception as e:
        raise RuntimeError(f"HF image error: {e}") from e


def generate_video(prompt: str) -> HFResult:
    client = _client()
    try:
        # Returns raw bytes for video (mp4) for supported models/providers.
        video_bytes = client.text_to_video(prompt, model=settings.HF_VIDEO_MODEL)
        if hasattr(video_bytes, "read"):
            video_bytes = video_bytes.read()
        if not isinstance(video_bytes, (bytes, bytearray)):
            raise RuntimeError("Unexpected video response type")
        return HFResult(kind="video", bytes_data=bytes(video_bytes), file_ext="mp4")
    except HfHubHTTPError as e:
        raise RuntimeError(f"HF video error: {e}") from e
    except Exception as e:
        raise RuntimeError(f"HF video error: {e}") from e
