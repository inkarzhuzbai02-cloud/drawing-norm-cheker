
import json
import re
import time
import random
from io import BytesIO

from PIL import Image, ImageOps
from google import genai
from google.genai import types


MODEL_NAME = "gemini-3.5-flash-lite"

MAX_ATTEMPTS = 4
RETRY_DELAYS = [2, 4, 8]

NORM_CATALOG_URL = (
    "https://new-shop.ksm.kz/egfntd/ntdgo/kds/"
)


NORMS = {
    "residential_single": [
        {
            "code": "СН РК 3.02-02-2023",
            "title": "Проектирование одноквартирных жилых домов",
            "source": "official_catalog",
        }
    ],
    "public": [
        {
            "code": "СН РК 3.02-07-2014",
            "title": "Общественные здания и сооружения",
            "source": "official_catalog",
        }
    ],
    "lighting": [
        {
            "code": "СН РК 2.04-01-2011",
            "title": "Естественное и искусственное освещение",
            "source": "official_catalog",
        }
    ],
    "seismic": [
        {
            "code": "СП РК 2.03-30-2017",
            "title": "Строительство в сейсмических зонах",
            "source": "catalog_reference",
        }
    ],
    "additional": [
        {
            "code": "СН РК 3.06-01-2011",
            "title": "Доступность зданий и сооружений для МГН",
            "source": "verify_current_edition",
        },
        {
            "code": "СН РК 2.02-01",
            "title": "Пожарная безопасность зданий и сооружений",
            "source": "verify_current_edition",
        },
    ],
}


SYSTEM_PROMPT = """
Ты — AI-архитектор PLANWISE AI.

Твоя задача — провести предварительный анализ
архитектурного чертежа.

Работай внимательно, объективно и профессионально.

ПРОВЕРЯЙ:

1. Архитектурную планировку:
- функциональные зоны;
- состав помещений;
- расположение комнат;
- коридоры;
- двери и окна;
- лестницы;
- площади и размеры, если они читаются.

2. Пожарную безопасность:
- расположение выходов;
- эвакуационные маршруты;
- препятствия на маршрутах;
- лестничные клетки;
- противопожарное разделение, если оно показано.

3. Доступность МГН:
- входы;
- пандусы;
- дверные проёмы;
- доступные маршруты;
- санитарные помещения;
- лифты.

4. Освещение:
- наличие окон;
- расположение окон;
- наличие помещений без видимых окон;
- возможность естественного освещения.

5. Сейсмические условия:
- город строительства;
- наличие исходных инженерных данных;
- конструктивная схема;
- необходимость дополнительного расчёта.

6. Полноту проектной информации.

НОРМАТИВНЫЕ ПРАВИЛА:

- Используй только документы, подходящие для типа здания.
- Не выдумывай номера пунктов.
- Не выдумывай нормативные размеры.
- Не утверждай, что документ действует, если его редакция не подтверждена.
- Если точный пункт неизвестен, напиши:
  "Точный пункт требует сверки".
- Если размер на изображении нечитаемый, не делай вывод о нарушении.
- Если элемент не показан на фрагменте, не утверждай, что его нет во всём здании.
- Не выдавай предварительную оценку за официальную экспертизу.
- Не оценивай несущую способность конструкций по одной картинке.
- Не делай вывод о сейсмической безопасности только по названию города.

СТАТУСЫ ПРОВЕРОК:

ok — соответствие подтверждено конкретным нормативным
требованием и видимым доказательством на чертеже.

error — обнаружено конкретное противоречие нормативному
требованию. Укажи доказательство и причину нарушения.

warning — невозможно подтвердить соответствие или
нарушение из-за недостатка информации.

ОБЯЗАТЕЛЬНЫЕ ОГРАНИЧЕНИЯ:

1. Не ставь ok только потому, что на чертеже
нет видимого нарушения.

2. Не ставь ok, если не знаешь конкретного требования.

3. Не придумывай номера пунктов СН РК и СП РК.

4. Если точный нормативный пункт неизвестен,
укажи "Точный пункт требует сверки" и статус warning.

5. Если размер невозможно прочитать, укажи warning.

6. Если элемент не показан на чертеже,
это не означает, что он отсутствует во всём здании.

7. Не заполняй список проверок ради получения высокой оценки.

8. Не ставь всем проверкам статус ok автоматически.

9. Не заявляй о полном соответствии проекта нормам РК
без подтверждения каждого применимого требования.

10. Если нормативный документ не содержит в переданных
данных конкретного требования, не выдавай предположение
за подтверждённую проверку.

ВЕРНИ ТОЛЬКО JSON:

{
  "building_type": "Тип здания",
  "summary": "Общее заключение",
  "checks": [
    {
      "norm": "Название документа",
      "clause": "Номер пункта или Точный пункт требует сверки",
      "category": "Категория",
      "zone": "Участок чертежа",
      "status": "warning",
      "comment": "Замечание",
      "evidence": "Что видно на чертеже",
      "fix": "Рекомендация",
      "confidence": "low"
    }
  ],
  "not_assessed": [
    {
      "category": "Категория",
      "reason": "Причина"
    }
  ],
  "missing_data": [
    "Недостающие данные"
  ]
}

Не добавляй markdown и текст вне JSON.
"""


