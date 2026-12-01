"""UN Sustainable Development Goals (SDGs): which publications relate to which goal.

Each work is assigned zero or more of the 17 goals and the result is stored in the
`work_sdgs` table, so the SDG page is a fast lookup:

1. OpenAlex SDG labels (preferred). OpenAlex tags works with the goals they relate to
   (`sustainable_development_goals`, a trained classifier; we keep labels scoring >= 0.4).
   New harvests store them; scripts/build_work_sdgs.py --fetch-openalex fills them in for
   works harvested earlier.
2. An explicit mention such as "SDG 3" / "Sustainable Development Goal 3" always counts.
3. Fallback for works without OpenAlex labels (e.g. repository/ORCID-only records):
   goal-specific terms matched in the title, keywords and abstract. A term in the title or
   keywords scores 2, in the abstract 1; a goal needs a score of 2.
"""
from __future__ import annotations

from datetime import datetime
import logging
import re

import requests
from sqlalchemy import delete, select

from app.config import settings
from app.models import SourceRecord, Work, WorkSdg

logger = logging.getLogger(__name__)

OPENALEX_SDG_MIN_SCORE = 0.4
OPENALEX_WORKS_URL = "https://api.openalex.org/works"

# (number, title, official colour, terms). "*" marks a word stem.
SDG_GOALS: list[tuple[int, str, str, tuple[str, ...]]] = [
    (1, "No Poverty", "#E5243B", (
        "poverty", "poor households", "low-income households", "social protection", "social grant*",
        "cash transfer*", "microfinance", "livelihood*", "basic income", "extreme poverty",
    )),
    (2, "Zero Hunger", "#DDA63A", (
        "hunger", "food security", "food insecurity", "malnutrition", "undernutrition", "stunting",
        "crop yield*", "agricultural productivity", "smallholder*", "food production", "famine",
        "sustainable agriculture", "agroecolog*", "crop protection", "crop improvement",
        "maize", "wheat", "sorghum", "food systems",
    )),
    (3, "Good Health and Well-being", "#4C9F38", (
        "public health", "global health", "mental health", "hiv", "tuberculosis", "malaria",
        "mortality", "maternal health", "child health", "cancer*", "diabetes", "vaccin*",
        "epidemiolog*", "covid-19", "sars-cov-2", "non-communicable disease*", "infectious disease*",
        "health care", "healthcare", "health services", "patients", "clinical trial*", "well-being",
        "wellbeing", "noncommunicable disease*", "hypertension", "depression", "substance use",
    )),
    (4, "Quality Education", "#C5192D", (
        "education", "educational", "teacher*", "learners", "curriculum", "teaching and learning",
        "literacy", "numeracy", "higher education", "pedagog*", "early childhood development",
        "school*", "students' learning", "academic achievement", "e-learning",
    )),
    (5, "Gender Equality", "#FF3A21", (
        "gender equality", "gender inequality", "gender-based violence", "gender gap*",
        "women's empowerment", "empowerment of women", "feminis*", "intimate partner violence",
        "female genital", "child marriage", "sexual harassment", "gender equity", "gender norms",
        "gender", "women in", "girls' education",
    )),
    (6, "Clean Water and Sanitation", "#26BDE2", (
        "water quality", "drinking water", "sanitation", "wastewater", "waste water", "water treatment",
        "water supply", "hygiene", "groundwater", "water scarcity", "water resources", "desalination",
        "water pollution", "water security", "catchment*", "water management",
    )),
    (7, "Affordable and Clean Energy", "#FCC30B", (
        "renewable energy", "solar energy", "solar power", "photovoltaic*", "wind energy",
        "wind power", "energy efficiency", "biofuel*", "bioenergy", "hydrogen production",
        "energy access", "electricity", "fuel cell*", "energy storage", "clean energy",
        "energy transition", "biogas",
    )),
    (8, "Decent Work and Economic Growth", "#A21942", (
        "economic growth", "employment", "unemployment", "labour market*", "labor market*",
        "decent work", "entrepreneur*", "gdp", "job creation", "tourism", "small and medium enterprises",
        "smes", "youth unemployment", "child labour", "child labor", "wages", "financial inclusion",
    )),
    (9, "Industry, Innovation and Infrastructure", "#FD6925", (
        "infrastructure", "innovation", "industrialization", "industrialisation", "manufacturing",
        "research and development", "technology transfer", "broadband", "internet access",
        "construction industry", "digital transformation", "industry 4.0", "transport infrastructure",
    )),
    (10, "Reduced Inequalities", "#DD1367", (
        "inequality", "inequalities", "income inequality", "discrimination", "migrants", "migration",
        "refugee*", "social inclusion", "marginalized", "marginalised", "disability", "disabilities",
        "racial", "social exclusion", "xenophobi*",
    )),
    (11, "Sustainable Cities and Communities", "#FD9D24", (
        "urban", "cities", "urbanization", "urbanisation", "housing", "informal settlement*",
        "public transport", "air pollution", "smart city", "smart cities", "urban planning", "slum*",
        "disaster risk", "cultural heritage", "green spaces",
    )),
    (12, "Responsible Consumption and Production", "#BF8B2E", (
        "waste management", "recycling", "circular economy", "sustainable consumption", "food waste",
        "plastic waste", "life cycle assessment", "sustainable production", "e-waste",
        "hazardous waste", "resource efficiency", "consumer behaviour", "consumer behavior",
        "sustainable supply chain*", "corporate social responsibility",
    )),
    (13, "Climate Action", "#3F7E44", (
        "climate change", "global warming", "greenhouse gas*", "carbon emission*", "co2 emission*",
        "climate adaptation", "climate mitigation", "climate variability", "drought*",
        "extreme weather", "carbon sequestration", "climate", "climatic",
    )),
    (14, "Life Below Water", "#0A97D9", (
        "marine", "ocean*", "coastal", "fisheries", "fishery", "coral*", "estuar*", "seabird*",
        "mangrove*", "seagrass*", "sea level", "aquaculture", "fish", "sea", "seawater",
    )),
    (15, "Life on Land", "#56C02B", (
        "biodiversity", "ecosystem*", "conservation", "forest*", "deforestation", "land degradation",
        "desertification", "wildlife", "endangered species", "invasive species", "habitat*",
        "savanna*", "grassland*", "species richness", "mammal*", "plant diversity", "new species",
        "taxonom*", "phylogen*", "fungal diversity", "pollinator*", "protected area*", "soil health",
    )),
    (16, "Peace, Justice and Strong Institutions", "#00689D", (
        "violence", "crime", "criminal justice", "corruption", "human rights", "peacebuilding",
        "peace", "armed conflict", "governance", "rule of law", "justice", "terrorism", "policing",
        "police", "transparency", "accountability", "democracy", "constitutional",
    )),
    (17, "Partnerships for the Goals", "#19486A", (
        "partnership*", "international cooperation", "development aid", "foreign aid",
        "official development assistance", "capacity building", "global partnership",
        "south-south cooperation", "trade policy", "remittance*", "sustainable development goals",
        "debt sustainability", "public-private partnership*",
    )),
]

