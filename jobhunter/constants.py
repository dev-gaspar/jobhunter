"""Constantes globales de JobHunter: versiones, paths, banners, modelos."""
import os
import sys


def _resolve_base_dir():
    """Raiz de datos: JOBHUNTER_HOME > ~/.jobhunter (app congelada) > raiz del repo."""
    env = os.environ.get("JOBHUNTER_HOME")
    if env:
        return env
    if getattr(sys, "frozen", False):
        d = os.path.join(os.path.expanduser("~"), ".jobhunter")
        os.makedirs(d, exist_ok=True)
        return d
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


BASE_DIR = _resolve_base_dir()

CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
SESSION_DIR = os.path.join(BASE_DIR, ".session")
KB_PATH = os.path.join(BASE_DIR, "knowledge.json")

VERSION = "2.1.0"

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

# Modelos vigentes segun https://ai.google.dev/gemini-api/docs/models.
# Los 2.5 se retiraron (dic-2026) y las claves nuevas no tienen acceso a ellos.
# El primero es el default: el setup del CLI lo ofrece como opcion 1.
# Es un Flash-Lite por la cuota gratuita: 500 peticiones al dia frente a las 20
# de los Flash, y una busqueda gasta 1 por cada post con email.
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
GEMINI_MODELS = [
    DEFAULT_GEMINI_MODEL,
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-4-carbon",
    "gemini-3.1-pro-preview",
]

# ── Reglas de envio ──
# Dias sin volver a aplicar a la misma empresa + puesto.
OFFER_COOLDOWN_DAYS = 30
# Dias sin volver a escribir a la misma direccion de correo, sea cual sea la oferta.
RECIPIENT_COOLDOWN_DAYS = 60

# Proveedores de correo personal: un reclutador puede usarlos, pero junto con
# empresa desconocida y un correo con el nombre del autor delatan a un candidato.
FREE_EMAIL_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "hotmail.com", "outlook.com", "live.com",
    "yahoo.com", "icloud.com", "proton.me", "protonmail.com", "gmx.com",
})

# Valores de empresa (ya normalizados con offers.normalize_text) que equivalen
# a "desconocida". "Confidencial" se excluye: lo usan reclutadores reales.
UNKNOWN_COMPANY_VALUES = frozenset({
    "", "empresa", "company", "na", "null", "none",
})
# Fragmentos (normalizados) que la IA escribe cuando no sabe la empresa, a veces
# dentro de un texto inventado: "Airline/Aviation domain (company name not specified)".
UNKNOWN_COMPANY_MARKERS = (
    "noespecificad", "notspecified", "nomencionad", "notmentioned",
    "desconocid", "unknown", "companyname",
)

TIME_FILTERS = {
    "24h": "past-24h",
    "week": "past-week",
    "month": "past-month",
}

BACK = "<"

BANNER_LARGE = """\
[bold cyan]
      ╦╔═╗╔╗  ╦ ╦╦ ╦╔╗╔╔╦╗╔═╗╦═╗
      ║║ ║╠╩╗ ╠═╣║ ║║║║ ║ ║╣ ╠╦╝
     ╚╝╚═╝╚═╝ ╩ ╩╚═╝╝╚╝ ╩ ╚═╝╩╚═ [white]AI[/white][/bold cyan]
[dim]  ──────────────────────────────────────
  Busqueda de empleo automatizada con IA
  Playwright + Gemini + Gmail  •  v{version}[/dim]
"""

BANNER_SMALL = """\
[bold cyan]  ╦╔═╗╔╗ ╦ ╦╦ ╦╔╗╔╔╦╗╔═╗╦═╗ [white]AI[/white]
  ║║ ║╠╩╗╠═╣║ ║║║║ ║ ║╣ ╠╦╝
 ╚╝╚═╝╚═╝╩ ╩╚═╝╝╚╝ ╩ ╚═╝╩╚═[/bold cyan]
[dim]  v{version}[/dim]
"""