def get_client(api_key: str):

    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError(
            "Не найден GEMINI_API_KEY. Добавь API-ключ "
            "из Google AI Studio в Secrets или переменные окружения."
        )

    key = api_key.strip().strip('"').strip("'")

    if key.lower().startswith("bearer "):
        raise ValueError(
            "Передан Bearer/OAuth-токен. Нужен API key "
            "из Google AI Studio: "
            "https://aistudio.google.com/app/apikey"
        )

    return genai.Client(api_key=key)


def prepare_image(image_bytes: bytes):

    image = Image.open(BytesIO(image_bytes))

    image = ImageOps.exif_transpose(image)

    image = image.convert("RGB")

    image.thumbnail((2048, 2048))

    output = BytesIO()

    image.save(
        output,
        format="JPEG",
        quality=88,
        optimize=True,
    )

    output.seek(0)

    return Image.open(output).copy()


def generate_with_retry(client, image, user_prompt):

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        temperature=0.1,
    )

    last_error = None

    for attempt in range(MAX_ATTEMPTS):

        try:

            response = client.models.generate_content(
                model=MODEL_NAME,
                contents=[
                    image,
                    user_prompt,
                ],
                config=config,
            )

            if not response.text:
                raise ValueError(
                    "Gemini вернул пустой ответ."
                )

            return response

        except Exception as error:

            last_error = error

            error_text = str(error).lower()

            temporary_errors = [
                "503",
                "unavailable",
                "high demand",
                "429",
                "resource_exhausted",
                "500",
                "internal server error",
                "internal",
                "timeout",
                "timed out",
                "temporarily",
                "connection reset",
                "connection error",
            ]

            is_temporary = any(
                item in error_text
                for item in temporary_errors
            )

            if not is_temporary:
                raise

            if attempt == MAX_ATTEMPTS - 1:
                break

            delay = RETRY_DELAYS[attempt]

            delay += random.uniform(0, 1)

            time.sleep(delay)

    raise RuntimeError(
        "Gemini временно недоступен после "
        f"{MAX_ATTEMPTS} попыток. "
        f"Последняя ошибка: {last_error}"
    )


def get_building_norms(building_type: str):

    value = str(building_type).lower()

    if any(x in value for x in [
        "одноквартир",
        "частный дом",
        "коттедж",
        "индивидуальный",
    ]):

        keys = ["residential_single"]

    elif any(x in value for x in [
        "обществен",
        "павильон",
        "музей",
        "выстав",
        "офис",
        "школ",
        "магазин",
        "кафе",
    ]):

        keys = ["public"]

    elif any(x in value for x in [
        "многоквартир",
        "жилой комплекс",
        "квартирный дом",
    ]):

        keys = []

    else:

        keys = []

    keys += [
        "lighting",
        "seismic",
        "additional",
    ]

    result = []

    for key in keys:
        result.extend(NORMS.get(key, []))

    return result


