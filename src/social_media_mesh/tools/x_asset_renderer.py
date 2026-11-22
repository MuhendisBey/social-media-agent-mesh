"""Lightweight deterministic X visual asset renderers (Pygments+Pillow & Mermaid HTTP)."""

from __future__ import annotations

import base64
import logging
import re
import zlib
from pathlib import Path
from typing import Iterable

import httpx
import pygments
from PIL import Image, ImageDraw, ImageFont
from pygments.formatters import ImageFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound

from social_media_mesh.schemas import CodeSnippetSpec
from social_media_mesh.settings import MermaidRendererConfig

logger = logging.getLogger(__name__)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

CANDIDATE_MONO_FONTS: tuple[str, ...] = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
    "/Library/Fonts/Courier New.ttf",
)


def _find_monospace_font() -> str | None:
    for font_path in CANDIDATE_MONO_FONTS:
        if Path(font_path).is_file():
            return font_path
    return None


def _load_ui_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_path = _find_monospace_font()
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


def _resolve_lexer(language: str):
    cleaned = (language or "text").strip().lower()
    try:
        return get_lexer_by_name(cleaned)
    except ClassNotFound:
        return TextLexer()


def render_code_card_png(snippet: CodeSnippetSpec, output_path: Path) -> Path:
    """Render a syntax-highlighted code snippet into a dark-mode PNG card using Pygments + Pillow."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lexer = _resolve_lexer(snippet.language)
    font_path = _find_monospace_font()

    formatter_kwargs: dict[str, object] = {
        "style": "monokai",
        "line_numbers": True,
        "font_size": 18,
        "line_pad": 6,
        "image_pad": 18,
        "line_number_bg": "#1e293b",
        "line_number_fg": "#64748b",
    }
    if font_path:
        formatter_kwargs["font_name"] = font_path

    try:
        formatter = ImageFormatter(**formatter_kwargs)
        code_png_bytes = pygments.highlight(snippet.code.rstrip() or " ", lexer, formatter)
    except Exception:
        # Fallback without custom font_name if Pillow font discovery behaves strictly
        formatter_kwargs.pop("font_name", None)
        formatter = ImageFormatter(**formatter_kwargs)
        code_png_bytes = pygments.highlight(snippet.code.rstrip() or " ", lexer, formatter)

    from io import BytesIO

    code_img = Image.open(BytesIO(code_png_bytes)).convert("RGBA")

    outer_pad = 36
    header_height = 52
    card_radius = 16
    card_w = max(code_img.width + 24, 640)
    card_h = header_height + code_img.height + 24
    canvas_w = card_w + outer_pad * 2
    canvas_h = card_h + outer_pad * 2

    canvas = Image.new("RGBA", (canvas_w, canvas_h), "#0f172a")
    draw = ImageDraw.Draw(canvas)

    card_box = (outer_pad, outer_pad, outer_pad + card_w, outer_pad + card_h)
    draw.rounded_rectangle(card_box, radius=card_radius, fill="#272822", outline="#334155", width=2)

    header_box = (outer_pad, outer_pad, outer_pad + card_w, outer_pad + header_height)
    draw.rounded_rectangle(header_box, radius=card_radius, fill="#1e293b")
    draw.rectangle(
        (outer_pad, outer_pad + header_height - card_radius, outer_pad + card_w, outer_pad + header_height),
        fill="#1e293b",
    )

    dot_y = outer_pad + header_height // 2
    dot_colors = ("#ef4444", "#f59e0b", "#10b981")
    for idx, color in enumerate(dot_colors):
        cx = outer_pad + 22 + idx * 20
        draw.ellipse((cx - 6, dot_y - 6, cx + 6, dot_y + 6), fill=color)

    ui_font = _load_ui_font(15)
    title_text = (snippet.caption or f"{snippet.language} snippet").strip()[:68]
    lang_badge = (snippet.language or "text").strip().upper()
    draw.text((outer_pad + 92, dot_y - 8), title_text, fill="#e2e8f0", font=ui_font)
    draw.text((outer_pad + card_w - 95, dot_y - 8), lang_badge, fill="#38bdf8", font=ui_font)

    code_x = outer_pad + 12
    code_y = outer_pad + header_height + 10
    canvas.paste(code_img, (code_x, code_y), code_img)

    canvas.convert("RGB").save(output_path, format="PNG")
    return output_path


def render_code_cards(
    snippets: Iterable[CodeSnippetSpec],
    output_dir: Path,
) -> list[Path]:
    """Render all X code snippet specifications into numbered PNG files."""
    rendered: list[Path] = []
    for idx, snippet in enumerate(snippets, start=1):
        target = output_dir / f"x_code_{idx}_tweet_{snippet.tweet_index}.png"
        rendered.append(render_code_card_png(snippet, target))
    return rendered


def _encode_mermaid_ink(mermaid_source: str) -> str:
    encoded = base64.urlsafe_b64encode(mermaid_source.encode("utf-8")).decode("ascii")
    return encoded


def _encode_kroki_get(mermaid_source: str) -> str:
    compressed = zlib.compress(mermaid_source.encode("utf-8"), 9)
    return base64.urlsafe_b64encode(compressed).decode("ascii")


def sanitize_mermaid_source(source: str) -> str:
    """Quote unquoted edge labels containing special characters to prevent Mermaid parser errors."""
    def quote_edge(match: re.Match[str]) -> str:
        prefix = match.group(1)
        label = match.group(2).strip()
        if (label.startswith('"') and label.endswith('"')) or not label:
            return f"{prefix}|{label}|"
        cleaned_label = label.replace('"', '\\"')
        return f'{prefix}|"{cleaned_label}"|'

    return re.sub(r"(-->|-\.->|==>|--)\s*\|([^|]+)\|", quote_edge, source)


def render_mermaid_diagram(
    mermaid_source: str,
    output_dir: Path,
    config: MermaidRendererConfig,
    client: httpx.Client | None = None,
) -> tuple[Path | None, Path | None]:
    """Render a Mermaid diagram via mermaid.ink or Kroki HTTP API with `.mmd` fallback.

    Returns `(png_path, mmd_path)`:
    - On HTTP render success: `(output_dir / 'x_architecture.png', None)`
    - On network/HTTP failure: `(None, output_dir / 'x_architecture.mmd')`
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    cleaned = sanitize_mermaid_source(mermaid_source.strip())
    if not cleaned:
        return (None, None)

    png_path = output_dir / "x_architecture.png"
    mmd_path = output_dir / "x_architecture.mmd"

    base_url = config.url.rstrip("/")
    provider = config.provider
    if provider == "auto":
        provider = "kroki" if "kroki" in base_url.lower() else "mermaid_ink"

    owns_client = client is None
    http_client = client or httpx.Client(timeout=config.timeout_sec, follow_redirects=True)

    try:
        if provider == "kroki":
            post_url = base_url if base_url.endswith("/mermaid/png") else f"{base_url}/mermaid/png"
            response = http_client.post(
                post_url,
                content=cleaned.encode("utf-8"),
                headers={"Content-Type": "text/plain; charset=utf-8"},
            )
        else:
            encoded = _encode_mermaid_ink(cleaned)
            request_url = f"{base_url}/{encoded}"
            params = {
                "type": "png",
                "theme": config.theme,
                "bgColor": config.bg_color,
            }
            response = http_client.get(request_url, params=params)

        if response.status_code == 200 and response.content.startswith(PNG_MAGIC):
            png_path.write_bytes(response.content)
            return (png_path, None)

        logger.warning(
            "Mermaid remote rendering returned non-PNG or HTTP %s; falling back to .mmd source.",
            response.status_code,
        )
    except (httpx.HTTPError, OSError, ValueError) as exc:
        logger.warning("Mermaid remote rendering failed (%s); saving .mmd fallback.", exc)
    finally:
        if owns_client:
            http_client.close()

    mmd_path.write_text(cleaned + "\n", encoding="utf-8")
    return (None, mmd_path)
