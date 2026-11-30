"""
utils/ollama_client.py
──────────────────────────────────────────────────────────────────────────────
Cliente centralizado para comunicação com o Ollama local.

Justificativa acadêmica (HAPM):
  - 100% privacidade de dados corporativos (zero cloud)
  - Zero custo de infraestrutura
  - Imune a Rate Limits / erros 429
  - Independência de conexão externa
──────────────────────────────────────────────────────────────────────────────
"""
import os
import json
import asyncio
import logging
import httpx

# Logger local para evitar dependência circular com utils.logger
_logger = logging.getLogger("OllamaClient")
if not _logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s | %(name)s | %(levelname)s | %(message)s"))
    _logger.addHandler(_h)
    _logger.setLevel(logging.INFO)

# ─── Configuração via .env ─────────────────────────────────────────────────────
OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL: str    = os.getenv("OLLAMA_MODEL", "llama3")


# ─── Health Check ──────────────────────────────────────────────────────────────

async def health_check() -> dict:
    """
    Verifica se o Ollama está rodando e se o modelo configurado está disponível.

    Returns:
        dict com status, url, active_model, model_available, available_models
    """
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                tags_data       = response.json()
                available       = [m["name"] for m in tags_data.get("models", [])]
                model_available = any(OLLAMA_MODEL in m for m in available)
                return {
                    "status":          "online",
                    "url":             OLLAMA_BASE_URL,
                    "active_model":    OLLAMA_MODEL,
                    "model_available": model_available,
                    "available_models": available,
                }
            return {"status": "error", "url": OLLAMA_BASE_URL, "active_model": OLLAMA_MODEL}
    except httpx.ConnectError:
        return {
            "status":          "offline",
            "url":             OLLAMA_BASE_URL,
            "active_model":    OLLAMA_MODEL,
            "model_available": False,
            "hint":            f"Execute: ollama serve && ollama pull {OLLAMA_MODEL}",
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


async def gpu_in_use() -> bool | None:
    """Detecção barata do modo de execução, via `/api/ps` (metadados, não inferência).

    Returns:
        True  — há modelo carregado com camadas em VRAM (offload ativo)
        False — modelo carregado inteiramente em CPU
        None  — indeterminado (nenhum modelo carregado ainda, ou Ollama fora do ar).
                O chamador deve assumir CPU e declarar a premissa: superestimar o
                tempo é preferível a prometer um número que não se cumpre.
    """
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{OLLAMA_BASE_URL}/api/ps")
            if response.status_code != 200:
                return None
            models = response.json().get("models", [])
            if not models:
                return None
            return any((m.get("size_vram") or 0) > 0 for m in models)
    except Exception:
        return None


# ─── Geração JSON ──────────────────────────────────────────────────────────────

async def generate_json(
    prompt:     str,
    temperature: float = 0.1,
    timeout:    float  = 120.0,
    max_tokens: int    = 1024,
    retries:    int    = 3,
    num_ctx:    int | None = None,
) -> str:
    """
    Envia um prompt ao Ollama e retorna a resposta como string.
    O parâmetro `format: "json"` força o modelo a retornar JSON válido.

    Args:
        prompt:      Prompt completo para o modelo.
        temperature: 0.0 = determinístico, 1.0 = criativo.
        timeout:     Timeout em segundos (Llama3 local pode ser lento na 1ª call).
        max_tokens:  Máximo de tokens gerados.
        retries:     Tentativas com backoff exponencial em caso de falha.
        num_ctx:     Janela de contexto. O llama3 SUPORTA 8192, mas o Modelfile não
                     define `num_ctx` e o Ollama cai no default dele (2048/4096) —
                     prompt longo + geração longa estouram a janela e o JSON volta
                     truncado. Chamadas em lote precisam passar isto explicitamente.

    Returns:
        String JSON da resposta do modelo.

    Raises:
        ConnectionError: Se o Ollama não estiver disponível após todas as tentativas.
    """
    last_error = None
    options = {
        "temperature": temperature,
        "top_p":       0.9,
        "num_predict": max_tokens,
    }
    if num_ctx:
        options["num_ctx"] = num_ctx

    for attempt in range(retries):
        try:
            _logger.info(
                f"Ollama call — tentativa {attempt + 1}/{retries} | "
                f"model={OLLAMA_MODEL} | temp={temperature} | max_tokens={max_tokens}"
                + (f" | num_ctx={num_ctx}" if num_ctx else "")
            )
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{OLLAMA_BASE_URL}/api/generate",
                    json={
                        "model":  OLLAMA_MODEL,
                        "prompt": prompt,
                        "stream": False,
                        "format": "json",          # <── força saída JSON válida
                        "options": options,
                    },
                )
                response.raise_for_status()
                raw = response.json().get("response", "{}")
                _logger.info(f"Ollama respondeu com {len(raw)} chars.")
                return raw

        except httpx.ConnectError as e:
            last_error = e
            _logger.error(
                f"[Tentativa {attempt + 1}] Ollama offline em {OLLAMA_BASE_URL}. "
                f"Execute: 'ollama serve' e 'ollama pull {OLLAMA_MODEL}'"
            )
        except httpx.TimeoutException as e:
            last_error = e
            _logger.warning(f"[Tentativa {attempt + 1}] Timeout após {timeout}s.")
        except Exception as e:
            last_error = e
            _logger.error(f"[Tentativa {attempt + 1}] Erro inesperado: {e}")

        if attempt < retries - 1:
            wait = 2 ** attempt  # backoff: 1s → 2s → 4s
            _logger.info(f"Aguardando {wait}s antes da próxima tentativa…")
            await asyncio.sleep(wait)

    raise ConnectionError(
        f"Ollama falhou após {retries} tentativas. Último erro: {last_error}"
    )


# ─── Parse seguro de JSON ──────────────────────────────────────────────────────

def safe_parse_json(raw: str) -> dict:
    """
    Parseia JSON de forma robusta, lidando com respostas levemente malformadas do LLM.
    Tenta 3 estratégias em sequência.

    Args:
        raw: String retornada pelo Ollama.

    Returns:
        dict com os dados ou {} em caso de falha total.
    """
    if not raw:
        return {}

    # Estratégia 1: parse direto
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Estratégia 2: extrai primeiro bloco {...}
    try:
        start = raw.find("{")
        end   = raw.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(raw[start:end])
    except json.JSONDecodeError:
        pass

    # Estratégia 3: remove markdown fences e tenta de novo
    try:
        cleaned = raw.replace("```json", "").replace("```", "").strip()
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    _logger.warning(f"Não foi possível parsear JSON. Preview: {raw[:200]!r}")
    return {}