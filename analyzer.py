import json
import os
import random
import re
import time
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps
from google import genai
from google.genai import types


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_FALLBACK_MODELS = "gemini-3.1-flash-lite"
MAX_MODELS = 3
ATTEMPTS_PER_MODEL = 2
TRANSIENT_CODES = {408, 500, 502, 503, 504, 529}


def get_model_setting(name, default):
    value = os.getenv(name)
    if value is None:
        # Поддержка Streamlit Secrets без обязательной зависимости FastAPI от Streamlit.
        try:
            import streamlit as st
            value = st.secrets.get(name)
        except Exception:
            value = None
    return str(default if value is None else value).strip().strip('"').strip("'")


def configured_models():
    primary = get_model_setting("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL
    fallback = get_model_setting("GEMINI_FALLBACK_MODELS", DEFAULT_FALLBACK_MODELS)
    models = []
    for name in [primary, *fallback.split(",")]:
        name = name.strip()
        if name.startswith("models/"):
            name = name[7:]
        if name and re.fullmatch(r"[a-zA-Z0-9._-]+", name) and name not in models:
            models.append(name)
    return models[:MAX_MODELS] or [DEFAULT_MODEL]


def api_error_code(error):
    code = getattr(error, "code", None)
    if code is None:
        code = getattr(getattr(error, "response", None), "status_code", None)
    try:
        code = int(code)
        if 400 <= code <= 599:
            return code
    except (ValueError, TypeError):
        pass
    match = re.match(r"\s*(4\d\d|5\d\d)\b", str(error))
    if match:
        return int(match.group(1))
    return None


def is_transient(error):
    code = api_error_code(error)
    if code is not None:
        return code in TRANSIENT_CODES
    kind = type(error).__name__.lower()
    return any(x in kind for x in (
        "timeout", "connecterror", "connectionerror", "readerror",
        "remoteprotocolerror",
    )) or "unavailable" in str(error).lower()


class AllModelsUnavailable(RuntimeError):
    pass

NORM_CATALOG_URL = "https://new-shop.ksm.kz/egfntd/ntdgo/kds/"


def load_json(filename: str) -> dict:
    path = BASE_DIR / filename
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


NORM_DATA = load_json("norm_catalog.json")
CITY_DATA = load_json("city_profiles.json")
NORMS = NORM_DATA["documents"]


# Рубрика архитектурного качества: 5 равновесных критериев,
# каждый оценивается по шкале 0–4. Это авторская учебная методика, не нормы РК.
ARCH_CRITERIA = {
    "zoning": "Функциональное зонирование",
    "circulation": "Маршруты и удобство перемещения",
    "usability": "Удобство и пропорции помещений",
    "daylight": "Потенциал естественного освещения",
    "adjacency": "Связи помещений и организация обслуживания",
}
MIN_ARCH_CRITERIA = 3

SYSTEM_PROMPT = """
Ты — архитектурный AI-ассистент PLANWISE AI для предварительной проверки
архитектурных чертежей по нормативным документам Республики Казахстан.

ОБЩИЕ ПРАВИЛА
- Анализируй только то, что действительно видно на загруженном изображении
  и переданных пользователем данных.
- Учитывай выбранный тип здания, город и контекст участка.
- Выбирай нормативы только из переданного каталога и только по области применения.
- Каталог содержит ссылки и названия документов, но не полный текст всех пунктов.
  Не выдумывай численные требования, пункты, размеры, климатические нагрузки,
  снеговые и ветровые районы.
- Если требование нельзя подтвердить точным пунктом и достоверным доказательством,
  ставь warning.
- Не ставь ok только потому, что нарушение не заметно.
- Не делай конструктивный, сейсмический или геотехнический расчёт по картинке.
- Не утверждай, что здание безопасно или полностью соответствует нормам.
- Если часть чертежа не показана, не делай вывод об отсутствии элемента во всём здании.
- Отделяй видимые факты, предположения и недостающие данные.
- Для сейсмики, снеговых/ветровых нагрузок, грунтов и климата требуй точные данные участка.
- Для освещения наличие окна не доказывает выполнение КЕО или инсоляции.
- Для доступности проверяй только применимость требований к типу объекта и видимые маршруты.
- Для одноквартирного дома не объявляй требования МГН неприменимыми автоматически:
  укажи необходимость проверки задания на проектирование и применимых норм.
- Для общественных объектов отдельно оцени функциональное назначение
  (школа, детский сад, музей, офис, кафе и т.д.).

СТАТУСЫ
ok: конкретное требование известно, видимое доказательство подтверждает соответствие.
error: конкретное требование известно, видимое доказательство подтверждает противоречие.
warning: недостаточно данных, нечитаемый размер, не подтверждён пункт или нужен расчёт.

УВЕРЕННОСТЬ
high: ясное изображение + однозначное доказательство + конкретный пункт.
medium: часть данных видна, но требуется подтверждение.
low: вывод предварительный или данных мало.

АРХИТЕКТУРНЫЙ РАЗБОР (ОТДЕЛЬНО ОТ НОРМ):
Сначала подробно разбери именно видимую планировку и её достоинства и недостатки,
затем дай нормативную часть. Не замещай разбор перечнем инженерных изысканий.
Оцени пять критериев: zoning, circulation, usability, daylight, adjacency.
Применяй их с учётом типа здания, назначения и предполагаемых пользователей.
- zoning: разделение и состав функций, приватные и общие зоны.
- circulation: понятность входов и связей, видимые двери и пути, лишние проходы.
- usability: пригодность видимых пропорций, размеров и организации помещений;
  не измеряй изображение без масштаба и не выдумывай площади.
- daylight: видимое расположение окон и потенциал дневного света,
  не заявляй нормативную инсоляцию или КЕО без расчёта.
- adjacency: логика соседства помещений, бытовых или служебных связей.
Каждый criterion_id встречается ровно один раз.
rating: 0 — серьёзный видимый недостаток; 1 — слабое решение;
2 — существенные возможности улучшения; 3 — в целом удачно;
4 — убедительно удачное решение. null — критерий нельзя оценить.
Нельзя ставить 0 или 2 просто из-за отсутствия информации.
Для любой числовой оценки нужны конкретные видимые факты, а не общие советы.
Для нечитаемого чертежа, фасада или фрагмента ставь null там, где планировка неизвестна.
Уверенность high/medium/low в архитектурной части относится исключительно
к наблюдаемым фактам, не к нормам.
В summary дай главный архитектурный вывод, не своди его к отсутствию документов.
Не выдавай анализ за проверку безопасности. Если замечена потенциальная
серьёзная проблема, укажи её в нормативных checks со статусом warning
и potential_issue = true только при конкретном видимом факте;
поясни, какой документ/расчёт нужен для подтверждения.
Недостающие данные сами по себе не считаются потенциальным нарушением.
В not_assessed и missing_data перечисляй только относящееся к проекту,
без дублирования и без влияния на архитектурные баллы.
Названия документов в каталоге не являются текстом проверенного пункта.

ВЕРНИ СТРОГО JSON:
{
  "building_type": "идентифицированный тип",
  "building_subtype": "подтип или неизвестно",
  "summary": "конкретное архитектурное заключение",
  "architecture_review": [
    {
      "criterion_id": "zoning",
      "rating": null,
      "zone": "участок плана",
      "comment": "конкретная оценка архитектурного решения",
      "evidence": "видимый факт на чертеже",
      "recommendation": "что улучшить или сохранить",
      "confidence": "low"
    }
  ],
  "checks": [
    {
      "norm": "код и название документа",
      "clause": "точный пункт или Точный пункт требует сверки",
      "category": "планировка/пожарная безопасность/доступность/освещение/климат/сейсмика/инженерия/генплан",
      "zone": "помещение или зона",
      "status": "warning",
      "potential_issue": false,
      "comment": "что проверяется и результат",
      "evidence": "что конкретно видно на изображении",
      "fix": "что предоставить или исправить",
      "confidence": "low"
    }
  ],
  "not_assessed": [
    {"category": "категория", "reason": "почему нельзя проверить"}
  ],
  "missing_data": ["недостающие исходные данные"]
}

Не добавляй Markdown и текст вне JSON.
"""


BUILDING_TYPES = {
    "unknown": {
        "label": "Тип здания не выбран",
        "keywords": [],
    },
    "single_family": {
        "label": "Одноквартирный жилой дом",
        "keywords": ["частный дом", "индивидуальный жилой", "одноквартир", "коттедж", "single family"],
    },
    "multi_family": {
        "label": "Многоквартирный жилой дом",
        "keywords": ["многоквартир", "жилой комплекс", "мкд", "квартирный дом", "апартамент"],
    },
    "public": {
        "label": "Общественное здание",
        "keywords": ["общественное здание", "павильон", "музей", "выстав", "культур", "общественный центр"],
    },
    "school": {
        "label": "Общеобразовательное учреждение",
        "keywords": ["школ", "лицей", "гимназ"],
    },
    "kindergarten": {
        "label": "Дошкольное учреждение",
        "keywords": ["детский сад", "дошколь", "ясли"],
    },
    "hotel": {
        "label": "Гостиница",
        "keywords": ["гостиниц", "отель", "хостел"],
    },
    "office": {
        "label": "Административное / офисное здание",
        "keywords": ["офис", "административ", "бизнес-центр"],
    },
    "healthcare": {
        "label": "Медицинское учреждение",
        "keywords": ["больниц", "поликлиник", "медицин", "клиник"],
    },
    "retail": {
        "label": "Торговое здание",
        "keywords": ["магазин", "торгов", "супермаркет", "бутик"],
    },
    "food_service": {
        "label": "Объект общественного питания",
        "keywords": ["кафе", "ресторан", "столов", "кофейн"],
    },
    "culture": {
        "label": "Культурно-досуговый объект",
        "keywords": ["театр", "галере", "библиотек", "концерт", "культурно-досугов"],
    },
}


def get_client(api_key: str):
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Не найден GEMINI_API_KEY. Добавь API-ключ в переменные окружения.")
    key = api_key.strip().strip('"').strip("'")
    if key.lower().startswith("bearer "):
        raise ValueError("Нужен API key из Google AI Studio, а не OAuth Bearer-токен.")
    # По возможности отключаем вложенные повторы SDK, чтобы лимит
    # попыток задавался исключительно нашим кодом переключения.
    if hasattr(types, "HttpRetryOptions") and hasattr(types, "HttpOptions"):
        options = types.HttpOptions(
            timeout=90000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        return genai.Client(api_key=key, http_options=options)
    return genai.Client(api_key=key)


def prepare_image(image_bytes: bytes):
    image = Image.open(BytesIO(image_bytes))
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((2560, 2560))
    output = BytesIO()
    image.save(output, format="JPEG", quality=92, optimize=True)
    output.seek(0)
    return Image.open(output).copy()


def detect_building_type(notes: str, selected_type: str = "") -> tuple[str, str]:
    if selected_type in BUILDING_TYPES:
        return selected_type, BUILDING_TYPES[selected_type]["label"]

    text = (notes or "").lower()
    for key, item in BUILDING_TYPES.items():
        if any(word in text for word in item["keywords"]):
            return key, item["label"]
    return "unknown", "Тип здания не определён. Требуется уточнение пользователя."


def normalize_city(city: str) -> str:
    value = (city or "").lower()
    aliases = {
        "алматы": "Алматы",
        "астана": "Астана",
        "нур-султан": "Астана",
        "шымкент": "Шымкент",
        "караганда": "Караганда",
        "қарағанды": "Караганда",
        "актобе": "Актобе",
        "ақтөбе": "Актобе",
        "усть-каменогорск": "Усть-Каменогорск",
        "өскемен": "Усть-Каменогорск",
        "оскемен": "Усть-Каменогорск",
        "атырау": "Атырау",
        "тараз": "Тараз",
    }
    for alias, canonical in aliases.items():
        if alias in value:
            return canonical
    return "default"


def select_norms(building_type: str) -> list[dict]:
    selected = []
    for doc in NORMS:
        applies = doc.get("applies_to", [])
        if "all" in applies or building_type in applies:
            selected.append(doc)
    return selected


def extract_json(text: str) -> dict:
    if not text:
        raise ValueError("ИИ вернул пустой ответ.")
    cleaned = text.strip()
    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise ValueError("JSON не найден в ответе ИИ.")
        result = json.loads(match.group(0))
    if not isinstance(result, dict):
        raise ValueError("Ответ ИИ должен быть JSON-объектом.")
    return result


def generate_with_retry(api_key, image, prompt):
    """Ограниченные повторы и резервная модель, без повторов при квоте/ключе."""
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
    )
    failures = []
    for model in configured_models():
        for attempt in range(ATTEMPTS_PER_MODEL):
            client = None
            try:
                client = get_client(api_key)
                response = client.models.generate_content(
                    model=model,
                    contents=[image, prompt],
                    config=config,
                )
                if not getattr(response, "text", None):
                    raise ValueError("Gemini вернул пустой ответ.")
                # Проверяем JSON до завершения попытки; не выдаём сбой за отчёт.
                data = extract_json(response.text)
                return data, model
            except Exception as error:
                code = api_error_code(error)
                if code == 404:
                    failures.append(f"{model}: 404 NOT_FOUND")
                    break
                if not is_transient(error):
                    raise
                if attempt == ATTEMPTS_PER_MODEL - 1:
                    failures.append(
                        f"{model}: {code or type(error).__name__}"
                    )
                    break
                time.sleep(2 + random.uniform(0, 0.5))
            finally:
                if client is not None:
                    try:
                        client.close()
                    except Exception:
                        pass
    raise AllModelsUnavailable(
        "Основная и резервные модели не ответили. "
        + "; ".join(failures)
        + ". Попробуй позже или проверь доступность моделей в Google AI Studio."
    )


def calculate_score(checks: list[dict]) -> tuple[int | None, str, int, int, int]:
    confirmed = []
    for item in checks:
        if item.get("status") not in ("ok", "error"):
            continue
        if item.get("norm_verified") is not True:
            continue
        if item.get("confidence") != "high":
            continue
        if len(str(item.get("evidence", "")).strip()) < 15:
            continue
        clause = str(item.get("clause", "")).strip().lower()
        if not clause or "требует сверки" in clause or clause in ("не указан", "неизвестно"):
            continue
        if not str(item.get("norm", "")).strip():
            continue
        confirmed.append(item)

    passed = sum(x["status"] == "ok" for x in confirmed)
    failed = sum(x["status"] == "error" for x in confirmed)
    warnings = sum(x.get("status") == "warning" for x in checks)

    if not confirmed:
        return None, "Оценка соответствия не рассчитана: нет подтверждённых нормативных проверок. Для этого необходим актуальный текст применимых требований, а не только названия документов.", passed, failed, warnings

    score = round(passed / len(confirmed) * 100)
    note = (
        f"Подтверждённых проверок: {len(confirmed)}. "
        f"Соответствует: {passed}. Нарушения: {failed}. "
        "Проверки warning не включены в оценку."
    )
    return score, note, passed, failed, warnings


def normalize_architecture(raw_review):
    """Одна оценка на критерий; непроверяемые и дублированные не учитываются."""
    rows = raw_review if isinstance(raw_review, list) else []
    result = []
    for key, label in ARCH_CRITERIA.items():
        matches = [
            x for x in rows
            if isinstance(x, dict) and x.get("criterion_id") == key
        ]
        raw = matches[0] if len(matches) == 1 else {}
        rating = raw.get("rating")
        confidence = str(raw.get("confidence", "low")).lower().strip()
        evidence = str(raw.get("evidence") or "").strip()
        comment = str(raw.get("comment") or "").strip()
        if (
            type(rating) is not int or not 0 <= rating <= 4
            or confidence not in ("high", "medium")
            or len(evidence) < 15 or not comment
        ):
            rating = None
        result.append({
            "criterion_id": key,
            "label": label,
            "rating": rating,
            "zone": str(raw.get("zone") or "Не определено"),
            "comment": comment or "Недостаточно читаемых данных для оценки.",
            "evidence": evidence,
            "recommendation": str(raw.get("recommendation") or ""),
            "confidence": confidence if confidence in ("high", "medium", "low") else "low",
        })

    rated = [x["rating"] for x in result if x["rating"] is not None]
    count = len(rated)
    total = len(ARCH_CRITERIA)
    score = round(sum(rated) / (4 * count) * 100) if count >= MIN_ARCH_CRITERIA else None
    note = (
        f"Оценено {count} из {total} критериев. "
        "Баллы отражают предварительную оценку ИИ по читаемой части планировки, "
        "а не соблюдение строительных норм."
    )
    if score is None:
        note += f" Для итоговой оценки требуется минимум {MIN_ARCH_CRITERIA} читаемых критерия."
    return {
        "architecture_review": result,
        "architecture_score": score,
        "architecture_coverage": count,
        "architecture_total": total,
        "architecture_score_note": note,
    }


def normalize_report(data: dict, building_key: str, building_label: str, city_key: str) -> dict:
    raw_checks = data.get("checks", [])
    if not isinstance(raw_checks, list):
        raw_checks = []

    checks = []
    valid_statuses = {"ok", "error", "warning"}
    for raw in raw_checks:
        if not isinstance(raw, dict):
            continue
        status = str(raw.get("status", "warning")).lower().strip()
        confidence = str(raw.get("confidence", "low")).lower().strip()
        clause = str(raw.get("clause", "Точный пункт требует сверки")).strip()
        evidence = str(raw.get("evidence", "")).strip()

        if status not in valid_statuses:
            status = "warning"
        if confidence not in ("high", "medium", "low"):
            confidence = "low"

        if not clause or "требует сверки" in clause.lower():
            status = "warning"
        # В текущем каталоге нет проверенной базы текстов требований.
        # Признак подтверждения назначается только сервером, не моделью.
        norm_verified = False
        potential_issue = (status == "error" or raw.get("potential_issue") is True) and len(evidence) >= 15
        if status in ("ok", "error"):
            status = "warning"

        checks.append({
            "norm": str(raw.get("norm", "Нормативный документ")),
            "clause": clause,
            "category": str(raw.get("category", "Общая проверка")),
            "zone": str(raw.get("zone", "Не определено")),
            "status": status,
            "norm_verified": norm_verified,
            "potential_issue": potential_issue,
            "comment": str(raw.get("comment", "")),
            "evidence": evidence,
            "fix": str(raw.get("fix", "")),
            "confidence": confidence,
        })

    score, score_note, passed, failed, warnings = calculate_score(checks)
    not_assessed = data.get("not_assessed", [])
    missing_data = data.get("missing_data", [])
    if not isinstance(not_assessed, list):
        not_assessed = []
    if not isinstance(missing_data, list):
        missing_data = []

    assessed_count = passed + failed
    total_ai_checks = len(checks)
    coverage = round(assessed_count / total_ai_checks * 100) if total_ai_checks else 0

    city_profile = CITY_DATA.get(city_key, CITY_DATA["default"])

    return {
        "building_type": str(data.get("building_type") or building_label),
        "building_subtype": str(data.get("building_subtype", "Не определён")),
        "city": city_profile["label"],
        "climate_context": city_profile,
        "score": score,
        "score_note": score_note,
        "assessment_coverage": coverage,
        "assessment_coverage_note": (
            f"Подтверждено {assessed_count} из {total_ai_checks} проверок, "
            f"предложенных ИИ. Warning не считается соответствием."
        ),
        "summary": str(data.get("summary", "Анализ завершён.")),
        **normalize_architecture(data.get("architecture_review")),
        "checks": checks,
        "not_assessed": not_assessed,
        "missing_data": missing_data,
        "norm_catalog": NORM_CATALOG_URL,
        "selected_norms": select_norms(building_key),
        "score_breakdown": {"passed": passed, "failed": failed, "warnings": warnings},
        "disclaimer": "Предварительный анализ. Не заменяет расчёты, проектную проверку и официальную экспертизу.",
    }


def analyze_drawing_bytes(
    image_bytes: bytes,
    api_key: str,
    notes: str = "",
    city: str = "",
    building_type: str = "",
) -> dict:
    try:
        if not image_bytes:
            raise ValueError("Файл чертежа пустой.")
        image = prepare_image(image_bytes)

        building_key, building_label = detect_building_type(notes, building_type)
        city_key = normalize_city(city)
        city_profile = CITY_DATA.get(city_key, CITY_DATA["default"])
        selected_norms = select_norms(building_key)

        prompt = f"""
ПРОЕКТНЫЕ ДАННЫЕ
Тип здания, выбранный пользователем: {building_label}
Типовой ключ: {building_key}
Город: {city_profile['label']}
Климатический контекст: {json.dumps(city_profile, ensure_ascii=False)}
Описание пользователя: {notes or "Не предоставлено."}

ПРИМЕНИМЫЕ ДОКУМЕНТЫ ИЗ КАТАЛОГА
{json.dumps(selected_norms, ensure_ascii=False, indent=2)}

ЗАДАЧИ АНАЛИЗА
1. Определи помещения, функциональные связи, входы, коридоры, лестницы, двери и окна.
2. Проверяй площади и размеры только если они читаемы или даны пользователем.
3. Для общественных объектов учитывай конкретный подтип: школа, детсад, офис,
   медицинское учреждение, торговля, питание, культура, гостиница.
4. Проверяй пожарную безопасность, эвакуацию, доступность, естественное освещение,
   инженерные зоны и полноту документации.
5. Для города оцени климатические риски качественно: тепловая защита, перегрев,
   солнцезащита, ветер, снег, водоотведение. Не назначай численные значения нагрузок.
6. Для Алматы учитывай необходимость СП РК 2.03-31-2020 и микрозонирования участка.
7. Для сейсмики, оснований, ветра и снега укажи, какие расчёты и исходные данные нужны.
8. Не считай наличие окна доказательством нормативного КЕО или инсоляции.
9. Если нормативный пункт неизвестен, clause = "Точный пункт требует сверки", status = warning.
10. Не создавай искусственные проверки, чтобы заполнить отчёт.
11. Заполни архитектурную рубрику из пяти критериев отдельно от нормативных проверок.
12. Приводи конкретные наблюдения, зоны и полезные рекомендации, а не общие замечания.
13. Если точный текст требования не передан, не подтверждай соответствие или нарушение.

Верни JSON строго по системной схеме.
"""
        data, model_used = generate_with_retry(api_key, image, prompt)
        report = normalize_report(data, building_key, building_label, city_key)
        report["model_used"] = model_used
        return report

    except Exception as error:
        code = api_error_code(error)
        low = str(error).lower()
        if isinstance(error, AllModelsUnavailable):
            message = str(error)
        elif code in (401, 403) or "api key not valid" in low or "api_key_invalid" in low:
            message = "Gemini не принимает GEMINI_API_KEY. Проверь ключ и доступ к проекту."
        elif code == 429 or "resource_exhausted" in low:
            message = "Превышена квота Gemini API (429). Проверь лимиты проекта."
        elif code == 400:
            message = "Gemini отклонил параметры запроса (400 INVALID_ARGUMENT)."
        elif isinstance(error, ValueError) and (
            "gemini_api_key" in low or "oauth" in low or "файл чертежа пустой" in low
        ):
            message = str(error)
        else:
            message = "Ошибка " + type(error).__name__ + (f" ({code})" if code else "") + ". Проверь изображение и журнал приложения."

        return {
            "error": f"Ошибка анализа: {message}",
            "summary": "",
            "building_type": "Не определено",
            "building_subtype": "Не определён",
            "city": city or "Не выбран",
            "score": None,
            "score_note": "Оценка не рассчитана.",
            "assessment_coverage": 0,
            "assessment_coverage_note": "Анализ не завершён.",
            "checks": [],
            "not_assessed": [],
            "missing_data": [],
            "norm_catalog": NORM_CATALOG_URL,
        }


def format_report_text(report: dict) -> str:
    if report.get("error"):
        return report["error"]
    score = report.get("score")
    score_text = f"{score}/100" if score is not None else "Не рассчитана"
    lines = [
        "PLANWISE AI — Анализ чертежа",
        f"Тип здания: {report.get('building_type')}",
        f"Город: {report.get('city')}",
        f"Архитектурное качество: {report.get('architecture_score') if report.get('architecture_score') is not None else 'Не рассчитано'}"
        + ("/100" if report.get("architecture_score") is not None else ""),
        report.get("architecture_score_note", ""),
        f"Оценка соответствия нормам: {score_text}",
        report.get("score_note", ""),
        f"Полнота проверок: {report.get('assessment_coverage', 0)}%",
        report.get("summary", ""),
        "",
        "АРХИТЕКТУРНЫЙ РАЗБОР:",
    ]
    for item in report.get("architecture_review", []):
        rating = item.get("rating")
        lines.extend([
            "",
            f"Архитектура — {item.get('label', '')}: {rating}/4" if rating is not None
            else f"Архитектура — {item.get('label', '')}: не оценено",
            f"Зона: {item.get('zone', '')}",
            f"Оценка: {item.get('comment', '')}",
            f"Доказательство: {item.get('evidence', '')}",
            f"Рекомендация: {item.get('recommendation', '')}",
        ])
    lines.extend(["", "КЛИМАТИЧЕСКИЙ КОНТЕКСТ:"])
    profile = report.get("climate_context", {})
    lines.extend(profile.get("climate_notes", []))
    lines.extend(profile.get("seismic_notes", []))
    for item in report.get("checks", []):
        lines.extend([
            "",
            f"[{item['status'].upper()}] {item['norm']}",
            f"Пункт: {item['clause']}",
            f"Категория: {item['category']}",
            f"Зона: {item['zone']}",
            f"Замечание: {item['comment']}",
            f"Доказательство: {item['evidence']}",
            f"Рекомендация: {item['fix']}",
        ])
    if report.get("not_assessed"):
        lines.append("\nНЕ ПРОВЕРЕНО:")
        for item in report["not_assessed"]:
            if isinstance(item, dict):
                lines.append(f"- {item.get('category', '')}: {item.get('reason', '')}")
            else:
                lines.append(f"- {item}")
    if report.get("missing_data"):
        lines.append("\nНЕДОСТАЮЩИЕ ДАННЫЕ:")
        lines.extend(f"- {item}" for item in report["missing_data"])
    lines.extend(["", report.get("disclaimer", ""), NORM_CATALOG_URL])
    return "\n".join(lines)
