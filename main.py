import os
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from analyzer import analyze_drawing_bytes

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="PLANWISE AI — Проверка чертежей по нормам РК")
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_api_key():
    return os.getenv("GEMINI_API_KEY")


@app.get("/", response_class=HTMLResponse)
async def show_page():
    index_path = BASE_DIR / "index.html"
    if not index_path.exists():
        return HTMLResponse(
            "<h1>PLANWISE AI</h1><p>Файл index.html не найден.</p>",
            status_code=500,
        )
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/health")
async def health():
    return {"status": "ok", "service": "PLANWISE AI"}


@app.post("/api/check")
async def check_drawing(
    file: UploadFile = File(...),
    notes: str = Form(""),
    city: str = Form(""),
    building_type: str = Form(""),
):
    api_key = get_api_key()
    if not api_key:
        return JSONResponse(
            status_code=500,
            content={"error": "Не задан GEMINI_API_KEY в переменных окружения Render."},
        )

    allowed = {"image/jpeg", "image/png", "image/webp", "image/tiff", "image/bmp"}
    if file.content_type and file.content_type not in allowed:
        return JSONResponse(
            status_code=415,
            content={"error": "Загрузи изображение JPG, PNG, WEBP, TIFF или BMP."},
        )

    image_bytes = await file.read()
    if not image_bytes:
        return JSONResponse(
            status_code=400,
            content={"error": "Файл чертежа пустой или не передан."},
        )
    if len(image_bytes) > 15 * 1024 * 1024:
        return JSONResponse(
            status_code=413,
            content={"error": "Размер изображения превышает 15 МБ."},
        )

    result = analyze_drawing_bytes(
        image_bytes=image_bytes,
        api_key=api_key,
        notes=notes,
        city=city,
        building_type=building_type,
    )
    return result
