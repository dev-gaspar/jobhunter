# -*- coding: utf-8 -*-
"""Agente 1: filtra posts de LinkedIn y detecta ofertas reales relevantes al perfil."""
import json

from jobhunter.ai.gemini import GeminiQuotaExhaustedError, call_gemini, call_gemini_vision
from jobhunter.offers import extract_emails, normalize_email

# search_languages ("1"=es, "2"=en, "3"=es+en) tambien define en que idiomas
# puede estar escrita la publicacion. Gate deterministico ademas de la regla
# del prompt: Gemini dejaba pasar posts en portugues porque "no requieren"
# el idioma explicitamente.
ALLOWED_LANGS = {"1": ("es",), "2": ("en",), "3": ("es", "en")}
LANG_NAMES = {"es": "espanol", "en": "ingles"}

# Tipo de publicacion que devuelve el modelo. Los posts de candidatos que dejan
# su propio correo ("busco empleo, escribanme a ...") se colaban como ofertas.
POST_TYPE_JOB_SEEKER = "job_seeker"
JOB_SEEKER_REASON = "publicacion de una persona que busca empleo, no de una empresa"


def enforce_post_type_gate(a):
    """Descarta la publicacion si el modelo la clasifico como de un candidato."""
    if (a.get("post_type") or "").strip().lower() == POST_TYPE_JOB_SEEKER:
        a["is_job"] = False
        a["is_relevant"] = False
        a["relevance_reason"] = JOB_SEEKER_REASON
    return a


def resolve_contact_email(a, emails):
    """Deja en contact_email solo un correo que aparezca en la publicacion.

    Si el modelo devuelve uno que no esta en el post (inventado o mal copiado),
    usa el primero encontrado en el post; si no hay ninguno, None.
    """
    found = [normalize_email(e) for e in emails if normalize_email(e)]
    proposed = normalize_email(a.get("contact_email"))
    a["contact_email"] = proposed if proposed in found else (found[0] if found else None)
    return a


def allowed_languages(cfg):
    return ALLOWED_LANGS.get(str(cfg.get("search_languages", "3")), ("es", "en"))


def enforce_language_gate(a, cfg):
    """Marca is_relevant=False si la publicacion esta en un idioma no configurado."""
    if not a.get("is_job") or not a.get("is_relevant", True):
        return a
    lang = (a.get("language") or "").strip().lower()[:2]
    if not lang:
        return a
    allowed = allowed_languages(cfg)
    if lang not in allowed:
        nombres = ", ".join(LANG_NAMES.get(x, x) for x in allowed)
        a["is_relevant"] = False
        a["relevance_reason"] = (
            "publicacion en idioma '" + lang + "': el perfil solo busca ofertas en " + nombres
        )
    return a


def _not_analyzed(reason):
    """Resultado de un post que la IA no pudo analizar (no es un descarte)."""
    return {"is_job": False, "analysis_failed": True, "relevance_reason": reason}


