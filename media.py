"""
media.py - Handle uploaded screenshots, spreadsheets and voice recordings.

- Data files (xlsx/csv/pdf/docx/txt) are parsed to text so any provider can use them.
- Audio is transcribed with Gemini, then treated as text.
- Images go to Gemini vision.

Model names are read from the environment so they can be swapped without code edits:
  GEMINI_MODEL             (default gemini-3.5-flash)
"""

import base64
import os
import tempfile

import config
from utils import parse_file
from security import safe_error

_GEMINI_MODEL = config.get_secret("GEMINI_MODEL") or "gemini-3.5-flash"


def classify(filename: str) -> str:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in config.IMAGE_EXTENSIONS:
        return "image"
    if ext in config.AUDIO_EXTENSIONS:
        return "audio"
    if ext in config.DATA_EXTENSIONS:
        return "data"
    return "unknown"


def extract_data_text(uploaded) -> str:
    """Parse a spreadsheet/pdf/doc upload to text via a temp file."""
    suffix = "." + uploaded.name.lower().rsplit(".", 1)[-1]
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(uploaded.getbuffer())
            path = tmp.name
        text = parse_file(path)
        os.unlink(path)
        return text or ""
    except Exception as e:
        safe_error(e, context="extract_data_text")
        return ""


def transcribe_audio(uploaded, clients: dict, gemini_key: str | None) -> str | None:
    """Transcribe a voice recording. Returns transcript text or None."""
    data = uploaded.getvalue()
    mime = "audio/" + uploaded.name.lower().rsplit(".", 1)[-1].replace("m4a", "mp4")

    if gemini_key:
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=gemini_key)
            resp = client.models.generate_content(
                model=_GEMINI_MODEL,
                contents=[types.Content(role="user", parts=[
                    types.Part.from_text(text="Transcribe this audio verbatim."),
                    types.Part.from_bytes(data=data, mime_type=mime),
                ])])
            return getattr(resp, "text", None)
        except Exception as e:
            safe_error(e, context="gemini_transcribe")

    return None


def _gemini_vision(system_instruction, prompt, images, gemini_key):
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=gemini_key)
    parts = [types.Part.from_text(text=prompt)]
    for data, mime in images:
        parts.append(types.Part.from_bytes(data=data, mime_type=mime))
    resp = client.models.generate_content(
        model=_GEMINI_MODEL,
        contents=[types.Content(role="user", parts=parts)],
        config=types.GenerateContentConfig(system_instruction=system_instruction, temperature=0.4))
    return getattr(resp, "text", None)


def answer_with_images(system_instruction, prompt, images, gemini_key,
                       clients=None, vision_model=None):
    """Answer a question about screenshot(s) using Gemini vision.
    clients/vision_model are accepted but unused; they remain in the signature so
    callers do not need changing. Returns (text, engine) or (None, None)."""
    if gemini_key:
        try:
            text = _gemini_vision(system_instruction, prompt, images, gemini_key)
            if text and text.strip():
                return text, "Gemini (vision)"
        except Exception as e:
            safe_error(e, context="gemini_vision")

    return None, None
