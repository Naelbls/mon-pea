import hashlib
import re
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

FALLBACK_GEMINI_MODEL = "gemini-2.5-flash"

OCCASIONS_VALIDES = [
    "Soirée entre amis",
    "Afterwork détente",
    "Date",
    "Anniversaire / Fête",
]
ALIMENTATIONS_VALIDES = [
    "Peu importe",
    "classique",
    "vegetarien",
    "halal",
    "sans_gluten",
]
CATEGORIES_VALIDES = {"bar", "restaurant", "activite"}


class BriefSortieIA(BaseModel):
    transcription: str = Field(
        description="Transcription fidèle en français de ce que l'utilisateur a dit ou écrit"
    )
    quartiers: list[str] = Field(
        default_factory=list,
        description="Liste exacte des quartiers demandés parmi ceux disponibles. Liste vide si aucun quartier précisé.",
    )
    categories: list[str] = Field(
        default_factory=list,
        description="Sous-ensemble parmi bar, restaurant, activite. Liste vide si non précisé.",
    )
    budget_max_lieu: int | None = Field(
        default=None,
        ge=10,
        le=120,
        description="Budget max par lieu en euros (10 à 120). None si non précisé.",
    )
    budget_soiree: int | None = Field(
        default=None,
        ge=15,
        le=200,
        description="Budget total visé pour toute la soirée par personne (15 à 200). None si non précisé.",
    )
    alimentation: str = Field(
        default="Peu importe",
        description="Uniquement : Peu importe, classique, vegetarien, halal ou sans_gluten",
    )
    hh_uniquement: bool = Field(
        default=False,
        description="True UNIQUEMENT si l'utilisateur ne veut que des bars en Happy Hour (False s'il demande aussi un resto ou une activité).",
    )
    occasion: str = Field(
        default="Soirée entre amis",
        description="Uniquement parmi : Soirée entre amis, Afterwork détente, Date, Anniversaire / Fête",
    )
    nb_personnes: int | None = Field(
        default=None,
        ge=2,
        le=20,
        description="Nombre de personnes dans le groupe (2 à 20). None si non précisé.",
    )
    note_libre: str = Field(
        default="",
        description="Envie précise à transmettre au scénariste (ex: côte de bœuf puis pinte pas chère, fléchettes, ambiance calme)",
    )


def compute_audio_hash(audio_bytes: bytes) -> str:
    """Empreinte unique d'un enregistrement pour éviter tout double appel API."""
    return hashlib.sha256(audio_bytes).hexdigest()


def _candidate_models(model_name: str) -> list[str]:
    models = [model_name]
    if model_name != FALLBACK_GEMINI_MODEL:
        models.append(FALLBACK_GEMINI_MODEL)
    return models


def _normalize_brief(raw: dict[str, Any], quartiers_disponibles: list[str]) -> dict[str, Any]:
    """Aligne strictement les champs retournés sur les options exactes de l'interface."""
    quartier_lookup = {q.lower(): q for q in quartiers_disponibles}
    quartiers_ok: list[str] = []
    for q in raw.get("quartiers") or []:
        q_low = str(q).strip().lower()
        if q_low in quartier_lookup:
            match = quartier_lookup[q_low]
        else:
            match = next(
                (real for low, real in quartier_lookup.items() if q_low in low or low in q_low),
                None,
            )
        if match and match not in quartiers_ok:
            quartiers_ok.append(match)

    categories_ok = [
        c.strip().lower()
        for c in (raw.get("categories") or [])
        if str(c).strip().lower() in CATEGORIES_VALIDES
    ]
    # Déduplication en gardant l'ordre
    categories_ok = list(dict.fromkeys(categories_ok))

    alim = str(raw.get("alimentation") or "Peu importe").strip()
    if alim not in ALIMENTATIONS_VALIDES:
        alim = "Peu importe"

    occasion = str(raw.get("occasion") or "Soirée entre amis").strip()
    if occasion not in OCCASIONS_VALIDES:
        occasion = "Soirée entre amis"

    # Sécurité : ne jamais activer hh_uniquement si resto ou activité demandé
    hh_only = bool(raw.get("hh_uniquement", False))
    if "restaurant" in categories_ok or "activite" in categories_ok:
        hh_only = False

    budget_lieu = raw.get("budget_max_lieu")
    budget_soiree = raw.get("budget_soiree")
    if budget_lieu is not None:
        budget_lieu = max(10, min(120, int(budget_lieu)))
    if budget_soiree is not None:
        budget_soiree = max(15, min(200, int(budget_soiree)))
    # Si seul le budget soirée est mentionné, on s'assure que le plafond/lieu ne bloque pas
    if budget_lieu is None and budget_soiree is not None:
        budget_lieu = max(10, min(120, budget_soiree))

    nb_pers = raw.get("nb_personnes")
    if nb_pers is not None:
        nb_pers = max(2, min(20, int(nb_pers)))

    return {
        "transcription": str(raw.get("transcription") or "").strip(),
        "quartiers": quartiers_ok,
        "categories": categories_ok,
        "budget_max_lieu": budget_lieu,
        "budget_soiree": budget_soiree,
        "alimentation": alim,
        "hh_uniquement": hh_only,
        "occasion": occasion,
        "nb_personnes": nb_pers,
        "note_libre": str(raw.get("note_libre") or "").strip(),
    }


