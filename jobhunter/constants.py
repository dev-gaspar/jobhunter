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

VERSION = "2.0.2"

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

# Modelos vigentes segun https://ai.google.dev/gemini-api/docs/models.
# Los 2.5 se retiraron (dic-2026) y las claves nuevas no tienen acceso a ellos.
# El primero es el default: el setup del CLI lo ofrece como opcion 1.
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_MODELS = [
    DEFAULT_GEMINI_MODEL,
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.1-flash-lite",
    "gemini-4-carbon",
    "gemini-3.1-pro-preview",
]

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
