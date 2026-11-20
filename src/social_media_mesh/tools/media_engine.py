"""Extensible Instagram Reel media engine interface and v1.0 ComfyUI stub."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from social_media_mesh.schemas import IGReelScriptSchema
from social_media_mesh.settings import RuntimeConfig


class MediaEngineInterface(ABC):
    """Strategy interface for Instagram Reel visual/video asset generation.

    Phase 2 serverless ComfyUI implementations plug in here without modifying
    ADK agent orchestration.
    """

    @abstractmethod
    def generate_reel_assets(
        self,
        script: IGReelScriptSchema,
        output_dir: Path,
        project_name: str,
    ) -> Path:
        """Produce Reel media assets or workflow payload and return the primary artifact path."""


class ComfyStubEngine(MediaEngineInterface):
    """v1.0 thin-container implementation producing a ready-to-send ComfyUI JSON workflow payload."""

    def build_workflow_payload(
        self,
        script: IGReelScriptSchema,
        project_name: str,
    ) -> dict[str, Any]:
        """Construct a ComfyUI API workflow JSON payload for 9:16 vertical Reel background rendering."""
        positive_prompt = (
            f"{script.comfy_background_prompt.strip()}, vertical 9:16 tech visualization, "
            "crisp lighting, no garbled text"
        )
        negative_prompt = (
            "watermark, blurry text, distorted letters, low resolution, oversaturated neon clutter"
        )

        return {
            "schema_version": "comfyui-api-v1-stub",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "project_name": project_name,
            "target_resolution": {"width": 1080, "height": 1920, "aspect_ratio": "9:16"},
            "reel_metadata": {
                "caption": script.caption,
                "hashtags": script.hashtags,
                "total_duration_sec": script.total_duration_sec,
                "scenes": [scene.model_dump() for scene in script.scenes],
            },
            "comfy_prompt_graph": {
                "1": {
                    "class_type": "CheckpointLoaderSimple",
                    "inputs": {"ckpt_name": "flux1-dev-fp8.safetensors"},
                },
                "2": {
                    "class_type": "EmptyLatentImage",
                    "inputs": {"width": 1080, "height": 1920, "batch_size": 1},
                },
                "3": {
                    "class_type": "CLIPTextEncode",
                    "inputs": {"text": positive_prompt, "clip": ["1", 1]},
                },
                "4": {
                    "class_type": "CLIPTextEncode",
                    "inputs": {"text": negative_prompt, "clip": ["1", 1]},
                },
                "5": {
                    "class_type": "KSampler",
                    "inputs": {
                        "seed": 42,
                        "steps": 24,
                        "cfg": 3.5,
                        "sampler_name": "euler",
                        "scheduler": "simple",
                        "denoise": 1.0,
                        "model": ["1", 0],
                        "positive": ["3", 0],
                        "negative": ["4", 0],
                        "latent_image": ["2", 0],
                    },
                },
                "6": {
                    "class_type": "VAEDecode",
                    "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
                },
                "7": {
                    "class_type": "SaveImage",
                    "inputs": {
                        "filename_prefix": f"reel_{project_name}",
                        "images": ["6", 0],
                    },
                },
            },
        }

    def generate_reel_assets(
        self,
        script: IGReelScriptSchema,
        output_dir: Path,
        project_name: str,
    ) -> Path:
        """Write ready-to-send ComfyUI JSON payload to `output_dir/ig_comfy_payload.json`."""
        output_dir.mkdir(parents=True, exist_ok=True)
        payload = self.build_workflow_payload(script=script, project_name=project_name)
        payload_path = output_dir / "ig_comfy_payload.json"
        payload_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return payload_path


def create_media_engine(config: RuntimeConfig) -> MediaEngineInterface:
    """Instantiate the configured MediaEngineInterface strategy."""
    if config.media_engine_mode == "comfy_stub":
        return ComfyStubEngine()
    raise NotImplementedError(
        f"Media engine mode '{config.media_engine_mode}' is reserved for Phase 2 serverless ComfyUI integration."
    )