def extract_json(text: str):

    if not text:
        raise ValueError("ИИ вернул пустой ответ.")

    text = text.strip()

    try:
        return json.loads(text)

    except json.JSONDecodeError:
        pass

    match = re.search(
        r"\{.*\}",
        text,
        re.DOTALL,
    )

    if not match:
        raise ValueError("JSON не найден в ответе ИИ.")

    return json.loads(match.group(0))


def calculate_score(checks):

    confirmed = []

    for item in checks:

        status = item.get("status")

        confidence = item.get("confidence")

        evidence = str(
            item.get("evidence", "")
        ).strip()

        clause = str(
            item.get("clause", "")
        ).strip()

        norm = str(
            item.get("norm", "")
        ).strip()

        if len(evidence) < 15:
            continue

        if not clause:
            continue

        if clause.lower() in (
            "точный пункт требует сверки",
            "не указан",
            "неизвестно",
        ):
            continue

        if not norm:
            continue

        if confidence != "high":
            continue

        if status in ("ok", "error"):
            confirmed.append(item)

    if not confirmed:

        return None, (
            "Оценка не рассчитана. "
            "Нет достаточного количества подтверждённых "
            "нормативных проверок."
        )

    passed = sum(
        item["status"] == "ok"
        for item in confirmed
    )

    failed = sum(
        item["status"] == "error"
        for item in confirmed
    )

    score = round(
        passed / len(confirmed) * 100
    )

    note = (
        f"Подтверждённых проверок: {len(confirmed)}. "
        f"Соответствует: {passed}. "
        f"Нарушения: {failed}. "
        "Показатель предварительный."
    )

    return score, note


def normalize_report(data):

    if not isinstance(data, dict):

        raise ValueError(
            "Некорректный формат ответа ИИ."
        )

    checks = data.get("checks", [])

    if not isinstance(checks, list):
        checks = []

    valid_statuses = {
        "ok",
        "error",
        "warning",
    }

    normalized = []

    for item in checks:

        if not isinstance(item, dict):
            continue

        status = str(
            item.get("status", "warning")
        ).lower().strip()

        if status not in valid_statuses:
            status = "warning"

        confidence = str(
            item.get("confidence", "low")
        ).lower().strip()

        if confidence not in (
            "high",
            "medium",
            "low",
        ):
            confidence = "low"

        clause = str(
            item.get(
                "clause",
                "Точный пункт требует сверки",
            )
        ).strip()

        evidence = str(
            item.get("evidence", "")
        ).strip()

        if (
            not clause
            or clause.lower() == "точный пункт требует сверки"
        ):
            status = "warning"

        if status == "ok" and len(evidence) < 15:
            status = "warning"

        if status == "ok" and confidence != "high":
            status = "warning"

        normalized.append({

            "norm": str(
                item.get(
                    "norm",
                    "Нормативный документ",
                )
            ),

            "clause": clause,

            "category": str(
                item.get(
                    "category",
                    "Общая проверка",
                )
            ),

            "zone": str(
                item.get(
                    "zone",
                    "Не определено",
                )
            ),

            "status": status,

            "comment": str(
                item.get("comment", "")
            ),

            "evidence": evidence,

            "fix": str(
                item.get("fix", "")
            ),

            "confidence": confidence,
        })

    score, score_note = calculate_score(
        normalized
    )

    not_assessed = data.get(
        "not_assessed",
        [],
    )

    missing_data = data.get(
        "missing_data",
        [],
    )

    if not isinstance(not_assessed, list):
        not_assessed = []

    if not isinstance(missing_data, list):
        missing_data = []

    return {

        "building_type": str(
            data.get(
                "building_type",
                "Не определено",
            )
        ),

        "summary": str(
            data.get(
                "summary",
                "Анализ завершён.",
            )
        ),

        "score": score,

        "score_note": score_note,

        "checks": normalized,

        "not_assessed": not_assessed,

        "missing_data": missing_data,

        "norm_catalog": NORM_CATALOG_URL,
    }


