"""Organização da transcrição clínica no formato SOAP usando LLM local (Ollama)."""

import json
import time

import httpx

from . import config, db
from .prompts import SOAP_SCHEMA, SYSTEM_PROMPT, USER_TEMPLATE


class LLMError(RuntimeError):
    pass


def _limpar_campos(resultado: dict) -> None:
    """Garante que alergias relatadas não sejam classificadas por engano como medicamentos em uso."""
    subj = resultado.get("soap", {}).get("subjetivo", {})
    alergias = [
        a.lower().split("(")[0].strip()
        for a in subj.get("alergias", [])
        if a and "não informado" not in a.lower() and "nenhuma" not in a.lower()
    ]
    meds = subj.get("medicamentos_em_uso", [])
    subj["medicamentos_em_uso"] = [
        m for m in meds if not any(len(a) >= 2 and a in m.lower() for a in alergias) and "alergia" not in m.lower()
    ]


async def listar_modelos() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{config.OLLAMA_URL}/api/tags")
            r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:  # noqa: BLE001
        return []


async def status() -> dict:
    """Verifica se o Ollama está no ar e se o modelo configurado está disponível."""
    cfg = db.obter_configuracoes()
    modelo_cfg = cfg.get("ollama_model") or config.OLLAMA_MODEL
    try:
        modelos = await listar_modelos()
        if not modelos:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(f"{config.OLLAMA_URL}/api/tags")
                r.raise_for_status()
        wanted = modelo_cfg if ":" in modelo_cfg else f"{modelo_cfg}:latest"
        return {"online": True, "modelo": modelo_cfg, "modelo_disponivel": wanted in modelos, "modelos_instalados": modelos}
    except Exception as exc:  # noqa: BLE001
        return {"online": False, "modelo": modelo_cfg, "erro": str(exc), "modelos_instalados": []}


async def gerar_soap(transcricao: str) -> dict:
    cfg = db.obter_configuracoes()
    modelo = cfg.get("ollama_model") or config.OLLAMA_MODEL
    try:
        temperatura = max(0.0, min(1.0, float(cfg.get("ollama_temperature", "0.15"))))
    except ValueError:
        temperatura = 0.15

    payload = {
        "model": modelo,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_TEMPLATE.format(transcricao=transcricao)},
        ],
        "format": SOAP_SCHEMA,
        "stream": False,
        "think": False,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
        "options": {"temperature": temperatura, "num_ctx": config.OLLAMA_NUM_CTX, "num_predict": 1024},
    }
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=config.OLLAMA_TIMEOUT) as client:
            r = await client.post(f"{config.OLLAMA_URL}/api/chat", json=payload)
    except httpx.HTTPError as exc:
        raise LLMError(f"Não foi possível falar com o Ollama em {config.OLLAMA_URL}: {exc}") from exc
    if r.status_code != 200:
        raise LLMError(f"Ollama respondeu {r.status_code}: {r.text[:300]}")

    data = r.json()
    try:
        resultado = json.loads(data["message"]["content"])
    except (KeyError, json.JSONDecodeError) as exc:
        raise LLMError("O modelo não devolveu um JSON válido.") from exc

    _limpar_campos(resultado)
    resultado["metricas"] = {
        "modelo": modelo,
        "tempo_processamento_s": round(time.perf_counter() - start, 2),
        "tokens_entrada": data.get("prompt_eval_count"),
        "tokens_saida": data.get("eval_count"),
    }
    return resultado
