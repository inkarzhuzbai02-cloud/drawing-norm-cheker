import os
import re
import html
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import streamlit as st
import pandas as pd

from auth import (
    register_user,
    login_user,
    logout_user,
    is_authenticated,
)
from db import (
    load_user_data,
    save_project,
    delete_project,
    save_report,
    save_chat_message,
    clear_chat,
    save_state,
)
from analyzer import analyze_drawing_bytes, calculate_score
from chat_bot import ask_model, get_api_key as get_gemini_key, describe_api_error


# ============================================================
# 1. CONFIG
# ============================================================

st.set_page_config(
    page_title="PLANWISE AI",
    page_icon="📐",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ============================================================
# 0. АВТОРИЗАЦИЯ
# ============================================================

if not is_authenticated():
    st.title("PLANWISE AI")
    st.subheader("Добро пожаловать!")

    tab1, tab2 = st.tabs(["Вход", "Регистрация"])

    with tab1:
        login_email = st.text_input("Email", key="login_email")
        login_password = st.text_input(
            "Пароль",
            type="password",
            key="login_password",
        )

        if st.button("Войти", use_container_width=True, key="btn_login"):
            try:
                login_user(login_email, login_password)
                st.success("Вход выполнен!")
                st.rerun()
            except Exception as e:
                st.error(f"Ошибка входа: {e}")

    with tab2:
        reg_email = st.text_input("Email", key="reg_email")
        reg_password = st.text_input(
            "Пароль",
            type="password",
            key="reg_password",
        )
        reg_password2 = st.text_input(
            "Повтори пароль",
            type="password",
            key="reg_password2",
        )

        if st.button("Создать аккаунт", use_container_width=True, key="btn_register"):
            if not reg_email or not reg_password:
                st.warning("Заполни все поля")
            elif reg_password != reg_password2:
                st.error("Пароли не совпадают")
            elif len(reg_password) < 8:
                st.error("Пароль должен содержать минимум 8 символов")
            else:
                try:
                    register_user(reg_email, reg_password)
                    st.success(
                        "Аккаунт создан. Проверь почту для подтверждения."
                    )
                except Exception as e:
                    st.error(f"Ошибка регистрации: {e}")

    st.stop()


# Загрузка данных пользователя из Supabase (один раз за сессию).
# Вызывается до чтения языка и страницы, чтобы они восстановились.
load_user_data()


st.sidebar.write(f"Аккаунт: {st.session_state.get('user_email', '')}")

if st.sidebar.button("Выйти", key="btn_logout"):
    logout_user()
    st.rerun()


LANGS = {
    "Русский": "ru",
    "Қазақша": "kk",
    "English": "en",
}

T = {
    "ru": {
        "dashboard": "Главная",
        "projects": "Проекты",
        "analysis": "Проверка норм РК",
        "assistant": "AI Architect",
        "budget": "Бюджет и смета",
        "scale": "Масштабы",
        "analytics": "Аналитика",
        "settings": "Настройки",
        "welcome": "Твоя архитектурная рабочая среда",
        "subtitle": "Проектируй, анализируй и рассчитывай в одном месте.",
        "projects_count": "Проекты",
        "analyses": "Проверки",
        "budget_total": "Бюджет",
        "tools": "Инструменты",
        "upload": "Загрузи чертёж",
        "city": "Город строительства",
        "building": "Тип здания",
        "notes": "Дополнительная информация",
        "analyze": "Начать анализ",
        "result": "Результаты анализа",
        "length": "Длина комнаты (м)",
        "width": "Ширина комнаты (м)",
        "height": "Высота потолка (м)",
        "openings": "Площадь проёмов (м²)",
        "waste": "Запас (%)",
        "price": "Стоимость за единицу (₸)",
        "currency": "₸",
        "ask": "Напиши свой вопрос",
        "send": "Отправить",
        "clear": "Очистить диалог",
        "save_project": "Создать проект",
        "project_name": "Название проекта",
        "project_type": "Тип проекта",
        "budget_input": "Планируемый бюджет (₸)",
        "calculate": "Рассчитать",
    },
    "kk": {
        "dashboard": "Басты бет",
        "projects": "Жобалар",
        "analysis": "ҚР нормаларын тексеру",
        "assistant": "AI Architect",
        "budget": "Бюджет және смета",
        "scale": "Масштабтар",
        "analytics": "Аналитика",
        "settings": "Баптаулар",
        "welcome": "Сәулеттік жұмыс кеңістігің",
        "subtitle": "Жобала, талда және есепте.",
        "projects_count": "Жобалар",
        "analyses": "Тексерулер",
        "budget_total": "Бюджет",
        "tools": "Құралдар",
        "upload": "Сызбаны жүкте",
        "city": "Құрылыс қаласы",
        "building": "Ғимарат түрі",
        "notes": "Қосымша ақпарат",
        "analyze": "Талдауды бастау",
        "result": "Талдау нәтижелері",
        "length": "Бөлме ұзындығы (м)",
        "width": "Бөлме ені (м)",
        "height": "Төбе биіктігі (м)",
        "openings": "Ойықтар ауданы (м²)",
        "waste": "Қор (%)",
        "price": "Бірлік бағасы (₸)",
        "currency": "₸",
        "ask": "Сұрағыңды жаз",
        "send": "Жіберу",
        "clear": "Диалогты тазалау",
        "save_project": "Жоба құру",
        "project_name": "Жоба атауы",
        "project_type": "Жоба түрі",
        "budget_input": "Жоспарланған бюджет (₸)",
        "calculate": "Есептеу",
    },
    "en": {
        "dashboard": "Dashboard",
        "projects": "Projects",
        "analysis": "KZ Code Check",
        "assistant": "AI Architect",
        "budget": "Budget & Cost",
        "scale": "Scale Converter",
        "analytics": "Analytics",
        "settings": "Settings",
        "welcome": "Your architectural workspace",
        "subtitle": "Design, analyze and calculate in one place.",
        "projects_count": "Projects",
        "analyses": "Analyses",
        "budget_total": "Budget",
        "tools": "Tools",
        "upload": "Upload drawing",
        "city": "Construction city",
        "building": "Building type",
        "notes": "Additional information",
        "analyze": "Start analysis",
        "result": "Analysis results",
        "length": "Room length (m)",
        "width": "Room width (m)",
        "height": "Ceiling height (m)",
        "openings": "Openings area (m²)",
        "waste": "Waste (%)",
        "price": "Unit price (₸)",
        "currency": "₸",
        "ask": "Ask your question",
        "send": "Send",
        "clear": "Clear chat",
        "save_project": "Create project",
        "project_name": "Project name",
        "project_type": "Project type",
        "budget_input": "Planned budget (₸)",
        "calculate": "Calculate",
    },
}


DASH_TEXT = {
    "ru": {
        "latest": "Последние новости архитектуры",
        "latest_desc": "Новые проекты, здания, технологии и события из архитектурного мира.",
        "building_week": "Здание недели",
        "idea_day": "Архитектурная идея дня",
        "explore": "Здания, которые стоит изучить",
        "news_category": "Тема",
        "news_region": "Регион",
        "all_categories": "Все темы",
        "all_regions": "Все регионы",
        "refresh": "Обновить новости",
        "open_article": "Читать статью",
        "discuss": "Разобрать с AI Architect",
        "source": "Источник",
        "updated": "Лента обновляется автоматически раз в 30 минут.",
        "original_language": "Публикации отображаются на языке оригинала.",
        "no_news": "Сейчас не удалось загрузить новости. Попробуй обновить ленту позже.",
        "source_status": "Доступно источников",
        "news_count": "Публикаций",
        "all_news": "Все новости",
        "tip": "Совет",
        "about_building": "Архитектурная особенность",
        "architect": "Архитектор",
        "year": "Год",
        "location": "Местоположение",
        "tools_desc": "Рабочие инструменты для твоих проектов.",
        "recent_reports": "Последние проверки",
        "no_reports": "Здесь появятся результаты твоих проверок чертежей.",
        "no_projects": "Создай первый проект, чтобы вести его бюджет и результаты.",
        "digest": "АРХИТЕКТУРНЫЙ ДАЙДЖЕСТ",
        "architecture_world": "МИР АРХИТЕКТУРЫ",
        "view_project": "Открыть проект",
        "sources": "Источники новостей",
        "checklist": "Что стоит подготовить",
        "news_filter_empty": "По выбранным фильтрам публикаций нет.",
    },
    "kk": {
        "latest": "Сәулет әлеміндегі соңғы жаңалықтар",
        "latest_desc": "Жаңа жобалар, ғимараттар, технологиялар және сәулет оқиғалары.",
        "building_week": "Апта ғимараты",
        "idea_day": "Күннің сәулеттік идеясы",
        "explore": "Зерттеуге тұрарлық ғимараттар",
        "news_category": "Тақырып",
        "news_region": "Аймақ",
        "all_categories": "Барлық тақырып",
        "all_regions": "Барлық аймақ",
        "refresh": "Жаңалықтарды жаңарту",
        "open_article": "Мақаланы оқу",
        "discuss": "AI Architect-пен талдау",
        "source": "Дереккөз",
        "updated": "Жаңалықтар әр 30 минут сайын жаңартылады.",
        "original_language": "Жарияланымдар түпнұсқа тілінде көрсетіледі.",
        "no_news": "Қазір жаңалықтарды жүктеу мүмкін болмады. Кейінірек қайталап көр.",
        "source_status": "Қолжетімді дереккөздер",
        "news_count": "Жарияланымдар",
        "all_news": "Барлық жаңалық",
        "tip": "Кеңес",
        "about_building": "Сәулеттік ерекшелігі",
        "architect": "Сәулетші",
        "year": "Жылы",
        "location": "Орналасуы",
        "tools_desc": "Жобаларыңа арналған жұмыс құралдары.",
        "recent_reports": "Соңғы тексерулер",
        "no_reports": "Сызбаларды тексеру нәтижелері осында көрсетіледі.",
        "no_projects": "Бюджет пен нәтижелерді бақылау үшін алғашқы жобаңа атау бер.",
        "digest": "СӘУЛЕТ ДАЙДЖЕСТІ",
        "architecture_world": "СӘУЛЕТ ӘЛЕМІ",
        "view_project": "Жобаны ашу",
        "sources": "Жаңалық дереккөздері",
        "checklist": "Дайындау керек мәліметтер",
        "news_filter_empty": "Таңдалған сүзгілер бойынша жарияланымдар табылмады.",
    },
    "en": {
        "latest": "Latest architecture news",
        "latest_desc": "New projects, buildings, technologies and events from the architecture world.",
        "building_week": "Building of the week",
        "idea_day": "Architecture idea of the day",
        "explore": "Buildings worth exploring",
        "news_category": "Topic",
        "news_region": "Region",
        "all_categories": "All topics",
        "all_regions": "All regions",
        "refresh": "Refresh news",
        "open_article": "Read article",
        "discuss": "Discuss with AI Architect",
        "source": "Source",
        "updated": "The feed refreshes automatically every 30 minutes.",
        "original_language": "Articles are displayed in their original language.",
        "no_news": "News could not be loaded right now. Please try again later.",
        "source_status": "Available sources",
        "news_count": "Articles",
        "all_news": "All news",
        "tip": "Tip",
        "about_building": "Architectural feature",
        "architect": "Architect",
        "year": "Year",
        "location": "Location",
        "tools_desc": "Workspace tools for your projects.",
        "recent_reports": "Recent analyses",
        "no_reports": "Your drawing analysis results will appear here.",
        "no_projects": "Create your first project to track its budget and results.",
        "digest": "ARCHITECTURE DIGEST",
        "architecture_world": "WORLD OF ARCHITECTURE",
        "view_project": "Open project",
        "sources": "News sources",
        "checklist": "What to prepare",
        "news_filter_empty": "No articles match the selected filters.",
    },
}


# Полный перевод статических элементов интерфейса
UI_TRANSLATIONS = {
    "kk": {
        "Создавай и отслеживай архитектурные проекты.": "Сәулеттік жобаларды жаса және бақыла.",
        "Предварительный AI-анализ архитектурных чертежей.": "Сәулеттік сызбаларды алдын ала AI арқылы талдау.",
        "AI-помощник по архитектуре, проектированию и строительству.": "Сәулет, жобалау және құрылыс бойынша AI көмекшісі.",
        "Расчёт количества материалов и стоимости строительства.": "Материалдар көлемі мен құрылыс құнын есептеу.",
        "Перевод размеров между архитектурными масштабами.": "Сәулеттік масштабтар арасындағы өлшемдерді түрлендіру.",
        "Статистика твоих проектов и проверок.": "Жобаларың мен тексерулеріңнің статистикасы.",
        "Настройки PLANWISE AI.": "PLANWISE AI баптаулары.",
        "Совет:": "Кеңес:", "Проект создан!": "Жоба құрылды!", "Введи название проекта.": "Жоба атауын енгіз.",
        "Пока нет проектов.": "Әзірге жобалар жоқ.", "Тип:": "Түрі:", "Бюджет:": "Бюджет:", "Удалить": "Жою",
        "Загруженный чертёж": "Жүктелген сызба", "Сначала загрузи чертёж.": "Алдымен сызбаны жүкте.",
        "Не найден GEMINI_API_KEY.": "GEMINI_API_KEY табылмады.", "Gemini анализирует чертёж...": "Gemini сызбаны талдап жатыр...",
        "Не найден GROQ_API_KEY.": "GROQ_API_KEY табылмады.", "AI Architect думает...": "AI Architect ойланып жатыр...",
        "Примеры вопросов": "Сұрақтар үлгілері", "Параметры помещения": "Бөлме параметрлері",
        "Площадь пола": "Еден ауданы", "Периметр": "Периметр", "Площадь стен": "Қабырға ауданы",
        "Ламинат": "Ламинат", "Подложка": "Төсем", "Плинтус": "Еден жиегі", "Шпаклёвка": "Сылақ", "Краска стен": "Қабырға бояуы", "Краска потолка": "Төбе бояуы",
        "Материал": "Материал", "Количество с запасом": "Қормен есептелген мөлшер", "Цена за единицу": "Бірлік бағасы",
        "Итоговая стоимость": "Жалпы құны", "В пределах бюджета. Остаток:": "Бюджет шегінде. Қалғаны:", "Превышение бюджета:": "Бюджеттен асып кетті:",
        "Исходный масштаб 1:N": "Бастапқы масштаб 1:N", "Целевой масштаб 1:M": "Мақсатты масштаб 1:M", "Размер на чертеже": "Сызбадағы өлшем", "Единица измерения": "Өлшем бірлігі",
        "Реальный размер": "Нақты өлшем", "Новый размер": "Жаңа өлшем", "В сантиметрах": "Сантиметрмен",
        "Всего проектов": "Жобалардың жалпы саны", "Всего анализов": "Талдаулардың жалпы саны", "Средняя оценка": "Орташа баға", "Результаты проверок": "Тексеру нәтижелері", "Соответствие": "Сәйкестік", "Бюджеты проектов": "Жобалар бюджеті", "Общий бюджет проектов": "Жобалардың жалпы бюджеті",
        "Информация о приложении": "Қосымша туралы ақпарат", "Версия: 3.0": "Нұсқа: 3.0", "Очистить кэш новостей": "Жаңалықтар кэшін тазалау", "Кэш новостей очищен.": "Жаңалықтар кэші тазартылды.", "AI-сервисы": "AI қызметтері", "Подключён": "Қосылған", "Ключ не найден": "Кілт табылмады",
        "Предварительное соответствие": "Алдын ала сәйкестік", "Категория:": "Санат:", "Пункт:": "Тармақ:", "Статус:": "Мәртебе:", "Замечание:": "Ескерту:", "Доказательство:": "Дәлел:", "Рекомендация:": "Ұсыныс:", "Не удалось проверить": "Тексеру мүмкін болмады", "Недостающие данные": "Жетіспейтін деректер",
        "Открыть": "Ашу", "Здание недели": "Апта ғимараты",
    },
    "en": {
        "Создавай и отслеживай архитектурные проекты.": "Create and track architectural projects.",
        "Предварительный AI-анализ архитектурных чертежей.": "Preliminary AI analysis of architectural drawings.",
        "AI-помощник по архитектуре, проектированию и строительству.": "AI assistant for architecture, design and construction.",
        "Расчёт количества материалов и стоимости строительства.": "Calculate material quantities and construction costs.",
        "Перевод размеров между архитектурными масштабами.": "Convert dimensions between architectural scales.",
        "Статистика твоих проектов и проверок.": "Statistics for your projects and analyses.",
        "Настройки PLANWISE AI.": "PLANWISE AI settings.",
        "Совет:": "Tip:", "Проект создан!": "Project created!", "Введи название проекта.": "Enter a project name.", "Пока нет проектов.": "There are no projects yet.", "Тип:": "Type:", "Бюджет:": "Budget:", "Удалить": "Delete",
        "Загруженный чертёж": "Uploaded drawing", "Сначала загрузи чертёж.": "Upload a drawing first.",
        "Не найден GEMINI_API_KEY.": "GEMINI_API_KEY not found.", "Gemini анализирует чертёж...": "Gemini is analyzing the drawing...",
        "Не найден GROQ_API_KEY.": "GROQ_API_KEY not found.", "AI Architect думает...": "AI Architect is thinking...", "Примеры вопросов": "Example questions",
        "Параметры помещения": "Room parameters", "Площадь пола": "Floor area", "Периметр": "Perimeter", "Площадь стен": "Wall area",
        "Ламинат": "Laminate", "Подложка": "Underlay", "Плинтус": "Skirting board", "Шпаклёвка": "Putty", "Краска стен": "Wall paint", "Краска потолка": "Ceiling paint",
        "Материал": "Material", "Количество с запасом": "Quantity incl. waste", "Цена за единицу": "Unit price", "Итоговая стоимость": "Total cost", "В пределах бюджета. Остаток:": "Within budget. Remaining:", "Превышение бюджета:": "Over budget by:",
        "Исходный масштаб 1:N": "Original scale 1:N", "Целевой масштаб 1:M": "Target scale 1:M", "Размер на чертеже": "Drawing dimension", "Единица измерения": "Unit of measurement", "Реальный размер": "Actual size", "Новый размер": "New size", "В сантиметрах": "In centimeters",
        "Всего проектов": "Total projects", "Всего анализов": "Total analyses", "Средняя оценка": "Average score", "Результаты проверок": "Analysis results", "Соответствие": "Compliance", "Бюджеты проектов": "Project budgets", "Общий бюджет проектов": "Total project budget",
        "Информация о приложении": "Application information", "Версия: 3.0": "Version: 3.0", "Очистить кэш новостей": "Clear news cache", "Кэш новостей очищен.": "News cache cleared.", "AI-сервисы": "AI services", "Подключён": "Connected", "Ключ не найден": "Key not found",
        "Предварительное соответствие": "Preliminary compliance", "Категория:": "Category:", "Пункт:": "Clause:", "Статус:": "Status:", "Замечание:": "Note:", "Доказательство:": "Evidence:", "Рекомендация:": "Recommendation:", "Не удалось проверить": "Could not be checked", "Недостающие данные": "Missing data", "Открыть": "Open", "Здание недели": "Building of the week",
    },
}


def tx(text):
    """Перевод статической подписи интерфейса на выбранный язык."""
    return UI_TRANSLATIONS.get(lang, {}).get(text, text)


NEWS_CATEGORIES = {
    "ru": [
        "Все темы",
        "Здания и проекты",
        "Устойчивость",
        "Технологии",
        "Материалы",
        "Город",
        "События",
        "Интерьеры",
    ],
    "kk": [
        "Барлық тақырып",
        "Ғимараттар мен жобалар",
        "Тұрақтылық",
        "Технологиялар",
        "Материалдар",
        "Қала",
        "Оқиғалар",
        "Интерьер",
    ],
    "en": [
        "All topics",
        "Buildings & Projects",
        "Sustainability",
        "Technology",
        "Materials",
        "Urbanism",
        "Events",
        "Interiors",
    ],
}

NEWS_REGIONS = {
    "ru": [
        "Все регионы",
        "Казахстан",
        "Азия",
        "Европа",
        "Северная Америка",
        "Южная Америка",
        "Ближний Восток",
        "Африка",
        "Океания",
    ],
    "kk": [
        "Барлық аймақ",
        "Қазақстан",
        "Азия",
        "Еуропа",
        "Солтүстік Америка",
        "Оңтүстік Америка",
        "Таяу Шығыс",
        "Африка",
        "Океания",
    ],
    "en": [
        "All regions",
        "Kazakhstan",
        "Asia",
        "Europe",
        "North America",
        "South America",
        "Middle East",
        "Africa",
        "Oceania",
    ],
}


# ============================================================
# 2. SESSION STATE
# ============================================================

DEFAULT_STATE = {
    "language": "ru",
    "page": "dashboard",
    "projects": [],
    "reports": [],
    "chat": [],
    "total_budget": 0,
}

for key, value in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = value


lang = st.session_state.language
tr = T[lang]
dt = DASH_TEXT[lang]


# ============================================================
# 3. ARCHITECTURE NEWS SOURCES
# ============================================================

NEWS_FEEDS = [
    {
        "name": "Dezeen",
        "url": "https://www.dezeen.com/architecture/feed/",
    },
    {
        "name": "ArchDaily",
        "url": "https://www.archdaily.com/rss.xml",
    },
    {
        "name": "The Architect's Newspaper",
        "url": "https://www.archpaper.com/feed/",
    },
]


class TextExtractor(HTMLParser):
    """Удаляет HTML-теги из описаний RSS."""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def get_text(self):
        return " ".join(self.parts)


def clean_html(raw_text):
    if not raw_text:
        return ""

    parser = TextExtractor()

    try:
        parser.feed(str(raw_text))
        result = " ".join(parser.get_text().split())
    except Exception:
        result = re.sub(r"<[^>]+>", " ", str(raw_text))

    return html.unescape(result).strip()


def get_local_tag(tag):
    return tag.split("}")[-1].lower()


def get_node_value(node, possible_names):
    for child in list(node):
        if get_local_tag(child.tag) in possible_names:
            value = "".join(child.itertext()).strip()

            if value:
                return value

    return ""


def get_node_link(node):
    for child in list(node):
        if get_local_tag(child.tag) == "link":
            href = child.attrib.get("href")

            if href:
                return href

            if child.text:
                return child.text.strip()

    return ""


def get_node_image(node, description=""):
    for child in node.iter():
        tag = get_local_tag(child.tag)

        if tag in ("thumbnail", "content", "enclosure"):
            image_url = (
                child.attrib.get("url")
                or child.attrib.get("href")
            )

            if image_url and any(
                ext in image_url.lower()
                for ext in [".jpg", ".jpeg", ".png", ".webp", "image"]
            ):
                return image_url

    match = re.search(
        r'<img[^>]+src=["\']([^"\']+)["\']',
        description,
        flags=re.IGNORECASE,
    )

    if match:
        return match.group(1)

    return ""


def parse_news_date(raw_date):
    if not raw_date:
        return None

    try:
        parsed = parsedate_to_datetime(raw_date)

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed
    except Exception:
        pass

    try:
        parsed = datetime.fromisoformat(
            raw_date.replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed
    except Exception:
        return None


def parse_rss_feed(feed):
    request = urllib.request.Request(
        feed["url"],
        headers={
            "User-Agent": "PLANWISE-AI/1.0 architecture-news-reader",
            "Accept": "application/rss+xml, application/xml, text/xml",
        },
    )

    with urllib.request.urlopen(request, timeout=8) as response:
        xml_data = response.read()

    root = ET.fromstring(xml_data)

    nodes = []

    for node in root.iter():
        tag = get_local_tag(node.tag)

        if tag in ("item", "entry"):
            nodes.append(node)

    articles = []

    for node in nodes:
        title = get_node_value(node, {"title"})

        if not title:
            continue

        raw_link = get_node_link(node)
        link = urljoin(feed["url"], raw_link)

        parsed_link = urlparse(link)

        if parsed_link.scheme not in ("http", "https"):
            continue

        description = get_node_value(
            node,
            {
                "description",
                "summary",
                "encoded",
                "content",
            },
        )

        date_text = get_node_value(
            node,
            {
                "pubdate",
                "published",
                "updated",
                "date",
            },
        )

        image_url = get_node_image(node, description)

        if image_url:
            image_url = urljoin(feed["url"], image_url)

        articles.append({
            "title": clean_html(title),
            "description": clean_html(description)[:450],
            "analysis_excerpt": clean_html(description)[:6000],
            "url": link,
            "image": image_url,
            "source": feed["name"],
            "date": parse_news_date(date_text),
        })

    return articles


@st.cache_data(ttl=1800, show_spinner=False)
def load_architecture_news():
    all_articles = []
    successful_sources = []
    failed_sources = []

    for feed in NEWS_FEEDS:
        try:
            articles = parse_rss_feed(feed)

            if articles:
                all_articles.extend(articles)

            successful_sources.append(feed["name"])

        except Exception:
            failed_sources.append(feed["name"])

    unique_articles = []
    used_links = set()

    for article in all_articles:
        if article["url"] in used_links:
            continue

        used_links.add(article["url"])
        unique_articles.append(article)

    unique_articles.sort(
        key=lambda item: item["date"] or datetime.min.replace(
            tzinfo=timezone.utc
        ),
        reverse=True,
    )

    return {
        "articles": unique_articles,
        "successful_sources": successful_sources,
        "failed_sources": failed_sources,
    }


# ============================================================
# 4. NEWS FILTERS
# ============================================================

def detect_category(article):
    text = (
        article.get("title", "")
        + " "
        + article.get("description", "")
    ).lower()

    keywords = {
        "Устойчивость": [
            "sustainable", "sustainability", "green building",
            "carbon", "energy efficient", "ecological",
            "climate", "эколог", "устойчив",
        ],
        "Технологии": [
            "artificial intelligence", "ai ", "robot",
            "digital", "3d printing", "smart building",
            "technology", "технолог", "искусственный интеллект",
        ],
        "Материалы": [
            "timber", "wood", "concrete", "steel",
            "material", "brick", "stone", "деревян",
            "бетон", "материал",
        ],
        "События": [
            "biennale", "festival", "award", "competition",
            "exhibition", "conference", "prize", "конкурс",
            "выставка", "фестиваль",
        ],
        "Интерьеры": [
            "interior", "furniture", "lighting", "interior design",
            "интерьер", "мебель",
        ],
        "Город": [
            "urban", "city", "public space", "masterplan",
            "urbanism", "landscape", "город", "общественное пространство",
        ],
    }

    for category, words in keywords.items():
        if any(word in text for word in words):
            return category

    return "Здания и проекты"


def detect_region(article):
    text = (
        article.get("title", "")
        + " "
        + article.get("description", "")
    ).lower()

    regions = {
        "Казахстан": [
            "kazakhstan", "almaty", "astana", "shymkent",
            "kazakh", "казахстан", "алматы", "астана",
        ],
        "Азия": [
            "china", "japan", "korea", "india", "singapore",
            "taiwan", "vietnam", "thailand", "asia",
            "китай", "япония", "индия",
        ],
        "Европа": [
            "uk", "london", "france", "paris", "germany",
            "berlin", "italy", "spain", "sweden", "norway",
            "europe", "европа",
        ],
        "Северная Америка": [
            "usa", "united states", "new york", "chicago",
            "canada", "toronto", "mexico", "north america",
        ],
        "Южная Америка": [
            "brazil", "chile", "argentina", "peru",
            "colombia", "south america",
        ],
        "Ближний Восток": [
            "uae", "dubai", "abu dhabi", "saudi",
            "qatar", "israel", "middle east",
        ],
        "Африка": [
            "africa", "nigeria", "kenya", "morocco",
            "south africa", "egypt",
        ],
        "Океания": [
            "australia", "sydney", "melbourne",
            "new zealand", "oceania",
        ],
    }

    for region, words in regions.items():
        if any(word in text for word in words):
            return region

    return "Мир"


def filter_news(articles, selected_category, selected_region, language):
    category_map = {
        "ru": {
            "Все темы": "all",
            "Здания и проекты": "Здания и проекты",
            "Устойчивость": "Устойчивость",
            "Технологии": "Технологии",
            "Материалы": "Материалы",
            "Город": "Город",
            "События": "События",
            "Интерьеры": "Интерьеры",
        },
        "kk": {
            "Барлық тақырып": "all",
            "Ғимараттар мен жобалар": "Здания и проекты",
            "Тұрақтылық": "Устойчивость",
            "Технологиялар": "Технологии",
            "Материалдар": "Материалы",
            "Қала": "Город",
            "Оқиғалар": "События",
            "Интерьер": "Интерьеры",
        },
        "en": {
            "All topics": "all",
            "Buildings & Projects": "Здания и проекты",
            "Sustainability": "Устойчивость",
            "Technology": "Технологии",
            "Materials": "Материалы",
            "Urbanism": "Город",
            "Events": "События",
            "Interiors": "Интерьеры",
        },
    }

    region_map = {
        "ru": {
            "Все регионы": "all",
            "Казахстан": "Казахстан",
            "Азия": "Азия",
            "Европа": "Европа",
            "Северная Америка": "Северная Америка",
            "Южная Америка": "Южная Америка",
            "Ближний Восток": "Ближний Восток",
            "Африка": "Африка",
            "Океания": "Океания",
        },
        "kk": {
            "Барлық аймақ": "all",
            "Қазақстан": "Казахстан",
            "Азия": "Азия",
            "Еуропа": "Европа",
            "Солтүстік Америка": "Северная Америка",
            "Оңтүстік Америка": "Южная Америка",
            "Таяу Шығыс": "Ближний Восток",
            "Африка": "Африка",
            "Океания": "Океания",
        },
        "en": {
            "All regions": "all",
            "Kazakhstan": "Казахстан",
            "Asia": "Азия",
            "Europe": "Европа",
            "North America": "Северная Америка",
            "South America": "Южная Америка",
            "Middle East": "Ближний Восток",
            "Africa": "Африка",
            "Oceania": "Океания",
        },
    }

    wanted_category = category_map[language].get(
        selected_category,
        "all",
    )

    wanted_region = region_map[language].get(
        selected_region,
        "all",
    )

    result = []

    for article in articles:
        category = detect_category(article)
        region = detect_region(article)

        if wanted_category != "all" and category != wanted_category:
            continue

        if wanted_region != "all" and region != wanted_region:
            continue

        article_copy = dict(article)
        article_copy["category"] = category
        article_copy["region"] = region

        result.append(article_copy)

    return result


# ============================================================
# 5. ARCHITECTURE BUILDINGS LIBRARY
# ============================================================

BUILDINGS = [
    {
        "name": "Heydar Aliyev Center",
        "location": {
            "ru": "Баку, Азербайджан",
            "kk": "Баку, Әзербайжан",
            "en": "Baku, Azerbaijan",
        },
        "architect": "Zaha Hadid Architects",
        "year": "2012",
        "feature": {
            "ru": "Плавные поверхности и непрерывные линии формируют единый архитектурный объём. Здание показывает, как сложная геометрия влияет на восприятие общественного пространства.",
            "kk": "Ирек беттер мен үздіксіз сызықтар біртұтас сәулеттік көлем қалыптастырады. Ғимарат күрделі геометрияның қоғамдық кеңістікке әсерін көрсетеді.",
            "en": "Fluid surfaces and continuous lines create a unified architectural volume. The project demonstrates how complex geometry shapes public space.",
        },
        "url": "https://www.heydaraliyevcenter.az/",
        "tag": "PARAMETRIC DESIGN",
    },
    {
        "name": "Louvre Abu Dhabi",
        "location": {
            "ru": "Абу-Даби, ОАЭ",
            "kk": "Әбу-Даби, БАӘ",
            "en": "Abu Dhabi, UAE",
        },
        "architect": "Jean Nouvel",
        "year": "2017",
        "feature": {
            "ru": "Купол создаёт эффект светового дождя. Перфорированная конструкция управляет естественным освещением и формирует комфортную тень.",
            "kk": "Күмбез жарық жаңбыры әсерін тудырады. Перфорацияланған құрылым табиғи жарықты реттеп, көлеңке қалыптастырады.",
            "en": "The dome creates a rain-of-light effect. Its layered geometry filters daylight and provides shade.",
        },
        "url": "https://www.louvreabudhabi.ae/",
        "tag": "LIGHT & SHADOW",
    },
    {
        "name": "Salk Institute",
        "location": {
            "ru": "Ла-Хойя, США",
            "kk": "Ла-Хойя, АҚШ",
            "en": "La Jolla, USA",
        },
        "architect": "Louis Kahn",
        "year": "1965",
        "feature": {
            "ru": "Симметричная композиция, бетон и открытый двор создают выразительную связь между архитектурой, горизонтом и океаном.",
            "kk": "Симметрия, бетон және ашық аула сәулет, көкжиек пен мұхит арасындағы байланысты көрсетеді.",
            "en": "A symmetrical composition, concrete and an open courtyard connect architecture, horizon and ocean.",
        },
        "url": "https://www.salk.edu/about/architecture/",
        "tag": "COMPOSITION",
    },
    {
        "name": "Sydney Opera House",
        "location": {
            "ru": "Сидней, Австралия",
            "kk": "Сидней, Аустралия",
            "en": "Sydney, Australia",
        },
        "architect": "Jørn Utzon",
        "year": "1973",
        "feature": {
            "ru": "Система оболочек стала главным элементом силуэта здания. Проект показывает роль конструктивной идеи в создании узнаваемого образа.",
            "kk": "Қабықшалар жүйесі ғимараттың басты көркемдік элементіне айналды. Жоба конструктивтік идеяның маңызын көрсетеді.",
            "en": "Its shell structures define the building's silhouette. The project shows how structural ideas can shape architectural identity.",
        },
        "url": "https://www.sydneyoperahouse.com/",
        "tag": "STRUCTURE",
    },
    {
        "name": "Fallingwater",
        "location": {
            "ru": "Пенсильвания, США",
            "kk": "Пенсильвания, АҚШ",
            "en": "Pennsylvania, USA",
        },
        "architect": "Frank Lloyd Wright",
        "year": "1939",
        "feature": {
            "ru": "Консольные террасы продолжают горизонтальные линии скал. Здание связано с природным рельефом и водопадом.",
            "kk": "Консольді террасалар жартастардың көлденең сызықтарын жалғастырады. Ғимарат табиғи рельеф пен сарқырамамен байланысады.",
            "en": "Cantilevered terraces extend the horizontal lines of the rocks. The house responds directly to the landscape and waterfall.",
        },
        "url": "https://fallingwater.org/",
        "tag": "LANDSCAPE",
    },
    {
        "name": "Khan Shatyr",
        "location": {
            "ru": "Астана, Казахстан",
            "kk": "Астана, Қазақстан",
            "en": "Astana, Kazakhstan",
        },
        "architect": "Foster + Partners",
        "year": "2010",
        "feature": {
            "ru": "Большая прозрачная оболочка создаёт внутреннее общественное пространство. Проект учитывает климатические условия Астаны.",
            "kk": "Үлкен мөлдір қабық ішкі қоғамдық кеңістік қалыптастырады. Жоба Астана климатының ерекшеліктерін ескереді.",
            "en": "A large transparent enclosure creates an indoor public space. The project responds to Astana's climate.",
        },
        "url": "https://www.fosterandpartners.com/projects/khan-shatyr-entertainment-centre",
        "tag": "CLIMATE DESIGN",
    },
    {
        "name": "Centre Pompidou",
        "location": {
            "ru": "Париж, Франция",
            "kk": "Париж, Франция",
            "en": "Paris, France",
        },
        "architect": "Renzo Piano & Richard Rogers",
        "year": "1977",
        "feature": {
            "ru": "Инженерные коммуникации вынесены на фасад. Это освобождает внутренние пространства и превращает конструкцию в часть архитектурного образа.",
            "kk": "Инженерлік жүйелер қасбетке шығарылған. Бұл ішкі кеңістікті босатып, конструкцияны сәулеттік бейненің бөлігіне айналдырады.",
            "en": "Services are exposed on the facade. This frees the interior and makes the structure part of the architectural expression.",
        },
        "url": "https://www.centrepompidou.fr/en",
        "tag": "HIGH-TECH",
    },
]


ARCHITECTURE_IDEAS = [
    {
        "title": {
            "ru": "Начинай проект с движения человека",
            "kk": "Жобаны адам қозғалысынан баста",
            "en": "Start with human movement",
        },
        "text": {
            "ru": "Нарисуй основные маршруты до разработки фасада. Проверь, как человек входит, перемещается между зонами и выходит из здания.",
            "kk": "Қасбетті жобаламас бұрын негізгі қозғалыс бағыттарын сыз. Адамның ғимаратқа кіруін, аймақтар арасында қозғалуын және шығуын тексер.",
            "en": "Map the main circulation routes before designing the facade. Check how people enter, move between zones and leave the building.",
        },
    },
    {
        "title": {
            "ru": "Используй естественное освещение",
            "kk": "Табиғи жарықты пайдалан",
            "en": "Use natural daylight",
        },
        "text": {
            "ru": "Учитывай ориентацию здания по сторонам света. Размещай рабочие и жилые зоны с учётом солнечного света и перегрева.",
            "kk": "Ғимараттың күнге қатысты бағытын ескер. Жұмыс және тұрғын аймақтарды күн сәулесі мен қызып кету жағдайына қарай орналастыр.",
            "en": "Consider the building's orientation. Place work and living areas with daylight and overheating in mind.",
        },
    },
    {
        "title": {
            "ru": "Проверяй проект в разрезе",
            "kk": "Жобаны қимада тексер",
            "en": "Review the section",
        },
        "text": {
            "ru": "План не показывает всю пространственную структуру. Разрез помогает проверить высоту помещений, лестницы, уровни и естественный свет.",
            "kk": "Жоспар кеңістіктің толық құрылымын көрсетпейді. Қима бөлме биіктігін, баспалдақты, деңгейлерді және табиғи жарықты тексеруге көмектеседі.",
            "en": "A plan does not show the full spatial structure. Sections help review room heights, stairs, levels and daylight.",
        },
    },
    {
        "title": {
            "ru": "Проектируй гибкие пространства",
            "kk": "Икемді кеңістіктерді жобала",
            "en": "Design flexible spaces",
        },
        "text": {
            "ru": "Продумай, как помещение будет использоваться через 5–10 лет. Модульная мебель и свободная планировка упрощают изменения.",
            "kk": "Бөлменің 5–10 жылдан кейін қалай қолданылатынын ойластыр. Модульдік жиһаз бен еркін жоспарлау өзгерістерді жеңілдетеді.",
            "en": "Think about how a room could be used in 5–10 years. Modular furniture and flexible layouts make adaptation easier.",
        },
    },
    {
        "title": {
            "ru": "Учитывай климат и материалы",
            "kk": "Климат пен материалдарды ескер",
            "en": "Consider climate and materials",
        },
        "text": {
            "ru": "Подбирай материалы с учётом температуры, влажности, ветра и обслуживания. Это влияет на срок службы здания.",
            "kk": "Материалдарды температура, ылғалдылық, жел және күтім жағдайына қарай таңда. Бұл ғимараттың қызмет ету мерзіміне әсер етеді.",
            "en": "Choose materials based on temperature, humidity, wind and maintenance. These factors affect building life.",
        },
    },
    {
        "title": {
            "ru": "Не забывай о масштабе человека",
            "kk": "Адам масштабын ұмытпа",
            "en": "Keep human scale in mind",
        },
        "text": {
            "ru": "Сравни высоту дверей, ширину проходов, размеры мебели и высоту этажей. Человек должен комфортно пользоваться пространством.",
            "kk": "Есік биіктігін, өту жолдарының енін, жиһаз өлшемін және қабат биіктігін салыстыр. Кеңістік адамға ыңғайлы болуы керек.",
            "en": "Compare door heights, corridor widths, furniture dimensions and floor heights. Spaces should feel comfortable to use.",
        },
    },
    {
        "title": {
            "ru": "Работай с пустым пространством",
            "kk": "Бос кеңістікпен жұмыс істе",
            "en": "Design the space between buildings",
        },
        "text": {
            "ru": "Двор, терраса, атриум и площадь влияют на качество проекта так же, как внутренние помещения.",
            "kk": "Аула, терраса, атриум және алаң ішкі бөлмелер сияқты жобаның сапасына әсер етеді.",
            "en": "Courtyards, terraces, atriums and plazas are as important to a project as interior rooms.",
        },
    },
    {
        "title": {
            "ru": "Используй повторение элементов",
            "kk": "Элементтердің қайталануын пайдалан",
            "en": "Use repetition and rhythm",
        },
        "text": {
            "ru": "Повторение колонн, окон и конструктивных модулей создаёт ритм фасада и упрощает координацию проекта.",
            "kk": "Бағандар, терезелер және конструктивтік модульдердің қайталануы қасбет ырғағын қалыптастырады және жобаны үйлестіреді.",
            "en": "Repeating columns, windows and structural modules creates facade rhythm and simplifies coordination.",
        },
    },
]


# ============================================================
# 6. DESIGN SYSTEM
# ============================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root {
    --bg: #F7F8FC;
    --sidebar: #FFFFFF;
    --panel: #FFFFFF;
    --panel-hover: #F2F0FF;
    --border: #E5E7F0;
    --text: #202338;
    --muted: #687086;
    --accent: #8067E8;
    --accent-strong: #694ED6;
    --accent-soft: #F0EDFF;
    --success: #159B68;
    --warning: #B7791F;
    --danger: #D9485F;
}

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
.stApp {
    background: radial-gradient(circle at 85% 5%, rgba(128, 103, 232, 0.09), transparent 28%), var(--bg);
    color: var(--text);
}
header[data-testid="stHeader"] { background: rgba(247, 248, 252, 0.92); }
[data-testid="stAppViewContainer"] { background: transparent; }
section[data-testid="stSidebar"] { background: var(--sidebar); border-right: 1px solid var(--border); }
section[data-testid="stSidebar"] * { color: var(--text); }
.block-container { max-width: 1500px; padding-top: 2rem; padding-bottom: 4rem; }
h1, h2, h3, h4 { color: #25263A !important; letter-spacing: -0.5px; }
p, label, .stCaption, [data-testid="stMarkdownContainer"] p { color: var(--muted); }
a { color: #7258D6 !important; }
a:hover { color: #543BB8 !important; }
hr { border-color: var(--border); }
[data-testid="stMetric"] {
    background: linear-gradient(145deg, #FFFFFF, #F8F7FF);
    border: 1px solid var(--border); border-radius: 17px; padding: 19px 21px;
    box-shadow: 0 3px 14px rgba(35, 31, 72, 0.035);
    transition: transform 0.2s ease, border-color 0.2s ease;
}
[data-testid="stMetric"]:hover { transform: translateY(-3px); border-color: #B9AAFA; }
[data-testid="stMetricLabel"] { color: #687086 !important; }
[data-testid="stMetricValue"] { color: #7258D6 !important; font-weight: 800; }
.stButton button, .stDownloadButton button {
    background: linear-gradient(135deg, #8067E8, #694ED6); color: #FFFFFF !important;
    border: 1px solid #8067E8; border-radius: 11px; min-height: 42px; font-weight: 650;
    transition: all 0.2s ease;
}
.stButton button:hover, .stDownloadButton button:hover {
    background: linear-gradient(135deg, #927FF0, #745BE0); border-color: #A99AF4; transform: translateY(-2px);
}
.stButton button:focus-visible, a:focus-visible, input:focus-visible, textarea:focus-visible {
    outline: 3px solid #B8ACFF !important; outline-offset: 3px;
}
.stButton button[kind="secondary"] { background: #F4F2FF; color: #5944B5 !important; border: 1px solid #DED8FA; }
.stButton button[kind="secondary"]:hover { background: #EBE7FF; border-color: #B9AAFA; }
input, textarea { color: #25263A !important; }
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
    background: #FFFFFF !important; border-color: #D9DCE8 !important; border-radius: 10px !important;
}
[data-baseweb="select"] * { color: #25263A !important; }
[data-testid="stFileUploader"] { background: #FFFFFF; border: 1px dashed #B9B0E8; border-radius: 14px; padding: 12px; }
[data-testid="stExpander"] { background: #FFFFFF; border: 1px solid var(--border); border-radius: 13px; }
[data-testid="stChatMessage"] { background: #FFFFFF; border: 1px solid var(--border); border-radius: 14px; }
[data-testid="stProgressBar"] > div > div { background: linear-gradient(90deg, #7661E9, #B39CFF); }
.hero {
    position: relative; overflow: hidden;
    background: radial-gradient(circle at 88% 15%, rgba(151, 126, 255, 0.16), transparent 28%),
        linear-gradient(120deg, #F0EDFF, #FFFFFF 65%, #F5F1FF);
    border: 1px solid #DED8FA; border-radius: 24px; padding: 38px; margin-bottom: 26px;
    animation: fadeIn 0.6s ease both;
}
.hero-label { display: inline-block; color: #654CC5; background: #EAE5FF; border: 1px solid #D6CCFF; padding: 7px 12px; border-radius: 30px; font-size: 11px; font-weight: 800; letter-spacing: 1.5px; margin-bottom: 18px; }
.hero h1 { font-size: clamp(28px, 4vw, 43px); font-weight: 800; line-height: 1.15; margin: 0 0 12px 0; color: #25263A !important; }
.hero p { font-size: 16px; max-width: 680px; line-height: 1.7; color: #626A80; }
.hero-small { color: #7258D6 !important; font-size: 12px !important; font-weight: 700; letter-spacing: 2px; margin-top: 22px; }
.section-eyebrow { color: #7258D6; font-size: 11px; font-weight: 800; letter-spacing: 1.7px; margin-bottom: 7px; }
.section-description { color: var(--muted); font-size: 14px; margin-top: -8px; margin-bottom: 20px; }
.tool-card { background: linear-gradient(145deg, #FFFFFF, #F8F7FF); border: 1px solid var(--border); border-radius: 17px; padding: 22px; min-height: 135px; margin-bottom: 12px; transition: all 0.22s ease; box-shadow: 0 3px 14px rgba(35, 31, 72, 0.025); }
.tool-card:hover { transform: translateY(-4px); border-color: #B9AAFA; background: var(--panel-hover); }
.tool-icon { font-size: 25px; margin-bottom: 14px; }
.tool-title { color: #292A40; font-size: 16px; font-weight: 750; }
.news-card { background: linear-gradient(145deg, #FFFFFF, #F8F7FF); border: 1px solid var(--border); border-radius: 17px; padding: 20px; min-height: 220px; margin-bottom: 13px; transition: all 0.2s ease; }
.news-card:hover { border-color: #B9AAFA; transform: translateY(-3px); }
.news-meta { color: #8067D9; font-size: 11px; font-weight: 750; letter-spacing: 0.7px; margin-bottom: 12px; }
.news-title { color: #292A40; font-size: 17px; font-weight: 750; line-height: 1.45; margin-bottom: 10px; }
.news-description { color: #687086; font-size: 13px; line-height: 1.65; margin-bottom: 15px; }
.news-source { color: #8067D9; font-size: 11px; font-weight: 700; }
.feature-card { background: radial-gradient(circle at 90% 0%, rgba(153, 129, 255, 0.12), transparent 40%), linear-gradient(145deg, #F3F0FF, #FFFFFF); border: 1px solid #E0DAFA; border-radius: 19px; padding: 23px; min-height: 280px; }
.feature-tag { display: inline-block; color: #654CC5; background: #ECE8FF; border: 1px solid #DED6FF; border-radius: 30px; padding: 6px 10px; font-size: 10px; font-weight: 800; letter-spacing: 1px; margin-bottom: 15px; }
.feature-card h3 { font-size: 22px; margin-bottom: 10px; }
.feature-card p { font-size: 13px; line-height: 1.7; }
.idea-card { background: linear-gradient(130deg, #F0EDFF, #FFFFFF); border: 1px solid #DED8FA; border-radius: 19px; padding: 24px; min-height: 210px; }
.idea-label { color: #7258D6; font-size: 11px; font-weight: 800; letter-spacing: 1.4px; margin-bottom: 12px; }
.idea-card h3 { font-size: 20px; margin-bottom: 12px; }
.idea-card p { color: #626A80; font-size: 14px; line-height: 1.7; }
.info-panel { background: #FFFFFF; border: 1px solid var(--border); border-left: 3px solid #927BFF; border-radius: 12px; padding: 17px 19px; margin: 12px 0; }
.info-panel p { margin: 0; line-height: 1.65; }
.sidebar-brand { background: linear-gradient(135deg, #F0EDFF, #FFFFFF); border: 1px solid #DED8FA; border-radius: 15px; padding: 17px; margin-bottom: 15px; }
.sidebar-brand h2 { margin: 0; font-size: 21px; color: #292A40 !important; }
.sidebar-brand p { color: #7258D6; font-size: 10px; font-weight: 800; letter-spacing: 1.5px; margin: 7px 0 0 0; }
.status-dot { color: #159B68; }
@keyframes fadeIn { from { opacity: 0; transform: translateY(9px); } to { opacity: 1; transform: translateY(0); } }
@media (max-width: 800px) { .block-container { padding: 1rem; } .hero { padding: 24px; } .news-card { min-height: auto; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; } }
</style>
""", unsafe_allow_html=True)


# ============================================================
# 7. SIDEBAR
# ============================================================

PAGES = {
    "dashboard": tr["dashboard"],
    "projects": tr["projects"],
    "analysis": tr["analysis"],
    "assistant": tr["assistant"],
    "budget": tr["budget"],
    "scale": tr["scale"],
    "analytics": tr["analytics"],
    "settings": tr["settings"],
}

with st.sidebar:
    st.markdown(
        """
        <div class="sidebar-brand">
            <h2>📐 PLANWISE AI</h2>
            <p>ARCHITECTURE WORKSPACE</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    for key, title in PAGES.items():
        if st.button(
            title,
            key=f"nav_{key}",
            use_container_width=True,
            type=(
                "primary"
                if st.session_state.page == key
                else "secondary"
            ),
        ):
            st.session_state.page = key
            save_state(page=key)
            st.rerun()

    st.divider()

    selected_language = st.selectbox(
        "Language / Язык / Тіл",
        list(LANGS.keys()),
        index=list(LANGS.values()).index(lang),
    )

    if LANGS[selected_language] != lang:
        st.session_state.language = LANGS[selected_language]
        save_state(language=LANGS[selected_language])
        st.rerun()

    st.divider()
    st.caption("PLANWISE AI • ARCHITECTURE TECHNOLOGY")
    st.caption("Version 3.0")


page = st.session_state.page


# ============================================================
# 8. COMMON FUNCTIONS
# ============================================================

def section_title(title, description=None):
    st.title(title)

    if description:
        st.markdown(
            f'<div class="section-description">{html.escape(description)}</div>',
            unsafe_allow_html=True,
        )


def get_report_score(report):
    """Не превращаем warning в баллы, в том числе в старых отчётах."""
    checks = report.get("checks") or []
    score, _, _, _, _ = calculate_score(
        [item for item in checks if isinstance(item, dict)]
    )
    return score


def score_label(score):
    if score is None:
        return {"ru": "Не рассчитана", "kk": "Есептелмеді", "en": "Not calculated"}[lang]
    return f"{score:.0f}/100"


def show_report(report):
    if "error" in report:
        st.error(report["error"])
        return

    st.subheader(tr["result"])

    score = get_report_score(report)
    arch_score = report.get("architecture_score")

    labels = {
        "ru": ("Архитектурное качество", "Подтверждённое соответствие нормам РК",
               "Преимущества проекта", "Стоит обратить внимание", "Недостаточно данных для архитектурной оценки",
               "Нормативные проверки", "Подтверждённые нарушения", "Нет подтверждённых нарушений. Это не означает полного соответствия.", "Потенциальные нарушения требуют сверки", "Дополнительные исходные данные"),
        "kk": ("Сәулеттік сапа", "ҚР нормаларына расталған сәйкестік",
               "Жобаның артықшылықтары", "Назар аудару керек", "Сәулеттік бағалау үшін дерек жеткіліксіз",
               "Нормативтік тексерулер", "Расталған бұзушылықтар", "Расталған бұзушылықтар жоқ. Бұл толық сәйкестікті білдірмейді.", "Ықтимал бұзушылықтарды нақтылау керек", "Қосымша бастапқы деректер"),
        "en": ("Architectural quality", "Verified KZ code compliance",
               "Design strengths", "Areas for improvement", "Insufficient data for design assessment",
               "Code checks", "Verified violations", "No verified violations. This does not establish full compliance.", "Potential violations require verification", "Additional project information"),
    }[lang]

    c1, c2 = st.columns(2)
    c1.metric(labels[0], score_label(arch_score))
    c2.metric(labels[1], score_label(score))
    st.caption(report.get("architecture_score_note", ""))
    if arch_score is not None:
        st.progress(arch_score / 100)
    _, score_note, _, _, _ = calculate_score(
        [item for item in report.get("checks", []) if isinstance(item, dict)]
    )
    st.caption(score_note)
    st.info(report.get("summary", ""))

    arch = report.get("architecture_review", [])
    groups = [
        ("🟢 " + labels[2], [x for x in arch if x.get("rating") is not None and x["rating"] >= 3]),
        ("🟡 " + labels[3], [x for x in arch if x.get("rating") is not None and x["rating"] < 3]),
        ("⚪ " + labels[4], [x for x in arch if x.get("rating") is None]),
    ]
    for heading, items in groups:
        if not items:
            continue
        st.subheader(heading)
        for item in items:
            rating = item.get("rating")
            suffix = f" · {rating}/4" if rating is not None else ""
            with st.expander(f"{item.get('label', '')} · {item.get('zone', '')}{suffix}", expanded=True):
                st.write(item.get("comment", ""))
                if item.get("evidence"):
                    st.write(tx("Доказательство:"), item["evidence"])
                if item.get("recommendation"):
                    st.write(tx("Рекомендация:"), item["recommendation"])

    st.subheader(labels[5])
    confirmed = [x for x in report.get("checks", []) if x.get("status") == "error" and x.get("norm_verified") is True]
    if confirmed:
        st.error(f"{labels[6]}: {len(confirmed)}")
    else:
        st.caption(labels[7])
    if any(x.get("potential_issue") for x in report.get("checks", [])):
        st.warning(labels[8])

    for item in report.get("checks", []):
        status = item.get("status", "warning") if item.get("norm_verified") is True else "warning"

        icon = {
            "ok": "🟢",
            "error": "🔴",
            "warning": "🟡",
        }.get(status, "🟡")

        with st.expander(
            f"{icon} {item.get('norm', 'Проверка')} · {item.get('zone', '')}"
        ):
            st.write("Категория:", item.get("category"))
            st.write("Пункт:", item.get("clause"))
            st.write("Статус:", status)
            st.write("Замечание:", item.get("comment"))
            st.write("Доказательство:", item.get("evidence"))
            st.write("Рекомендация:", item.get("fix"))

            st.caption(
                "Уверенность: " + str(item.get("confidence", "low"))
            )

    climate = report.get("climate_context") or {}
    if climate:
        with st.expander({"ru": "Город и климатические условия", "kk": "Қала және климаттық жағдайлар", "en": "City and climate"}[lang]):
            st.write(climate.get("label", report.get("city", "")))
            for note in climate.get("climate_notes", []) + climate.get("seismic_notes", []):
                st.write("•", note)

    if report.get("not_assessed") or report.get("missing_data"):
        with st.expander(labels[9]):
            if report.get("not_assessed"):
                st.write(tx("Не удалось проверить"))
                for item in report["not_assessed"]:
                    if isinstance(item, dict):
                        st.write(f"• {item.get('category', '')}: {item.get('reason', '')}")
                    else:
                        st.write("•", str(item))
            if report.get("missing_data"):
                st.write(tx("Недостающие данные"))
                for item in report["missing_data"]:
                    st.write("•", item)

    st.caption(
        "Предварительный анализ ИИ. Не заменяет профессиональную "
        "экспертизу проектной документации."
    )


def format_money(value):
    return f"{value:,.0f} ₸".replace(",", " ")


def queue_chat_prompt(prompt):
    """Один путь отправки для кнопки новости и ручного ввода."""
    if st.session_state.get("pending_chat"):
        return False
    st.session_state.pending_chat = {
        "prompt": prompt,
        "user_added": False,
        "user_saved": False,
        "attempted": False,
    }
    return True


def record_db_warning(error):
    """Не выводим токены, ключи, SQL и содержимое сообщения в интерфейс."""
    code = str(getattr(error, "code", "") or "")
    safe_code = code if re.fullmatch(r"[A-Z0-9_-]{1,16}", code) else ""
    detail = type(error).__name__ + (f" ({safe_code})" if safe_code else "")
    st.session_state["chat_db_warning"] = detail


def save_chat_safely(message):
    try:
        save_chat_message(message)
        return True
    except Exception as error:
        record_db_warning(error)
        return False


def process_pending_chat():
    """Ответ Gemini не зависит от возможности записать историю в Supabase."""
    pending = st.session_state.get("pending_chat")
    if not pending or pending.get("attempted"):
        return False
    pending["attempted"] = True

    if not pending.get("user_added", pending.get("user_saved", False)):
        message = {"role": "user", "content": pending["prompt"]}
        st.session_state.chat.append(message)
        pending["user_added"] = True
        # Не блокируем получение ответа при сбое сохранения.
        pending["user_saved"] = save_chat_safely(message)

    try:
        key = get_gemini_key()
        if not key:
            raise ValueError("Не найден GEMINI_API_KEY.")
        answer = ask_model(st.session_state.chat[-20:], key)
    except Exception as error:
        pending["api_error"] = describe_api_error(error)
        return False

    message = {"role": "assistant", "content": answer}
    st.session_state.chat.append(message)
    # Если вопрос не был сохранён, не записываем отдельно ответ в базу.
    if pending.get("user_saved"):
        save_chat_safely(message)
    st.session_state.pop("pending_chat", None)
    return True


def add_news_to_chat(article):
    language = {"ru": "русском", "kk": "казахском", "en": "английском"}[lang]
    excerpt = article.get("analysis_excerpt") or article.get("description") or ""
    prompt = (
        "Разбери эту архитектурную публикацию. "
        "Объясни архитектурную концепцию, конструктивные решения, "
        "материалы, планировочные особенности и идеи для учебного проекта. "
        f"Ответь на {language} языке. Разделяй факты из RSS и предположения. "
        "Если описание не раскрывает детали, прямо укажи это; "
        "не утверждай, что прочитал полный текст по ссылке.\n\n"
        f"Название: {article['title']}\n"
        f"Источник: {article['source']}\n"
        f"Ссылка: {article['url']}\n"
        f"Доступное описание RSS: {excerpt or 'Нет описания'}"
    )

    if not queue_chat_prompt(prompt):
        st.warning("Сначала заверши или отмени предыдущий запрос в AI Architect.")
        return

    st.session_state.page = "assistant"
    try:
        save_state(page="assistant")
    except Exception as error:
        record_db_warning(error)
    st.rerun()


def render_news_card(article, index):
    title = html.escape(article.get("title", ""))
    description = html.escape(
        article.get("description", "")
    )

    source = html.escape(article.get("source", ""))
    category = html.escape(article.get("category", ""))
    region = html.escape(article.get("region", ""))

    url = html.escape(
        article.get("url", ""),
        quote=True,
    )

    date_value = article.get("date")

    if date_value:
        date_text = date_value.strftime("%d.%m.%Y")
    else:
        date_text = "—"

    st.markdown(
        f"""
        <div class="news-card">
            <div class="news-meta">
                {category.upper()} · {region.upper()} · {date_text}
            </div>
            <div class="news-title">{title}</div>
            <div class="news-description">{description}</div>
            <div class="news-source">{source}</div>
            <p style="margin-top:12px; margin-bottom:0;">
                <a href="{url}" target="_blank" rel="noopener noreferrer">
                    {html.escape(dt["open_article"])} ↗
                </a>
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button(
        dt["discuss"],
        key=f"discuss_news_{index}",
        use_container_width=True,
    ):
        add_news_to_chat(article)


# Дополнительные подписи интерфейса
UI_TRANSLATIONS["kk"].update({
"указывай название, тип объекта и планируемый бюджет. Так тебе будет проще сравнивать проекты и следить за затратами.": "Жобаның атауын, түрін және жоспарланған бюджетін көрсет. Осылайша жобаларды салыстырып, шығындарды бақылау оңай болады.",
"Как получить более точный результат:": "Дәлірек нәтиже алу жолы:",
"загружай чертёж хорошего качества. Укажи этажность, назначение помещений, размеры и дополнительные требования к проекту.": "Сапалы сызбаны жүкте. Қабат санын, бөлмелердің мақсатын, өлшемдерін және жобаға қойылатын қосымша талаптарды көрсет.",
"Введи размеры помещения, площадь проёмов и цены материалов. Смета рассчитает ориентировочную стоимость отделки. Цены в таблице редактируются.": "Бөлменің өлшемдерін, ойықтардың ауданын және материалдардың бағасын енгіз. Смета әрлеудің шамамен құнын есептейді. Кестедегі бағаларды өзгертуге болады.",
"Выбери исходный и целевой масштабы. Введи размер с чертежа. Система рассчитает реальный размер и его значение в новом масштабе.": "Бастапқы және мақсатты масштабтарды таңда. Сызбадағы өлшемді енгіз. Жүйе нақты өлшемді және оның жаңа масштабтағы мәнін есептейді.",
"Жилой дом":"Тұрғын үй", "Многоквартирный дом":"Көппәтерлі үй", "Общественное здание":"Қоғамдық ғимарат", "Выставочный павильон":"Көрме павильоны", "Другое":"Басқа", "Одноквартирный жилой дом":"Бір пәтерлі тұрғын үй", "Многоквартирный жилой дом":"Көппәтерлі тұрғын үй", "Школа":"Мектеп", "Офис":"Кеңсе",
"Этажность, площадь, назначение, размеры, особенности планировки...": "Қабат саны, ауданы, мақсаты, өлшемдері, жоспарлау ерекшеліктері...",
"Другой город": "Басқа қала", "Ошибка анализа:": "Талдау қатесі:", "Ошибка:": "Қате:",
"Последний результат совпадает с предыдущим.": "Соңғы нәтиже алдыңғысымен бірдей.",
"Лучший результат:": "Ең жақсы нәтиже:", "Здесь появится статистика после создания проектов и выполнения анализа чертежей.": "Жобалар жасалып, сызбалар талданғаннан кейін статистика осында көрсетіледі.",
"Ориентировочный расчёт выбранных материалов. Он не включает стоимость всех строительных работ, конструкций, инженерных систем и оборудования.": "Таңдалған материалдардың шамамен есебі. Оған барлық құрылыс жұмыстарының, конструкциялардың, инженерлік жүйелер мен жабдықтардың құны кірмейді.",
"Новости загружаются из RSS-лент издательств. Заголовки и описания принадлежат их авторам.": "Жаңалықтар басылымдардың RSS арналарынан жүктеледі. Тақырыптар мен сипаттамалардың авторлық құқығы олардың иелеріне тиесілі.",
"История проектов, проверок и чатов этой версии хранится в текущей сессии. Для постоянного хранения нужно подключить базу данных.": "Бұл нұсқада жобалар, тексерулер және чаттар тарихы ағымдағы сессияда сақталады. Тұрақты сақтау үшін дерекқорды қосу қажет.",
"Результаты AI-анализа требуют проверки специалистом.": "AI талдауының нәтижелерін маман тексеруі қажет.",
"учебный архитектурный инструмент. Результаты AI-анализа требуют проверки специалистом.": "оқу мақсатындағы сәулет құралы. AI талдауының нәтижелерін маман тексеруі қажет.",
"Gemini API:": "Gemini API:", "Groq API:": "Groq API:",
"Gemini API:": "Gemini API", "Groq API:": "Groq",
"Этажность, площадь, назначение, размеры, особенности планировки...": "Қабат саны, ауданы, мақсаты, өлшемдері, жоспарлау ерекшеліктері...",
"Другой город": "Басқа қала", "Ориентировочный расчёт выбранных материалов.": "Таңдалған материалдардың шамамен есебі.",
"Он не включает стоимость всех строительных работ, конструкций, инженерных систем и оборудования.": "Оған барлық құрылыс жұмыстарының, конструкциялардың, инженерлік жүйелер мен жабдықтардың құны кірмейді.",
"Версия: 3.0": "Нұсқа: 3.0", "AI Drawing Analysis: Gemini": "AI сызба талдауы: Gemini", "AI Architect: Groq": "AI Architect: Groq", "Architecture News: RSS": "Сәулет жаңалықтары: RSS",
"Gemini анализирует чертёж...": "Gemini сызбаны талдап жатыр...", "Тип здания:": "Ғимарат түрі:", "Город:": "Қала:",
"Остаток:": "Қалғаны:", "Последний результат выше предыдущего на": "Соңғы нәтиже алдыңғысынан жоғары:", "Последний результат ниже предыдущего на": "Соңғы нәтиже алдыңғысынан төмен:",
"Сначала загрузи чертёж.": "Алдымен сызбаны жүкте.", "Открой проект": "Жобаны аш",
})
UI_TRANSLATIONS["en"].update({
"указывай название, тип объекта и планируемый бюджет. Так тебе будет проще сравнивать проекты и следить за затратами.": "Enter the project name, type and planned budget to compare projects and track expenses more easily.",
"Как получить более точный результат:": "How to get a more accurate result:",
"загружай чертёж хорошего качества. Укажи этажность, назначение помещений, размеры и дополнительные требования к проекту.": "Upload a high-quality drawing. Specify the number of floors, room purposes, dimensions and any additional project requirements.",
"Введи размеры помещения, площадь проёмов и цены материалов. Смета рассчитает ориентировочную стоимость отделки. Цены в таблице редактируются.": "Enter the room dimensions, opening area and material prices. The estimate calculates an approximate finishing cost. Prices in the table are editable.",
"Выбери исходный и целевой масштабы. Введи размер с чертежа. Система рассчитает реальный размер и его значение в новом масштабе.": "Choose the source and target scales, then enter the drawing dimension. The system calculates the real size and its value at the new scale.",
"Жилой дом":"Single-family house", "Многоквартирный дом":"Apartment building", "Общественное здание":"Public building", "Выставочный павильон":"Exhibition pavilion", "Другое":"Other", "Одноквартирный жилой дом":"Single-family house", "Многоквартирный жилой дом":"Apartment building", "Школа":"School", "Офис":"Office",
"Этажность, площадь, назначение, размеры, особенности планировки...": "Number of floors, area, purpose, dimensions, layout details...",
"Другой город": "Other city", "Ошибка анализа:": "Analysis error:", "Ошибка:": "Error:",
"Последний результат совпадает с предыдущим.": "The latest result matches the previous one.",
"Лучший результат:": "Best result:", "Здесь появится статистика после создания проектов и выполнения анализа чертежей.": "Statistics will appear here after you create projects and analyze drawings.",
"Ориентировочный расчёт выбранных материалов. Он не включает стоимость всех строительных работ, конструкций, инженерных систем и оборудования.": "Approximate estimate for the selected materials. It excludes all construction work, structures, engineering systems and equipment.",
"Новости загружаются из RSS-лент издательств. Заголовки и описания принадлежат их авторам.": "News is loaded from publishers' RSS feeds. Headlines and descriptions belong to their respective authors.",
"История проектов, проверок и чатов этой версии хранится в текущей сессии. Для постоянного хранения нужно подключить базу данных.": "In this version, project, analysis and chat history is stored in the current session. Connect a database for persistent storage.",
"Результаты AI-анализа требуют проверки специалистом.": "AI analysis results should be reviewed by a specialist.",
"учебный архитектурный инструмент. Результаты AI-анализа требуют проверки специалистом.": "an educational architecture tool. AI analysis results should be reviewed by a specialist.",
"Gemini API:": "Gemini API:", "Groq API:": "Groq API:",
"Gemini API:": "Gemini API", "Groq API:": "Groq API",
"Этажность, площадь, назначение, размеры, особенности планировки...": "Floors, area, purpose, dimensions, layout details...",
"Другой город": "Other city", "Ориентировочный расчёт выбранных материалов.": "Approximate estimate for selected materials.",
"Он не включает стоимость всех строительных работ, конструкций, инженерных систем и оборудования.": "It excludes all construction work, structures, engineering systems and equipment.",
"Версия: 3.0": "Version: 3.0", "AI Drawing Analysis: Gemini": "AI Drawing Analysis: Gemini", "AI Architect: Groq": "AI Architect: Groq", "Architecture News: RSS": "Architecture News: RSS",
"Gemini анализирует чертёж...": "Gemini is analyzing the drawing...", "Тип здания:": "Building type:", "Город:": "City:",
"Остаток:": "Remaining:", "Последний результат выше предыдущего на": "The latest result is higher than the previous one by", "Последний результат ниже предыдущего на": "The latest result is lower than the previous one by",
"Сначала загрузи чертёж.": "Upload a drawing first.", "Открой проект": "Open project",
})


# ============================================================
# 9. DASHBOARD
# ============================================================

if page == "dashboard":

    st.markdown(
        f"""
        <div class="hero">
            <div class="hero-label">{dt["digest"]}</div>
            <h1>{html.escape(tr["welcome"])}</h1>
            <p>{html.escape(tr["subtitle"])}</p>
            <p class="hero-small">
                PLANWISE AI / ARCHITECTURE TECHNOLOGY
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Main metrics

    c1, c2, c3 = st.columns(3)

    c1.metric(
        tr["projects_count"],
        len(st.session_state.projects),
    )

    c2.metric(
        tr["analyses"],
        len(st.session_state.reports),
    )

    c3.metric(
        tr["budget_total"],
        format_money(st.session_state.total_budget),
    )

    st.divider()

    # Main tools

    st.markdown(
        f'<div class="section-eyebrow">{dt["architecture_world"]}</div>',
        unsafe_allow_html=True,
    )

    st.subheader(tr["tools"])
    st.caption(dt["tools_desc"])

    tools = [
        ("📁", tr["projects"], "projects"),
        ("📐", tr["analysis"], "analysis"),
        ("🤖", tr["assistant"], "assistant"),
        ("💰", tr["budget"], "budget"),
        ("📏", tr["scale"], "scale"),
        ("📊", tr["analytics"], "analytics"),
    ]

    cols = st.columns(3)

    for col, (icon, title, target) in zip(cols * 2, tools):
        with col:
            st.markdown(
                f"""
                <div class="tool-card">
                    <div class="tool-icon">{icon}</div>
                    <div class="tool-title">{html.escape(title)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            open_label = {
                "ru": "Открыть",
                "kk": "Ашу",
                "en": "Open",
            }[lang]

            if st.button(
                open_label,
                key=f"tool_{target}",
                use_container_width=True,
            ):
                st.session_state.page = target
                save_state(page=target)
                st.rerun()

    st.divider()

    # Building of the week

    today = datetime.now()
    week_number = today.isocalendar().week
    building = BUILDINGS[week_number % len(BUILDINGS)]

    st.markdown(
        f'<div class="section-eyebrow">{dt["building_week"].upper()}</div>',
        unsafe_allow_html=True,
    )

    col_building, col_idea = st.columns([1.15, 0.85])

    with col_building:
        st.markdown(
            f"""
            <div class="feature-card">
                <div class="feature-tag">
                    {html.escape(building["tag"])}
                </div>
                <h3>{html.escape(building["name"])}</h3>
                <p>
                    <b>{html.escape(dt["architect"])}:</b>
                    {html.escape(building["architect"])}
                </p>
                <p>
                    <b>{html.escape(dt["location"])}:</b>
                    {html.escape(building["location"][lang])}
                </p>
                <p>
                    <b>{html.escape(dt["year"])}:</b>
                    {html.escape(building["year"])}
                </p>
                <p>{html.escape(building["feature"][lang])}</p>
                <a href="{html.escape(building["url"], quote=True)}"
                   target="_blank" rel="noopener noreferrer">
                    {html.escape(dt["view_project"])} ↗
                </a>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_idea:
        idea_index = today.timetuple().tm_yday % len(ARCHITECTURE_IDEAS)
        idea = ARCHITECTURE_IDEAS[idea_index]

        st.markdown(
            f"""
            <div class="idea-card">
                <div class="idea-label">
                    {dt["idea_day"].upper()}
                </div>
                <h3>{html.escape(idea["title"][lang])}</h3>
                <p>{html.escape(idea["text"][lang])}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()

    # Architecture news

    st.markdown(
        f'<div class="section-eyebrow">ARCHITECTURE NEWS</div>',
        unsafe_allow_html=True,
    )

    st.subheader(dt["latest_desc"])
    st.caption(dt["original_language"])

    filter_col1, filter_col2, filter_col3 = st.columns([1, 1, 0.8])

    with filter_col1:
        selected_category = st.selectbox(
            dt["news_category"],
            NEWS_CATEGORIES[lang],
            key="news_category_filter",
        )

    with filter_col2:
        selected_region = st.selectbox(
            dt["news_region"],
            NEWS_REGIONS[lang],
            key="news_region_filter",
        )

    with filter_col3:
        st.write("")
        st.write("")

        if st.button(
            dt["refresh"],
            use_container_width=True,
        ):
            load_architecture_news.clear()
            st.rerun()

    with st.spinner("Loading architecture news..."):
        news_data = load_architecture_news()

    articles = news_data["articles"]

    successful_sources = news_data["successful_sources"]
    failed_sources = news_data["failed_sources"]

    st.caption(
        f'{dt["source_status"]}: '
        f'{len(successful_sources)}/{len(NEWS_FEEDS)}'
    )

    if successful_sources:
        st.caption(
            f'{dt["source"]}: ' + ", ".join(successful_sources)
        )

    if failed_sources:
        st.caption(
            "Не удалось подключиться: " + ", ".join(failed_sources)
        )

    filtered_articles = filter_news(
        articles,
        selected_category,
        selected_region,
        lang,
    )

    st.caption(
        f'{dt["news_count"]}: {len(filtered_articles)}'
    )

    if filtered_articles:
        news_to_show = filtered_articles[:10]

        for start in range(0, len(news_to_show), 2):
            news_cols = st.columns(2)

            for offset, col in enumerate(news_cols):
                article_index = start + offset

                if article_index >= len(news_to_show):
                    break

                with col:
                    render_news_card(
                        news_to_show[article_index],
                        article_index,
                    )

    elif articles:
        st.info(dt["news_filter_empty"])

    else:
        st.warning(dt["no_news"])

        st.markdown(
            """
            - [Dezeen](https://www.dezeen.com/architecture/)
            - [ArchDaily](https://www.archdaily.com/)
            - [The Architect's Newspaper](https://www.archpaper.com/)
            """
        )

    st.caption(dt["updated"])

    st.divider()

    # Buildings library

    st.markdown(
        f'<div class="section-eyebrow">ARCHITECTURE LIBRARY</div>',
        unsafe_allow_html=True,
    )

    st.subheader(dt["explore"])

    building_cols = st.columns(3)

    for index, item in enumerate(BUILDINGS):
        with building_cols[index % 3]:
            with st.expander(item["name"]):
                st.write(
                    f'**{dt["architect"]}:** {item["architect"]}'
                )

                st.write(
                    f'**{dt["location"]}:** {item["location"][lang]}'
                )

                st.write(
                    f'**{dt["year"]}:** {item["year"]}'
                )

                st.write(item["feature"][lang])

                st.markdown(
                    f'[Официальный сайт проекта]({item["url"]})'
                )

    st.divider()

    # Recent reports

    st.subheader(dt["recent_reports"])

    if st.session_state.reports:
        for report in reversed(st.session_state.reports[-3:]):
            st.write(
                f'📐 {report.get("building_type", "Объект")} · '
                f'Архитектура: {score_label(report.get("architecture_score"))} · '
                f'Нормы РК: {score_label(get_report_score(report))}'
            )
    else:
        st.info(dt["no_reports"])

    if not st.session_state.projects:
        st.info(dt["no_projects"])


# ============================================================
# 10. PROJECTS
# ============================================================

elif page == "projects":

    section_title(
        tr["projects"],
        tx("Создавай и отслеживай архитектурные проекты."),
    )

    st.markdown(
        f"""
        <div class="info-panel">
            <p>
                <b>{tx("Совет:")}</b> {tx("указывай название, тип объекта и планируемый бюджет. Так тебе будет проще сравнивать проекты и следить за затратами.")}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("project_form"):
        name = st.text_input(tr["project_name"])

        project_type = st.selectbox(
            tr["project_type"],
            [tx(x) for x in [
                "Жилой дом", "Многоквартирный дом", "Общественное здание",
                "Выставочный павильон", "Другое",
            ]],
        )

        budget = st.number_input(
            tr["budget_input"],
            min_value=0,
            value=0,
            step=100000,
        )

        submitted = st.form_submit_button(tr["save_project"])

    if submitted:
        if name.strip():
            project = {
                "name": name.strip(),
                "type": project_type,
                "budget": budget,
            }

            save_project(project)
            st.session_state.projects.append(project)
            st.session_state.total_budget += budget

            st.success(tx("Проект создан!"))
            st.rerun()
        else:
            st.warning(tx("Введи название проекта."))

    st.divider()

    if not st.session_state.projects:
        st.info(tx("Пока нет проектов."))
    else:
        for i, project in enumerate(st.session_state.projects):
            with st.expander(project["name"]):
                st.write(tx("Тип:"), project["type"])
                st.write(tx("Бюджет:"), format_money(project["budget"]))

                if st.button(
                    tx("Удалить"),
                    key=f"delete_project_{i}",
                ):
                    delete_project(project["id"])
                    st.session_state.total_budget -= project["budget"]
                    st.session_state.projects.pop(i)
                    st.rerun()


# ============================================================
# 11. DRAWING ANALYSIS
# ============================================================

elif page == "analysis":

    section_title(
        tr["analysis"],
        tx("Предварительный AI-анализ архитектурных чертежей."),
    )

    st.markdown(
        f"""
        <div class="info-panel">
            <p>
                <b>{tx("Как получить более точный результат:")}</b> {tx("загружай чертёж хорошего качества. Укажи этажность, назначение помещений, размеры и дополнительные требования к проекту.")}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    uploaded = st.file_uploader(
        tr["upload"],
        type=["png", "jpg", "jpeg", "webp"],
    )

    if uploaded:
        st.image(
            uploaded,
            caption=tx("Загруженный чертёж"),
            use_container_width=True,
        )

    building_options = {
        "Одноквартирный жилой дом": "single_family",
        "Многоквартирный жилой дом": "multi_family",
        "Общественное здание": "public",
        "Выставочный павильон": "public",
        "Школа": "school",
        "Офис": "office",
        "Другое": "unknown",
    }
    building_type = st.selectbox(
        tr["building"], list(building_options), format_func=tx,
    )

    city = st.selectbox(
        tr["city"],
        [
            "Алматы",
            "Астана",
            "Шымкент",
            "Караганда",
            "Актобе",
            "Усть-Каменогорск",
            "Атырау",
            "Тараз",
            "Другой город",
        ],
    )

    notes = st.text_area(
        tr["notes"],
        placeholder=(
            "Этажность, площадь, назначение, размеры, "
            "особенности планировки..."
        ),
    )

    if st.button(tr["analyze"], type="primary"):
        if uploaded is None:
            st.warning(tx("Сначала загрузи чертёж."))
        else:
            key = os.getenv("GEMINI_API_KEY")

            try:
                key = key or st.secrets.get("GEMINI_API_KEY")
            except Exception:
                pass

            if not key:
                st.error(tx("Не найден GEMINI_API_KEY."))
            else:
                full_notes = (
                    f"Тип здания: {building_type}. "
                    f"Город: {city}. "
                    f"Язык: {lang}. "
                    f"Дополнительные данные: {notes}"
                )

                try:
                    with st.spinner(tx("Gemini анализирует чертёж...")):
                        report = analyze_drawing_bytes(
                            uploaded.getvalue(),
                            api_key=key,
                            notes=full_notes,
                            city=city,
                            building_type=building_options[building_type],
                        )

                    if not isinstance(report, dict):
                        report = {
                            "error": "ИИ вернул результат в неизвестном формате."
                        }

                    if "error" not in report:
                        report["building_type"] = building_type
                        report["city"] = city
                        st.session_state.reports.append(report)
                        save_report(report)

                    show_report(report)

                except Exception as error:
                    st.error(f"Ошибка анализа: {error}")


# ============================================================
# 12. AI ARCHITECT
# ============================================================

elif page == "assistant":

    st.title("AI Архитектор")
    st.caption(
        "Твой персональный помощник по архитектуре, "
        "проектированию и строительству."
    )

    if "chat" not in st.session_state:
        st.session_state.chat = []

    col1, col2 = st.columns([4, 1])
    with col2:
        if st.button(tr["clear"], use_container_width=True):
            clear_chat()
            st.session_state.chat = []
            st.session_state.pop("pending_chat", None)
            st.session_state.pop("chat_db_warning", None)
            st.rerun()

    if st.session_state.get("chat_db_warning"):
        st.warning({
            "ru": "Supabase: не удалось подтвердить сохранение части данных. Чат работает, но эти сообщения могут не сохраниться после выхода.",
            "kk": "Supabase: кейбір деректердің сақталуы расталмады. Чат жұмыс істейді, бірақ шыққаннан кейін хабарлар сақталмауы мүмкін.",
            "en": "Supabase: some data could not be confirmed saved. Chat works, but affected messages may be lost after sign-out.",
        }[lang] + " " + st.session_state["chat_db_warning"])

    for message in st.session_state.chat:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    pending = st.session_state.get("pending_chat")
    user_prompt = st.chat_input(tr["ask"], disabled=bool(pending))
    if user_prompt and queue_chat_prompt(user_prompt):
        st.rerun()

    if pending and pending["attempted"]:
        if pending.get("api_error"):
            st.error(pending["api_error"])
        else:
            st.warning("Предыдущий запрос был прерван. Повтори его или отмени.")
        retry_col, cancel_col = st.columns(2)
        with retry_col:
            if st.button({"ru": "Повторить запрос", "kk": "Қайталау", "en": "Retry"}[lang]):
                pending["attempted"] = False
                st.rerun()
        with cancel_col:
            if st.button({"ru": "Отменить запрос", "kk": "Бас тарту", "en": "Cancel"}[lang]):
                st.session_state.pop("pending_chat", None)
                st.rerun()

    elif pending:
        if not pending.get("user_added", pending.get("user_saved", False)):
            with st.chat_message("user"):
                st.markdown(pending["prompt"])
        with st.spinner(tx("AI Architect думает...")):
            try:
                process_pending_chat()
            except Exception as error:
                pending["api_error"] = (
                    "Ошибка обработчика чата: " + type(error).__name__
                )
        st.rerun()


# ============================================================
# 13. BUDGET
# ============================================================

elif page == "budget":

    section_title(
        tr["budget"],
        tx("Расчёт количества материалов и стоимости строительства."),
    )

    st.markdown(
        f"""
        <div class="info-panel">
            <p>
                {tx("Введи размеры помещения, площадь проёмов и цены материалов. Смета рассчитает ориентировочную стоимость отделки. Цены в таблице редактируются.")}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns(3)

    with c1:
        length = st.number_input(
            tr["length"],
            0.1,
            value=5.0,
        )

    with c2:
        width = st.number_input(
            tr["width"],
            0.1,
            value=4.0,
        )

    with c3:
        height = st.number_input(
            tr["height"],
            0.5,
            value=2.8,
        )

    c1, c2, c3 = st.columns(3)

    with c1:
        openings = st.number_input(
            tr["openings"],
            0.0,
            value=3.5,
        )

    with c2:
        waste = st.number_input(
            tr["waste"],
            0.0,
            50.0,
            10.0,
        )

    with c3:
        budget = st.number_input(
            tr["budget_input"],
            0,
            value=5000000,
            step=100000,
        )

    floor = length * width
    perimeter = 2 * (length + width)
    walls = max(0, perimeter * height - openings)
    factor = 1 + waste / 100

    st.subheader(tx("Параметры помещения"))

    a, b, c = st.columns(3)

    a.metric(tx("Площадь пола"), f"{floor:.2f} м²")
    b.metric(tx("Периметр"), f"{perimeter:.2f} м")
    c.metric(tx("Площадь стен"), f"{walls:.2f} м²")

    prices = {
        "Ламинат": (floor, 6500),
        "Подложка": (floor, 650),
        "Плинтус": (perimeter, 1400),
        "Шпаклёвка": (walls, 1200),
        "Краска стен": (walls, 1800),
        "Краска потолка": (floor, 1600),
    }

    rows = []

    for name, (quantity, price) in prices.items():
        rows.append({
            tx("Материал"): tx(name),
            tx("Количество с запасом"): round(quantity * factor, 2),
            tx("Цена за единицу"): price,
        })

    df = pd.DataFrame(rows)

    edited = st.data_editor(
        df,
        use_container_width=True,
        hide_index=True,
        disabled=[
            tx("Материал"),
            tx("Количество с запасом"),
        ],
    )

    total = sum(
        row[tx("Количество с запасом")] * row[tx("Цена за единицу")]
        for _, row in edited.iterrows()
    )

    st.metric(
        tx("Итоговая стоимость"),
        format_money(total),
    )

    difference = budget - total

    if difference >= 0:
        st.success(
            f"В пределах бюджета. Остаток: {format_money(difference)}"
        )
    else:
        st.error(
            f"Превышение бюджета: {format_money(-difference)}"
        )

    st.caption(
        "Ориентировочный расчёт выбранных материалов. "
        "Он не включает стоимость всех строительных работ, "
        "конструкций, инженерных систем и оборудования."
    )


# ============================================================
# 14. SCALE CONVERTER
# ============================================================

elif page == "scale":

    section_title(
        tr["scale"],
        tx("Перевод размеров между архитектурными масштабами."),
    )

    st.markdown(
        f"""
        <div class="info-panel">
            <p>
                {tx("Выбери исходный и целевой масштабы. Введи размер с чертежа. Система рассчитает реальный размер и его значение в новом масштабе.")}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    scales = [1, 10, 20, 50, 100, 200, 500, 1000]

    c1, c2 = st.columns(2)

    with c1:
        n_from = st.selectbox(
            tx("Исходный масштаб 1:N"),
            scales,
            index=scales.index(50),
        )

    with c2:
        n_to = st.selectbox(
            tx("Целевой масштаб 1:M"),
            scales,
            index=scales.index(100),
        )

    value = st.number_input(
        tx("Размер на чертеже"),
        min_value=0.0,
        value=120.0,
    )

    unit = st.selectbox(
        tx("Единица измерения"),
        ["мм", "см"],
    )

    input_mm = value * 10 if unit == "см" else value

    real_mm = input_mm * n_from
    result_mm = real_mm / n_to

    c1, c2, c3 = st.columns(3)

    c1.metric(
        tx("Реальный размер"),
        f"{real_mm / 1000:.3f} м",
    )

    c2.metric(
        tx("Новый размер"),
        f"{result_mm:.2f} мм",
    )

    c3.metric(
        tx("В сантиметрах"),
        f"{result_mm / 10:.2f} см",
    )

    st.markdown(
        f"""
        <div class="info-panel">
            <p>
                <b>Формула:</b><br>
                Реальный размер = размер на чертеже × знаменатель
                исходного масштаба.<br>
                Новый размер = реальный размер ÷ знаменатель
                целевого масштаба.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ============================================================
# 15. ANALYTICS
# ============================================================

elif page == "analytics":

    section_title(
        tr["analytics"],
        tx("Статистика твоих проектов и проверок."),
    )

    c1, c2, c3 = st.columns(3)

    c1.metric(
        tx("Всего проектов"),
        len(st.session_state.projects),
    )

    c2.metric(
        tx("Всего анализов"),
        len(st.session_state.reports),
    )

    scored_reports = [
        (i, score)
        for i, report in enumerate(st.session_state.reports, start=1)
        if (score := get_report_score(report)) is not None
    ]
    scores = [score for _, score in scored_reports]
    average = sum(scores) / len(scores) if scores else None

    c3.metric(
        {"ru": "Среднее соответствие нормам", "kk": "Нормаларға орташа сәйкестік", "en": "Mean code compliance"}[lang],
        f"{average:.1f}/100" if average is not None else score_label(None),
    )

    if scores:
        st.subheader(tx("Результаты проверок"))

        chart = pd.DataFrame({
            tx("Проверка"): [i for i, _ in scored_reports],
            tx("Соответствие"): scores,
        }).set_index("Проверка")

        st.line_chart(chart)

        best_score = max(scores)
        last_score = scores[-1]

        if len(scores) > 1:
            change = last_score - scores[-2]

            if change > 0:
                st.success(
                    f"Последний результат выше предыдущего на {change:.1f} балла."
                )
            elif change < 0:
                st.info(
                    f"Последний результат ниже предыдущего на {abs(change):.1f} балла."
                )
            else:
                st.info(tx("Последний результат совпадает с предыдущим."))

        st.caption(
            f"{tx('Лучший результат:')} {best_score:.1f}/100"
        )

    arch_scores = [
        (i, report["architecture_score"])
        for i, report in enumerate(st.session_state.reports, start=1)
        if isinstance(report.get("architecture_score"), (float, int))
        and not isinstance(report["architecture_score"], bool)
    ]
    if arch_scores:
        st.subheader({"ru": "Архитектурное качество", "kk": "Сәулеттік сапа", "en": "Architectural quality"}[lang])
        st.metric(tx("Средняя оценка"), f"{sum(x[1] for x in arch_scores) / len(arch_scores):.1f}/100")
        arch_chart = pd.DataFrame({
            tx("Проверка"): [i for i, _ in arch_scores],
            "Architecture / 100": [value for _, value in arch_scores],
        }).set_index(tx("Проверка"))
        st.line_chart(arch_chart)

    if st.session_state.projects:
        st.subheader(tx("Бюджеты проектов"))

        project_df = pd.DataFrame(
            st.session_state.projects
        )

        st.bar_chart(
            project_df.set_index("name")["budget"]
        )

        st.metric(
            tx("Общий бюджет проектов"),
            format_money(
                sum(
                    project["budget"]
                    for project in st.session_state.projects
                )
            ),
        )

    if not scores and not arch_scores and not st.session_state.projects:
        st.info(
            "Здесь появится статистика после создания проектов "
            "и выполнения анализа чертежей."
        )


# ============================================================
# 16. SETTINGS
# ============================================================

elif page == "settings":

    section_title(
        tr["settings"],
        tx("Настройки PLANWISE AI."),
    )

    st.subheader(tx("Информация о приложении"))

    st.write(tx("Версия: 3.0"))
    st.write(tx("AI Drawing Analysis: Gemini"))
    st.write("AI Architect: Gemini")
    st.write(tx("Architecture News: RSS"))

    st.divider()

    st.subheader(dt["sources"])

    st.markdown(
        f"""
        - [Dezeen Architecture](https://www.dezeen.com/architecture/)
        - [ArchDaily](https://www.archdaily.com/)
        - [The Architect's Newspaper](https://www.archpaper.com/)
        """
    )

    st.caption(
        "Новости загружаются из RSS-лент издательств. "
        "Заголовки и описания принадлежат их авторам."
    )

    if st.button(tx("Очистить кэш новостей")):
        load_architecture_news.clear()
        st.success(tx("Кэш новостей очищен."))
        st.rerun()

    st.divider()

    st.subheader(tx("AI-сервисы"))

    gemini_key_exists = bool(os.getenv("GEMINI_API_KEY"))

    try:
        gemini_key_exists = gemini_key_exists or bool(
            st.secrets.get("GEMINI_API_KEY")
        )
    except Exception:
        pass

    st.write(
        tx("Gemini API:"),
        tx("Подключён") if gemini_key_exists else tx("Ключ не найден"),
    )

    st.write(
        "AI Architect (Gemini):",
        tx("Подключён") if gemini_key_exists else tx("Ключ не найден"),
    )

    st.divider()

    st.info(
        "История проектов, проверок и чатов этой версии "
        "хранится в текущей сессии. Для постоянного хранения "
        "нужно подключить базу данных."
    )

    st.markdown(
        "[Официальный каталог нормативных документов РК]"
        "(https://new-shop.ksm.kz/egfntd/ntdgo/kds/)"
    )

    st.caption(
        "PLANWISE AI — " + tx("учебный архитектурный инструмент. Результаты AI-анализа требуют проверки специалистом.")
    )
