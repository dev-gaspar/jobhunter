"""Adaptador de Google Gemini para la interfaz AIProvider."""
import math
import re
import time

import requests

from jobhunter.config import get_gemini_model
from jobhunter.constants import GEMINI_API_BASE

# 429 (rate limit) y 5xx son transitorios: se reintentan. El resto de 4xx
# (clave invalida, modelo inexistente, payload malo) fallaria igual otra vez.
RATE_LIMIT_STATUS = 429
# Excepcion: un 429 por limite diario tarda horas en renovarse, no se reintenta.
_DAILY_QUOTA_MARKER = "PerDay"
_RETRY_DELAY = re.compile(r"^(\d+(?:\.\d+)?)s$")  # "44883s"

# Marcadores de "bracketed paste" que algunas terminales envuelven al pegar.
_BRACKETED_PASTE = re.compile(r"\x1b\[20[01]~")
# Espacios, saltos de linea, tabs y caracteres de control/invisibles.
_INVISIBLE = re.compile(r"[\s\x00-\x1f\x7f​-‍﻿]")


def clean_api_key(key) -> str:
    """Normaliza una clave pegada por el usuario.

    Al copiar/pegar suelen colarse espacios, saltos de linea o caracteres
    invisibles. Como la clave viaja en un header HTTP, cualquiera de ellos
    haria fallar la peticion antes de llegar a Google.
    """
    return _INVISIBLE.sub("", _BRACKETED_PASTE.sub("", key or ""))


class GeminiAPIError(Exception):
    """Error HTTP de la API de Gemini, con el mensaje que devuelve Google.

    El mensaje nunca incluye la clave: viaja en un header, no en la URL.
    """

    def __init__(self, status_code: int, message: str):
        super().__init__("Gemini API " + str(status_code) + ": " + message)
        self.status_code = status_code
        self.message = message


class GeminiQuotaExhaustedError(GeminiAPIError):
    """Cuota diaria agotada: reintentar no sirve hasta que Google la renueve.

    str(error) es un mensaje en espanol listo para mostrar; el original de
    Google queda en .message. retry_after son segundos, o None si no lo indica.
    """

    def __init__(self, message: str, model: str, retry_after=None):
        super().__init__(RATE_LIMIT_STATUS, message)
        self.model = model
        self.retry_after = retry_after

    def __str__(self):
        text = "Se agoto la cuota diaria de Gemini para el modelo " + self.model + "."
        if self.retry_after:
            text += " Google indica reintentar en " + _format_wait(self.retry_after) + "."
        return text


def _format_wait(seconds: float) -> str:
    """Espera legible, redondeada hacia arriba al minuto: "12 h 29 min"."""
    hours, minutes = divmod(math.ceil(seconds / 60), 60)
    parts = []
    if hours:
        parts.append(str(hours) + " h")
    if minutes:
        parts.append(str(minutes) + " min")
    return " ".join(parts)


def _error_body(response) -> dict:
    """Objeto "error" del JSON de Google; {} si la respuesta no lo trae."""
    try:
        return response.json()["error"]
    except Exception:
        return {}


def _raise_for_error(response) -> None:
    """Lanza GeminiAPIError si la respuesta no es 2xx."""
    if response.status_code < 400:
        return
    message = _error_body(response).get("message") or response.reason or "error desconocido"
    raise GeminiAPIError(response.status_code, message)


def _raise_if_daily_quota(response, model: str) -> None:
    """Lanza GeminiQuotaExhaustedError si el 429 es por el limite diario.

    Google distingue los limites en details[].violations[].quotaId: los
    "PerMinute" pasan solos en segundos y se reintentan; los "PerDay" no.
    """
    error = _error_body(response)
    details = error.get("details") or []
    quota_ids = [v.get("quotaId") or "" for d in details for v in d.get("violations") or []]
    if not any(_DAILY_QUOTA_MARKER in quota_id for quota_id in quota_ids):
        return
    delays = [_RETRY_DELAY.match(d.get("retryDelay") or "") for d in details]
    retry_after = next((float(m.group(1)) for m in delays if m), None)
    raise GeminiQuotaExhaustedError(error.get("message") or "", model, retry_after)


