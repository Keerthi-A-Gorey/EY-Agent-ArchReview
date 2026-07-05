"""Diagram parsers — route to the right parser by file extension."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from parser.canonical.model import CanonicalModel
from common.errors import ParseError

_DRAWIO_EXTS = {".drawio", ".xml"}
_IMAGE_EXTS = {".jpg", ".jpeg", ".png"}


def parse_diagram(path: str, llm_client: Optional[object] = None) -> CanonicalModel:
    """Route to the correct parser based on file extension.

    - .drawio / .xml  → deterministic draw.io XML parser
    - .jpg / .jpeg / .png → vision parser (requires ANTHROPIC_API_KEY)

    Args:
        path: Path to the diagram file.
        llm_client: Optional LLMClient; used only for image inputs.

    Returns:
        A CanonicalModel.

    Raises:
        ParseError: If the extension is unsupported or parsing fails.
    """
    ext = Path(path).suffix.lower()
    if ext in _DRAWIO_EXTS:
        from parser.drawio import parse_drawio
        return parse_drawio(path)
    if ext in _IMAGE_EXTS:
        from parser.vision import parse_image
        return parse_image(path, llm_client=llm_client)
    raise ParseError(
        f"Unsupported file type: '{ext}'. "
        f"Supported: {sorted(_DRAWIO_EXTS | _IMAGE_EXTS)}"
    )