SDG_BY_NUMBER = {number: (title, color) for number, title, color, _ in SDG_GOALS}

_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17,
}
_EXPLICIT_SDG = re.compile(
    r"\b(?:sdgs?|sustainable development goals?)\s*(?:no\.?\s*|number\s*|#\s*)?[-:]?\s*"
    r"(1[0-7]|[1-9]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen)\b",
    re.IGNORECASE,
)


def _compile(term: str) -> str:
    term = term.lower().strip()
    if term.endswith("*"):
        return re.escape(term[:-1]) + r"[a-z]*"
    return re.escape(term)


_GOAL_PATTERNS = {
    number: re.compile(
        r"(?<![a-z0-9])(?:" + "|".join(_compile(t) for t in sorted(terms, key=len, reverse=True)) + r")(?![a-z0-9])"
    )
    for number, _, _, terms in SDG_GOALS
}


def explicit_sdg_mentions(*texts: str | None) -> set[int]:
    goals: set[int] = set()
    for text in texts:
        for match in _EXPLICIT_SDG.finditer(str(text or "")):
            value = match.group(1).lower()
            number = _WORD_NUMBERS.get(value) or int(value)
            if 1 <= number <= 17:
                goals.add(number)
    return goals


def keyword_sdgs(title: str | None, abstract: str | None, keywords: list | None) -> set[int]:
    strong_text = " ".join([str(title or ""), " ".join(str(k) for k in keywords or [] if k)]).lower()
    abstract_text = str(abstract or "").lower()
    goals: set[int] = set()
    for number, pattern in _GOAL_PATTERNS.items():
        score = 2 * len(set(pattern.findall(strong_text))) + len(set(pattern.findall(abstract_text)))
        if score >= 2:
            goals.add(number)
    return goals


def openalex_sdgs(payload: dict | None) -> set[int] | None:
    """Goals from an OpenAlex payload; None if the payload carries no SDG labels at all."""
    if not isinstance(payload, dict) or "sustainable_development_goals" not in payload:
        return None
    goals: set[int] = set()
    for label in payload.get("sustainable_development_goals") or []:
        match = re.search(r"/sdg/(\d+)", str(label.get("id") or ""))
        try:
            score = float(label.get("score") or 0)
        except (TypeError, ValueError):
            score = 0.0
        if match and score >= OPENALEX_SDG_MIN_SCORE and 1 <= int(match.group(1)) <= 17:
            goals.add(int(match.group(1)))
    return goals


