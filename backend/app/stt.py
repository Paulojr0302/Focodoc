"""Transcrição de áudio local com faster-whisper (Whisper + CTranslate2)."""

import logging
import os
import sys
import threading
import time
from pathlib import Path

from . import config

log = logging.getLogger("stt")


def _register_cuda_dlls() -> None:
    """No Windows, as DLLs do CUDA instaladas via pip (nvidia-cublas-cu12,
    nvidia-cudnn-cu12) não ficam no PATH. Registramos as pastas manualmente."""
    if sys.platform != "win32":
        return
    try:
        import nvidia  # type: ignore
    except ImportError:
        return
    for base in nvidia.__path__:
        for bin_dir in Path(base).glob("*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


_register_cuda_dlls()

from faster_whisper import WhisperModel  # noqa: E402

_model: WhisperModel | None = None
_model_info: dict = {}
_lock = threading.Lock()


def _load_model() -> WhisperModel:
    global _model, _model_info
    if _model is not None:
        return _model

    attempts: list[tuple[str, str]] = []
    if config.WHISPER_DEVICE in ("auto", "cuda"):
        attempts.append(("cuda", config.WHISPER_COMPUTE_TYPE or "int8_float16"))
    if config.WHISPER_DEVICE in ("auto", "cpu"):
        attempts.append(("cpu", config.WHISPER_COMPUTE_TYPE or "int8"))

    last_error: Exception | None = None
    for device, compute_type in attempts:
        try:
            log.info("Carregando Whisper '%s' em %s (%s)...", config.WHISPER_MODEL, device, compute_type)
            model = WhisperModel(config.WHISPER_MODEL, device=device, compute_type=compute_type)
            # Teste rápido: garante que o dispositivo realmente funciona (ex.: DLLs CUDA presentes).
            import numpy as np

            list(model.transcribe(np.zeros(16000, dtype=np.float32), language="pt")[0])
            _model = model
            _model_info = {"model": config.WHISPER_MODEL, "device": device, "compute_type": compute_type}
            log.info("Whisper pronto: %s", _model_info)
            return model
        except Exception as exc:  # noqa: BLE001
            log.warning("Falha ao carregar Whisper em %s: %s", device, exc)
            last_error = exc
    raise RuntimeError(f"Não foi possível carregar o Whisper: {last_error}")


def model_info() -> dict:
    return dict(_model_info) or {"model": config.WHISPER_MODEL, "device": "não carregado"}


def warmup() -> None:
    with _lock:
        _load_model()


def transcribe(audio_path: str) -> dict:
    """Transcreve um arquivo de áudio (webm, wav, mp3, m4a, ogg...)."""
    with _lock:
        model = _load_model()
        start = time.perf_counter()
        segments, info = model.transcribe(
            audio_path,
            language=config.WHISPER_LANGUAGE or None,
            vad_filter=True,  # remove silêncios longos
            beam_size=5,
            initial_prompt="Consulta médica em português entre médico e paciente.",
        )
        segs = [
            {"inicio": round(s.start, 2), "fim": round(s.end, 2), "texto": s.text.strip()}
            for s in segments
        ]
        elapsed = time.perf_counter() - start

    return {
        "texto": " ".join(s["texto"] for s in segs).strip(),
        "segmentos": segs,
        "duracao_audio_s": round(info.duration, 1),
        "tempo_processamento_s": round(elapsed, 2),
        **{f"whisper_{k}": v for k, v in model_info().items()},
    }
