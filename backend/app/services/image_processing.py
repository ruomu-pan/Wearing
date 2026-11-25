from __future__ import annotations

import os
import threading
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


MODEL_HOME = Path(__file__).resolve().parents[2] / "models"
os.environ.setdefault("U2NET_HOME", str(MODEL_HOME))
_REMBG_SESSION = None
_REMBG_REMOVE = None
_REMBG_LOCK = threading.Lock()
_ONNX_SESSION = None


def _prepare_image(data: bytes, max_side: int = 1280) -> Image.Image:
    image = Image.open(BytesIO(data)).convert("RGB")
    if max(image.size) > max_side:
        image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return image


def _model_bytes(cutout: Image.Image) -> bytes:
    white = Image.new("RGBA", cutout.size, "white")
    white.alpha_composite(cutout)
    buffer = BytesIO()
    white.convert("RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _fast_cutout(data: bytes) -> tuple[bytes, bytes, bool]:
    """针对纯色背景的快速连通/色差抠图，适合批量上传。"""
    source = _prepare_image(data)
    rgba = source.convert("RGBA")
    array = np.asarray(rgba).astype(np.int16)
    rgb = array[:, :, :3]
    edge = np.concatenate(
        [rgb[0, :, :], rgb[-1, :, :], rgb[:, 0, :], rgb[:, -1, :]],
        axis=0,
    )
    background = np.median(edge, axis=0)
    edge_distance = np.linalg.norm(edge - background, axis=1)
    threshold = float(np.clip(np.percentile(edge_distance, 75) * 1.8 + 12, 24, 62))
    distance = np.linalg.norm(rgb - background, axis=2)
    alpha = np.where(distance <= threshold, 0, 255).astype(np.uint8)
    if alpha.size == 0 or np.count_nonzero(alpha) < alpha.size * 0.05:
        return data, data, False
    array[:, :, 3] = alpha
    cutout = Image.fromarray(array, mode="RGBA")
    bbox = cutout.getbbox()
    if bbox:
        left, top, right, bottom = bbox
        pad = 12
        cutout = cutout.crop(
            (
                max(0, left - pad),
                max(0, top - pad),
                min(cutout.width, right + pad),
                min(cutout.height, bottom + pad),
            )
        )
    save_buffer = BytesIO()
    cutout.save(save_buffer, format="PNG", optimize=True)
    return _model_bytes(cutout), save_buffer.getvalue(), True


def _get_onnx_session():
    global _ONNX_SESSION
    with _REMBG_LOCK:
        if _ONNX_SESSION is None:
            import onnxruntime as ort

            model_path = MODEL_HOME / "u2netp.onnx"
            if not model_path.is_file():
                raise FileNotFoundError(f"抠图模型不存在: {model_path}")
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            _ONNX_SESSION = ort.InferenceSession(
                str(model_path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        return _ONNX_SESSION


def _onnx_cutout(data: bytes) -> tuple[bytes, bytes, bool]:
    session = _get_onnx_session()
    source = _prepare_image(data)
    rgb = source.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS)
    array = np.asarray(rgb).astype(np.float32)
    array /= max(float(array.max()), 1e-6)
    mean = np.array((0.485, 0.456, 0.406), dtype=np.float32)
    std = np.array((0.229, 0.224, 0.225), dtype=np.float32)
    array = (array - mean) / std
    tensor = array.transpose((2, 0, 1))[None, :, :, :].astype(np.float32)
    output = session.run(None, {session.get_inputs()[0].name: tensor})[0][:, 0, :, :]
    prediction = output[0]
    low, high = float(prediction.min()), float(prediction.max())
    prediction = (prediction - low) / max(high - low, 1e-6)
    mask = Image.fromarray((prediction.clip(0, 1) * 255).astype(np.uint8), mode="L")
    mask = mask.resize(source.size, Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1.2))
    mask = mask.point(lambda value: 255 if value >= 64 else 0)
    cutout = source.convert("RGBA")
    cutout.putalpha(mask)
    bbox = cutout.getbbox()
    if not bbox:
        return data, data, False
    pad = 12
    cutout = cutout.crop(
        (
            max(0, bbox[0] - pad),
            max(0, bbox[1] - pad),
            min(cutout.width, bbox[2] + pad),
            min(cutout.height, bbox[3] + pad),
        )
    )
    save_buffer = BytesIO()
    cutout.save(save_buffer, format="PNG", optimize=True)
    return _model_bytes(cutout), save_buffer.getvalue(), True


def process_clothing_image(
    data: bytes,
    original_mime: str,
    provider: str = "fast",
) -> tuple[bytes, str, bytes, str, str]:
    """返回模型输入图、模型 MIME、保存图、保存 MIME 和抠图方式。"""
    if provider == "rembg":
        try:
            model, saved, removed = _onnx_cutout(data)
            if removed:
                return model, "image/png", saved, "image/png", "onnx_u2netp"
        except Exception:
            pass
    try:
        model, saved, removed = _fast_cutout(data)
        if removed:
            return model, "image/png", saved, "image/png", "fast_chroma"
    except Exception:
        pass
    return data, original_mime, data, original_mime, "original"