def classify(work: Work, openalex_payloads: list[dict]) -> dict[int, str]:
    """goal number -> source ("openalex" | "explicit" | "keywords")."""
    result: dict[int, str] = {}
    labelled = False
    for payload in openalex_payloads:
        goals = openalex_sdgs(payload)
        if goals is not None:
            labelled = True
            for goal in goals:
                result[goal] = "openalex"
    for goal in explicit_sdg_mentions(work.title, work.abstract, " ".join(str(k) for k in work.keywords or [] if k)):
        result.setdefault(goal, "explicit")
    if not labelled:
        for goal in keyword_sdgs(work.title, work.abstract, work.keywords):
            result.setdefault(goal, "keywords")
    return result


def ensure_work_sdgs_table(bind) -> None:
    WorkSdg.__table__.create(bind=bind, checkfirst=True)


def refresh_work_sdgs(session, work_ids: list[int] | None = None, *, batch_size: int = 1000) -> dict[str, int]:
    """(Re)classify works into SDGs: all works, or only `work_ids`."""
    ensure_work_sdgs_table(session.get_bind())
    if work_ids is None:
        work_ids = list(session.scalars(select(Work.id).order_by(Work.id)).all())
    counts = {"works": 0, "with_sdg": 0, "openalex": 0, "explicit": 0, "keywords": 0}
    for start in range(0, len(work_ids), batch_size):
        chunk = work_ids[start:start + batch_size]
        works = session.scalars(select(Work).where(Work.id.in_(chunk))).all()
        payloads: dict[int, list[dict]] = {}
        for work_id, payload in session.execute(
            select(SourceRecord.work_id, SourceRecord.raw_payload)
            .where(SourceRecord.work_id.in_(chunk), SourceRecord.source_name == "openalex")
        ).all():
            if isinstance(payload, dict):
                payloads.setdefault(work_id, []).append(payload)
        session.execute(delete(WorkSdg).where(WorkSdg.work_id.in_(chunk)))
        for work in works:
            goals = classify(work, payloads.get(work.id, []))
            counts["works"] += 1
            counts["with_sdg"] += int(bool(goals))
            for goal, source in goals.items():
                counts[source] += 1
                session.add(WorkSdg(work_id=work.id, sdg=goal, source=source))
        session.commit()
    return counts


def fetch_openalex_sdg_labels(session, *, limit: int | None = None) -> dict[str, int]:
    """Add OpenAlex SDG labels to stored OpenAlex records that were harvested before the
    harvester kept them (50 works per request)."""
    headers = {"Authorization": f"Bearer {settings.openalex_api_key}"} if settings.openalex_api_key else {}
    base_params = {"mailto": settings.openalex_mailto} if settings.openalex_mailto else {}
    records = [
        record
        for record in session.scalars(
            select(SourceRecord).where(SourceRecord.source_name == "openalex").order_by(SourceRecord.id)
        ).all()
        if not (isinstance(record.raw_payload, dict) and "sustainable_development_goals" in record.raw_payload)
    ]
    if limit:
        records = records[:limit]
    counts = {"records": len(records), "updated": 0, "failed_batches": 0}
    by_id: dict[str, list[SourceRecord]] = {}
    for record in records:
        openalex_id = str(record.source_record_id or "").rstrip("/").rsplit("/", 1)[-1].upper()
        if re.fullmatch(r"W\d+", openalex_id):
            by_id.setdefault(openalex_id, []).append(record)
    ids = sorted(by_id)
    for start in range(0, len(ids), 50):
        chunk = ids[start:start + 50]
        params = {
            **base_params,
            "filter": "openalex:" + "|".join(chunk),
            "per-page": 50,
            "select": "id,sustainable_development_goals",
        }
        try:
            response = requests.get(OPENALEX_WORKS_URL, params=params, headers=headers, timeout=120)
            response.raise_for_status()
        except requests.RequestException as exc:
            counts["failed_batches"] += 1
            logger.warning("OpenAlex SDG lookup failed for a batch: %s", exc)
            continue
        found = {
            str(item.get("id") or "").rsplit("/", 1)[-1].upper(): item.get("sustainable_development_goals") or []
            for item in response.json().get("results", [])
        }
        for openalex_id in chunk:
            labels = found.get(openalex_id, [])
            for record in by_id[openalex_id]:
                # Assign a new dict so SQLAlchemy notices the JSON change.
                record.raw_payload = {**(record.raw_payload or {}), "sustainable_development_goals": labels}
                counts["updated"] += 1
        session.commit()
        if (start // 50) % 20 == 0:
            logger.info("OpenAlex SDG labels: %s/%s works", min(start + 50, len(ids)), len(ids))
    return counts


def refresh_recent_work_sdgs(session, since: datetime | None) -> dict[str, int]:
    """Classify works created/updated since `since` (all works when None)."""
    ensure_work_sdgs_table(session.get_bind())
    query = select(Work.id)
    if since is not None:
        query = query.where(Work.updated_at >= since)
    return refresh_work_sdgs(session, list(session.scalars(query).all()))