def analyze_drawing_bytes(
    image_bytes: bytes,
    api_key: str,
    notes: str = "",
) -> dict:

    try:

        client = get_client(api_key)

        image = prepare_image(image_bytes)

        norms = get_building_norms(notes)

        user_prompt = f"""
Проведи предварительный архитектурный анализ изображения.

ДАННЫЕ ПРОЕКТА:
{notes if notes.strip() else "Не предоставлены."}

НОРМАТИВНЫЕ ДОКУМЕНТЫ ДЛЯ ОРИЕНТИРА:
{json.dumps(norms, ensure_ascii=False, indent=2)}

ВАЖНО:

Список документов не содержит полного текста требований.
Он не подтверждает актуальность и применимость документов.

Не выдавай название документа за доказательство
соответствия конкретному требованию.

Не придумывай номера пунктов и размеры.

Если конкретное требование неизвестно,
используй статус warning.

Не ставь ok только потому, что не заметил нарушения.

Проводи только те проверки, для которых есть
достаточные исходные данные.

Верни JSON по заданной схеме.
"""

        response = generate_with_retry(
            client,
            image,
            user_prompt,
        )

        data = extract_json(response.text)

        return normalize_report(data)

    except Exception as error:

        error_text = str(error)

        lowered = error_text.lower()

        if (
            "access_token_type_unsupported" in lowered
            or "api key not valid" in lowered
            or "unauthenticated" in lowered
            or "401" in lowered
        ):

            error_text = (
                "Gemini не принимает GEMINI_API_KEY. "
                "Проверь, что используется API key из Google AI Studio, "
                "а не OAuth access token. "
                "Имя переменной: GEMINI_API_KEY. "
                "После замены ключа перезапусти приложение. "
                f"Ответ Google: {error_text}"
            )

        elif (
            "503" in lowered
            or "unavailable" in lowered
            or "high demand" in lowered
        ):

            error_text = (
                "Сервис Gemini сейчас перегружен. "
                "PLANWISE AI автоматически повторил запрос, "
                "но сервер не восстановил соединение. "
                "Подожди немного и запусти анализ ещё раз. "
                f"Подробности: {error_text}"
            )

        elif (
            "429" in lowered
            or "resource_exhausted" in lowered
        ):

            error_text = (
                "Превышен лимит запросов Gemini API. "
                "Проверь квоту и ограничения своего проекта "
                "в Google AI Studio. "
                f"Подробности: {error_text}"
            )

        return {

            "error": f"Ошибка анализа: {error_text}",

            "summary": "",

            "building_type": "Не определено",

            "score": None,

            "score_note": "Оценка не рассчитана.",

            "checks": [],

            "not_assessed": [],

            "missing_data": [],

            "norm_catalog": NORM_CATALOG_URL,
        }


def format_report_text(report):

    if "error" in report:
        return report["error"]

    score = report.get("score")

    if score is None:
        score_text = "Не рассчитана"

    else:
        score_text = f"{score}/100"

    lines = [

        "PLANWISE AI — Анализ чертежа",

        "",

        f"Тип здания: {report.get('building_type')}",

        f"Оценка: {score_text}",

        report.get("score_note", ""),

        "",

        report.get("summary", ""),
    ]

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

        lines.extend([

            "",

            "НЕ ПРОВЕРЕНО:",
        ])

        for item in report["not_assessed"]:

            if isinstance(item, dict):

                lines.append(
                    f"- {item.get('category', '')}: "
                    f"{item.get('reason', '')}"
                )

            else:

                lines.append(f"- {item}")

    if report.get("missing_data"):

        lines.extend([

            "",

            "НЕДОСТАЮЩИЕ ДАННЫЕ:",
        ])

        for item in report["missing_data"]:

            lines.append(f"- {item}")

    lines.extend([

        "",

        "Каталог нормативных документов РК:",

        NORM_CATALOG_URL,

        "",

        "Результат является предварительным анализом, "
        "а не официальной экспертизой.",
    ])

    return "\n".join(lines)
