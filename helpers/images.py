import base64
import io
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from PIL import Image, ImageOps


def get_image_url(content: dict) -> str:
    value = content.get("image_url")
    return str((value.get("url") if isinstance(value, dict) else value) or "").strip()


def prepare_content(content: Any) -> Any:
    if isinstance(content, list):
        return [prepare_content(item) for item in content]
    if not isinstance(content, dict):
        return content

    if content.get("type") == "image_url":
        image_url = content.get("image_url")
        if isinstance(image_url, dict):
            url = str(image_url.get("url", "") or "").strip()
            if is_local_ref(url):
                return {**content, "image_url": {**image_url, "url": to_data_url(url)}}
        elif isinstance(image_url, str):
            url = image_url.strip()
            if is_local_ref(url):
                return {**content, "image_url": {"url": to_data_url(url)}}

    return {key: prepare_content(value) for key, value in content.items()}


def is_local_ref(url: str) -> bool:
    if not url:
        return False
    lowered = url.lower()
    if lowered.startswith(("http://", "https://", "data:")):
        return False
    return lowered.startswith("file://") or url.startswith(("/", "./", "../", "~"))


def to_data_url(url: str) -> str:
    path = resolve_ref(url)
    mime_type = mimetypes.guess_type(path.name)[0]
    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError(f"Image attachment must have an image MIME type: {path}")
    encoded = base64.b64encode(downscale(path.read_bytes())).decode("utf-8")
    return f"data:{mime_type};base64,{encoded}"


# OpenAI and Anthropic downscale past this on their side, so larger images only cost upload bytes.
MAX_IMAGE_SIDE = 2048


def downscale(data: bytes) -> bytes:
    """Fit an image within MAX_IMAGE_SIDE, keeping its format; other bytes pass through."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            if max(img.size) <= MAX_IMAGE_SIDE:
                return data
            image_format = img.format
            img = ImageOps.exif_transpose(img)
            img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            output = io.BytesIO()
            img.save(output, format=image_format, quality=90)
            return output.getvalue()
    except Exception:
        return data


def resolve_ref(url: str) -> Path:
    raw_path = unquote(urlparse(url).path) if url.lower().startswith("file://") else url
    raw_paths = [raw_path]
    if "§§secret(" in raw_path:
        # Histories saved before local image refs were exempt from masking hold masked paths.
        from helpers.secrets import get_secrets_manager

        try:
            raw_paths.append(get_secrets_manager().replace_placeholders(raw_path))
        except Exception:
            pass

    from helpers import files

    seen: set[str] = set()
    for raw in raw_paths:
        path = Path(raw).expanduser()
        candidates = [path]
        if raw.startswith("/a0/"):
            candidates.append(Path(files.fix_dev_path(raw)))
        elif not path.is_absolute():
            candidates.append(Path(files.get_abs_path(raw)))
        for candidate in candidates:
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            if candidate.exists() and candidate.is_file():
                return candidate

    raise FileNotFoundError(f"Image attachment path does not exist: {raw_path}")