def _build_prompt(quartiers_disponibles: list[str], extra_text: str = "") -> str:
    bloc_texte = f"\nDEMANDE UTILISATEUR :\n{extra_text}\n" if extra_text else ""
    return f"""
Tu es l'assistant vocal d'AYO, une appli de sorties à Paris.
Écoute/lis la demande de l'utilisateur et extrais les paramètres de sa soirée en JSON strict.

QUARTIERS DISPONIBLES DANS LA BASE :
{quartiers_disponibles}

RÈGLES STRICTES :
1. 'transcription' : retranscris fidèlement en français ce que l'utilisateur a dit.
2. 'quartiers' : ne mets QUE des noms exacts issus de la liste ci-dessus. Si l'utilisateur cite une rue ou un repère connu (ex: rue Princesse -> Saint-Germain-des-Prés, Panthéon -> Quartier Latin, Champs-Élysées -> Arc de Triomphe), fais le rapprochement. Si aucun secteur n'est cité, renvoie [].
3. 'categories' : parmi ["bar", "restaurant", "activite"]. Si l'utilisateur demande un dîner/viande/gastro puis un verre, renvoie ["restaurant", "bar"]. Si non précisé, renvoie [].
4. 'hh_uniquement' : mets True UNIQUEMENT si l'utilisateur cherche exclusivement un bar en Happy Hour. S'il veut un restaurant ou une activité + un bar en Happy Hour, mets False (sinon les restaurants sont masqués) et note l'envie de Happy Hour dans 'note_libre'.
5. 'budget_max_lieu' (10 à 120 €) et 'budget_soiree' (15 à 200 €) : si un budget global est cité (ex: "max 80 €"), renseigne les deux de manière cohérente.
6. 'alimentation' : parmi {ALIMENTATIONS_VALIDES}.
7. 'occasion' : parmi {OCCASIONS_VALIDES}.
8. 'note_libre' : résume en 1 phrase courte les envies spécifiques (ex: "Côte de bœuf ou gastro, puis bar avec pinte abordable").
{bloc_texte}
"""


