"""Reglas puras sobre ofertas: emails, deduplicacion, cooldowns y deteccion de candidatos.

Sin IO ni IA: todo recibe datos y devuelve datos, para poder testearlo aislado.
"""
import re
import unicodedata
from datetime import datetime, timedelta

from jobhunter.constants import (
    FREE_EMAIL_DOMAINS,
    OFFER_COOLDOWN_DAYS,
    RECIPIENT_COOLDOWN_DAYS,
    UNKNOWN_COMPANY_MARKERS,
    UNKNOWN_COMPANY_VALUES,
)

_EMAIL_PATTERN = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
_NULL_EMAIL_VALUES = ("null", "none", "n/a", "no encontrado")
# Palabras del nombre mas cortas no sirven para relacionarlo con un correo.
_MIN_NAME_TOKEN_LEN = 3


def normalize_text(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def normalize_email(email):
    """Email en minusculas y sin espacios; "" si falta o es un marcador nulo."""
    value = str(email or "").strip().lower()
    return "" if value in _NULL_EMAIL_VALUES else value


def extract_emails(text):
    return list(set(re.findall(_EMAIL_PATTERN, text or "")))


# ── Cooldowns contra el historial ──

def _within_cutoff(app, cutoff):
    """True si la aplicacion es posterior al corte. Fecha ilegible cuenta como reciente."""
    try:
        return datetime.fromisoformat(app["date"]) > cutoff
    except Exception:
        return True


def _cutoff(cooldown_days):
    return datetime.now() - timedelta(days=cooldown_days)


def was_already_applied(applications, company, job_title, cooldown_days=OFFER_COOLDOWN_DAYS):
    """True si ya se aplico a la misma empresa + puesto dentro del cooldown."""
    cutoff = _cutoff(cooldown_days)
    normalized_company = normalize_text(company)
    normalized_title = normalize_text(job_title)
    return any(
        normalize_text(app.get("company", "")) == normalized_company
        and normalize_text(app.get("job_title", "")) == normalized_title
        and _within_cutoff(app, cutoff)
        for app in applications or []
    )


def was_recipient_contacted(applications, email, cooldown_days=RECIPIENT_COOLDOWN_DAYS):
    """True si ya se envio un correo a esa direccion dentro del cooldown.

    Compara contra sent_to (quien recibio el correo de verdad): los envios de
    prueba van al correo del usuario y por eso no bloquean al reclutador.
    """
    target = normalize_email(email)
    if not target:
        return False
    cutoff = _cutoff(cooldown_days)
    return any(
        normalize_email(app.get("sent_to")) == target and _within_cutoff(app, cutoff)
        for app in applications or []
    )


# ── Deduplicacion dentro de un lote ──

def _deduplicate(offers, key_fn):
    """Conserva la primera oferta de cada clave; las claves vacias no deduplican."""
    seen = set()
    deduped = []
    for offer in offers or []:
        key = key_fn(offer)
        if key and key in seen:
            continue
        seen.add(key)
        deduped.append(offer)
    return deduped


def deduplicate_offers_by_title_company(offers):
    return _deduplicate(offers, lambda o: (
        normalize_text(o.get("job_title", "")),
        normalize_text(o.get("company", "")),
    ))


def deduplicate_offers_by_recipient(offers):
    """Una sola oferta por destinatario, aunque titulo o empresa difieran."""
    return _deduplicate(offers, lambda o: normalize_email(o.get("contact_email")))


# ── Deteccion de publicaciones de candidatos ──

def is_personal_email(email):
    """True si el correo es de un proveedor gratuito (gmail, hotmail, ...)."""
    domain = normalize_email(email).rpartition("@")[2]
    return domain in FREE_EMAIL_DOMAINS


def is_unknown_company(company):
    """True si la empresa falta o la IA dejo claro que no la sabe ("Empresa", "No especificada", ...)."""
    normalized = normalize_text(company)
    return (normalized in UNKNOWN_COMPANY_VALUES
            or any(marker in normalized for marker in UNKNOWN_COMPANY_MARKERS))


def _strip_accents(value):
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def email_matches_name(email, name):
    """True si alguna palabra del nombre aparece en la parte local del correo.

    Ej: "Santiago Tomas Ayala" y santitomayala07@gmail.com.
    """
    local_part = re.sub(r"[^a-z]", "", normalize_email(email).partition("@")[0])
    if not local_part:
        return False
    tokens = re.findall(r"[a-z]+", _strip_accents(name).lower())
    return any(len(t) >= _MIN_NAME_TOKEN_LEN and t in local_part for t in tokens)


def looks_like_job_seeker_contact(offer):
    """True si el contacto parece el de un candidato y no el de una empresa.

    Exige las tres senales a la vez para no descartar reclutadores reales que
    usan gmail: correo personal, empresa desconocida y correo con el nombre
    de quien publico.
    """
    email = offer.get("contact_email")
    return (
        is_personal_email(email)
        and is_unknown_company(offer.get("company"))
        and email_matches_name(email, offer.get("author_name"))
    )