def agent_filter(cfg, text, ss=None):
    """Analiza un post de LinkedIn y devuelve dict con is_job / is_relevant / datos.

    Si la IA falla marca analysis_failed=True. La cuota diaria agotada se
    propaga (GeminiQuotaExhaustedError): afecta a todos los posts siguientes.
    """
    emails = extract_emails(text)
    if ss:
        try:
            r = call_gemini_vision(
                cfg,
                'Extrae emails y detalles de este post LinkedIn. JSON: {"email":"email o null","details":"detalles"}',
                ss,
            )
            d = json.loads(r)
            if d.get("email") and d["email"] != "null":
                emails.append(d["email"])
            if d.get("details"):
                text += "\n" + d["details"]
        except GeminiQuotaExhaustedError:
            raise
        except Exception:
            pass

    profile = cfg.get("profile", {})
    job_types = cfg.get("job_types_raw", "")
    profile_summary = profile.get("summary", "")
    profile_skills = profile.get("skills", {})
    work_mode_label = cfg.get("work_mode_label", "Cualquiera")
    user_location = cfg.get("user_location", "")
    user_languages = cfg.get("user_languages", [])
    user_langs_str = (
        ", ".join(lang["language"] + " (" + lang["level"] + ")" for lang in user_languages)
        if user_languages else "No especificados"
    )
    user_location_line = "- Ubicacion del candidato: " + user_location if user_location else ""

    work_mode_rule = ""
    if work_mode_label.lower() == "remoto":
        work_mode_rule = "- SOLO ofertas remotas o que permitan trabajo remoto. Descartar presenciales y hibridas."
    elif work_mode_label.lower() == "hibrido":
        work_mode_rule = f"- SOLO ofertas hibridas o remotas. Si es hibrida/presencial, debe ser compatible con la ubicacion del candidato: {user_location}"
    elif work_mode_label.lower() == "presencial":
        work_mode_rule = f"- SOLO ofertas presenciales o hibridas compatibles con la ubicacion del candidato: {user_location}"

    emails_line = ", ".join(emails) if emails else "ninguno"
    skills_str = json.dumps(profile_skills) if isinstance(profile_skills, dict) else str(profile_skills)[:500]
    allowed = allowed_languages(cfg)
    allowed_line = " o ".join(LANG_NAMES.get(x, x) + " (" + x + ")" for x in allowed)

    prompt = f"""ROLE: Eres un agente especializado en filtrar ofertas de trabajo de LinkedIn.
Tu unico trabajo es analizar publicaciones y determinar si contienen ofertas REALES y RELEVANTES para este candidato.

PERFIL DEL CANDIDATO:
- Busca empleo como: {job_types}
- Modalidad preferida: {work_mode_label}
{user_location_line}
- Idiomas del candidato: {user_langs_str}
- Resumen: {profile_summary[:300]}
- Habilidades: {skills_str}

PUBLICACION:
{text[:4000]}

EMAILS ENCONTRADOS EN EL TEXTO: {emails_line}

TIPO DE PUBLICACION (campo post_type):
- "hiring": una empresa, reclutador o hiring manager BUSCA candidatos. Ej: "buscamos", "estamos contratando", "we are hiring", "envia tu CV a".
- "job_seeker": quien publica BUSCA EMPLEO para si mismo y deja SU propio correo. Ej: "busco trabajo/empleo/oportunidad", "open to work", "#opentowork", "estoy disponible", "comparto mi CV", "escribanme para propuestas". Es job_seeker aunque mencione tecnologias, vacantes o seniority.
- "other": cualquier otra cosa (cursos, logros, noticias, publicidad).
- Si post_type NO es "hiring", entonces is_job=false.

REGLAS DE FILTRADO:
- Solo ofertas de TRABAJO reales (no cursos, certificaciones, logros personales, contenido general, publicidad)
- NUNCA es oferta una publicacion de alguien que busca empleo para si mismo (post_type "job_seeker")
- Relevante si el puesto tiene relacion con lo que busca el candidato: {job_types}
{work_mode_rule}
- Si la oferta REQUIERE un idioma con nivel avanzado o fluido que el candidato NO tiene a ese nivel, marcar is_relevant=false. Los idiomas del candidato son: {user_langs_str}
- La publicacion debe estar escrita en {allowed_line}. Si esta escrita en OTRO idioma (por ejemplo portugues), marcar is_relevant=false aunque no exija ese idioma explicitamente
- Extraer SIEMPRE el email si existe en el texto. contact_email debe copiarse TAL CUAL de la publicacion; nunca lo inventes ni lo completes
- Extraer empresa, titulo, descripcion COMPLETA con todos los detalles
- Extraer requisitos especificos (habilidades, herramientas, anos de experiencia, idiomas, etc.)
- Si la publicacion tiene multiples ofertas, toma la mas relevante para el candidato
- DETECTAR el idioma en que esta escrita la publicacion (es, en, pt, etc.)

JSON:
{{"post_type": "hiring/job_seeker/other", "is_job": true/false, "job_title": "titulo exacto del puesto", "company": "empresa", "description": "descripcion DETALLADA incluyendo responsabilidades y lo que se espera del candidato", "requirements": "TODOS los requisitos mencionados", "contact_email": "email@empresa.com o null", "contact_name": "nombre de quien publica", "location": "ubicacion", "work_mode": "remote/hybrid/onsite/unknown", "salary": "salario o null", "language": "es/en/pt/fr/etc", "is_relevant": true/false, "relevance_reason": "razon concreta"}}

Si NO es oferta: {{"post_type": "job_seeker/other", "is_job": false, "relevance_reason": "razon"}}
SOLO JSON valido."""

    try:
        a = json.loads(call_gemini(cfg, prompt))
    except GeminiQuotaExhaustedError:
        raise
    except Exception as e:
        return _not_analyzed(str(e))
    if not isinstance(a, dict):
        return _not_analyzed("respuesta del modelo sin formato valido")
    resolve_contact_email(a, emails)
    enforce_post_type_gate(a)
    return enforce_language_gate(a, cfg)