def _fallback_parse_text(text: str, quartiers_disponibles: list[str]) -> dict[str, Any]:
    """Parseur Python local si les serveurs Gemini sont indisponibles sur un brief texte."""
    low = text.lower()

    quartiers = [q for q in quartiers_disponibles if q.lower() in low]
    if "princesse" in low and "Saint-Germain-des-Prés" in quartiers_disponibles:
        quartiers.append("Saint-Germain-des-Prés")
    quartiers = list(dict.fromkeys(quartiers))

    categories = []
    if any(k in low for k in ("bar", "pinte", "verre", "bière", "cocktail", "pub", "apéro", "happy hour", "hh")):
        categories.append("bar")
    if any(k in low for k in ("resto", "restaurant", "manger", "dîner", "diner", "viande", "bœuf", "boeuf", "gastro", "bistrot")):
        categories.append("restaurant")
    if any(k in low for k in ("escape", "bowling", "activité", "activite", "jeu", "arcade")):
        categories.append("activite")

    nb_match = re.search(r"\b(?:on est|nous sommes|groupe de|à)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:pers|potes|amis)\b", low)
    nb_pers = int(nb_match.group(1) or nb_match.group(2)) if nb_match else None

    eur_match = re.search(r"(\d{2,3})\s*(?:€|euros?|balles)", low)
    budget = int(eur_match.group(1)) if eur_match else None

    alim = "Peu importe"
    if "halal" in low:
        alim = "halal"
    elif "végé" in low or "vege" in low:
        alim = "vegetarien"
    elif "sans gluten" in low:
        alim = "sans_gluten"

    occasion = "Soirée entre amis"
    if any(k in low for k in ("date", "amoureux", "romantique", "copine", "copain")):
        occasion = "Date"
    elif "afterwork" in low or "collègue" in low:
        occasion = "Afterwork détente"
    elif "anniv" in low or "fête" in low:
        occasion = "Anniversaire / Fête"

    hh_only = ("happy hour" in low or bool(re.search(r"\bhh\b", low))) and "restaurant" not in categories and "activite" not in categories

    return _normalize_brief(
        {
            "transcription": text.strip(),
            "quartiers": quartiers,
            "categories": categories,
            "budget_max_lieu": budget,
            "budget_soiree": budget,
            "alimentation": alim,
            "hh_uniquement": hh_only,
            "occasion": occasion,
            "nb_personnes": nb_pers,
            "note_libre": text.strip(),
        },
        quartiers_disponibles,
    )


def analyze_voice_brief(
    audio_bytes: bytes,
    mime_type: str,
    quartiers_disponibles: list[str],
    api_key: str,
    model_name: str = "gemini-3.1-flash-lite",
    timeout_ms: int = 18000,
) -> tuple[dict[str, Any] | None, str]:
    """Transcrit et extrait les filtres AYO depuis une note vocale (secours auto 2.5-flash)."""
    if not audio_bytes or len(audio_bytes) < 500:
        return None, "Enregistrement trop court ou vide. Réessaie en parlant 2 à 3 secondes."
    if len(audio_bytes) > 10 * 1024 * 1024:
        return None, "Note vocale trop lourde (> 10 Mo). Garde un message court de 2 phrases."
    if not api_key or api_key.startswith("TA_"):
        return None, "Clé GEMINI_API_KEY manquante : utilise le champ texte express à droite."

    prompt = _build_prompt(quartiers_disponibles)
    audio_part = types.Part.from_bytes(data=audio_bytes, mime_type=mime_type or "audio/wav")
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))
    last_exc: Exception | None = None

    for candidate in _candidate_models(model_name):
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=[prompt, audio_part],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=BriefSortieIA,
                    temperature=0.1,
                ),
            )
            parsed = BriefSortieIA.model_validate_json(response.text)
            normalized = _normalize_brief(parsed.model_dump(), quartiers_disponibles)
            return normalized, f"Brief vocal compris par {candidate}."
        except Exception as exc:
            last_exc = exc

    return (
        None,
        f"Dictaphone IA temporairement indisponible ({type(last_exc).__name__}). "
        "Utilise le champ texte express juste à côté.",
    )


def analyze_text_brief(
    raw_text: str,
    quartiers_disponibles: list[str],
    api_key: str,
    model_name: str = "gemini-3.1-flash-lite",
    timeout_ms: int = 12000,
) -> tuple[dict[str, Any] | None, str]:
    """Analyse un brief écrit rapide (mode métro) via Gemini, avec secours Python local."""
    clean = raw_text.strip()
    if not clean:
        return None, "Écris une phrase rapide avant de lancer."

    if not api_key or api_key.startswith("TA_"):
        return _fallback_parse_text(clean, quartiers_disponibles), "Brief analysé en mode Python local."

    prompt = _build_prompt(quartiers_disponibles, extra_text=clean)
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))
    last_exc: Exception | None = None

    for candidate in _candidate_models(model_name):
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=BriefSortieIA,
                    temperature=0.1,
                ),
            )
            parsed = BriefSortieIA.model_validate_json(response.text)
            normalized = _normalize_brief(parsed.model_dump(), quartiers_disponibles)
            if not normalized["transcription"]:
                normalized["transcription"] = clean
            return normalized, f"Brief compris par {candidate}."
        except Exception as exc:
            last_exc = exc

    return (
        _fallback_parse_text(clean, quartiers_disponibles),
        f"Serveurs Gemini chargés ({type(last_exc).__name__}) : brief appliqué en mode Python local.",
    )