def _is_transient(status_code: int) -> bool:
    """Cuota agotada (429) o servidor saturado (5xx): pasara solo, reintentable."""
    return status_code == RATE_LIMIT_STATUS or status_code >= 500


class GeminiProvider:
    """Cliente HTTP directo de Gemini con retry + backoff.

    No usa el SDK porque los wrappers oficiales anaden dependencias pesadas
    y el API es simple (POST JSON). Retry maneja 429 (rate limit), 500+ (server)
    y timeouts con backoff creciente. La clave va en el header x-goog-api-key,
    como indica la documentacion oficial (obligatorio para las auth keys "AQ.").
    """

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.api_key = clean_api_key(cfg["gemini_api_key"])
        self.model = get_gemini_model(cfg)

    def _model_url(self) -> str:
        return GEMINI_API_BASE + "/models/" + self.model

    def _url(self) -> str:
        return self._model_url() + ":generateContent"

    def _headers(self) -> dict:
        return {"x-goog-api-key": self.api_key}

    def _post(self, payload: dict, timeout: int):
        return requests.post(self._url(), json=payload, headers=self._headers(), timeout=timeout)

    def _request(self, payload: dict, max_retries: int = 3) -> str:
        last_transient = None  # ultima respuesta 429/5xx, para explicar el fallo final
        for attempt in range(max_retries):
            try:
                r = self._post(payload, timeout=60)
                if r.status_code == RATE_LIMIT_STATUS:
                    _raise_if_daily_quota(r, self.model)
                    last_transient = r
                    time.sleep((attempt + 1) * 10)
                    continue
                if r.status_code >= 500:
                    last_transient = r
                    time.sleep(5)
                    continue
                _raise_for_error(r)
                t = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if t.startswith("```"):
                    t = t.split("\n", 1)[1].rsplit("```", 1)[0]
                return t
            except requests.exceptions.Timeout:
                time.sleep(5)
                continue
            except GeminiAPIError:
                raise
            except Exception:
                if attempt == max_retries - 1:
                    raise
                time.sleep(3)
        if last_transient is not None:
            # Sin esto el usuario no sabe si es saturacion (503) o cuota agotada (429).
            _raise_for_error(last_transient)
        raise Exception("Gemini API: max retries exceeded")

    def check_access(self, timeout: int = 10) -> None:
        """Verifica que Google acepta la clave y el modelo existe para ella.

        Consulta los metadatos del modelo (GET models/{modelo}) en vez de generar
        texto: responde en menos de un segundo, no gasta cuota y no depende de lo
        saturado que este el modelo. Sin reintentos: es para el onboarding.
        Un 429/5xx solo llega despues de autenticar la clave, asi que no es un
        rechazo. Lanza GeminiAPIError si Google rechaza la clave o el modelo,
        o la excepcion de red de requests.
        """
        r = requests.get(self._model_url(), headers=self._headers(), timeout=timeout)
        if _is_transient(r.status_code):
            return
        _raise_for_error(r)

    def generate(self, prompt: str, *, temperature: float = 0.4) -> str:
        return self._request({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        })

    def generate_vision(
        self,
        prompt: str,
        img_b64: str,
        mime: str = "image/png",
        *,
        temperature: float = 0.3,
    ) -> str:
        return self._request({
            "contents": [{"parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": mime, "data": img_b64}},
            ]}],
            "generationConfig": {"temperature": temperature},
        })


# ── Wrappers legacy para callers existentes ──
# Durante la migracion los agentes siguen llamando call_gemini(cfg, ...).
# Estos wrappers instancian GeminiProvider por llamada. En fases posteriores
# los agentes se actualizaran para recibir un AIProvider inyectado.

def call_gemini(cfg, prompt):
    return GeminiProvider(cfg).generate(prompt)


def call_gemini_vision(cfg, prompt, img_b64, mime="image/png"):
    return GeminiProvider(cfg).generate_vision(prompt, img_b64, mime)
