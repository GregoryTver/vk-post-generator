# -*- coding: utf-8 -*-
"""
Генератор постов для товаров на Flask.

Как это работает:
1. Пользователь заполняет форму.
2. Функция generate_post() собирает пост из шаблонов.
3. Готовый текст показывается на странице, его можно скопировать.
4. Кнопки «Опубликовать пост» и «Отложить публикацию» отправляют текст
   в сообщество VK сразу или по расписанию.

Нейросети и база данных не используются — только Python, шаблоны и VK API.
"""

import logging
import os
import random
import re
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

# Загружаем настройки из локального файла .env (он исключён из git).
load_dotenv(Path(__file__).with_name(".env"))

app = Flask(__name__)

# =====================================================================
#  ЖУРНАЛ ПУБЛИКАЦИЙ
#  Пишем в publish.log: время, режим, дату, результат и номер записи.
#  Токен, текст поста и данные пользователя в журнал не попадают.
#  Файл пригодится, если пост не появился: по нему видно ответ VK.
# =====================================================================
LOG_PATH = Path(__file__).with_name("publish.log")
logger = logging.getLogger("postcraft")
logger.setLevel(logging.INFO)

if not logger.handlers:
    try:
        _log_handler = RotatingFileHandler(
            LOG_PATH,
            maxBytes=200_000,
            backupCount=2,
            encoding="utf-8",
        )
        _log_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        )
        logger.addHandler(_log_handler)
    except OSError:
        # Если файл создать нельзя, сайт всё равно должен работать.
        pass

# =====================================================================
#  ПУБЛИКАЦИЯ В VK
#  Токен и ID сообщества лежат в .env, чтобы не попадать в код и браузер.
#  Пример настроек — в файле .env.example.
# =====================================================================
VK_ACCESS_TOKEN = os.getenv("VK_ACCESS_TOKEN", "").strip()
VK_GROUP_ID = os.getenv("VK_GROUP_ID", "").strip()
VK_API_VERSION = os.getenv("VK_API_VERSION", "5.199").strip()
VK_API_URL = "https://api.vk.com/method/wall.post"

# Понятные сообщения для частых ошибок VK.
VK_ERROR_MESSAGES = {
    5: "VK не принял токен. Проверьте VK_ACCESS_TOKEN в .env.",
    7: "У токена нет прав на публикацию. Нужны права wall и роль администратора сообщества.",
    15: "Доступ к публикации запрещён. Проверьте настройки сообщества.",
    27: "VK не разрешил действие для этого токена (ошибка 27). Проверьте, что токен выпущен в настройках сообщества и имеет право wall.",
    100: "VK не принял параметры публикации. Проверьте ID сообщества и версию API.",
    214: "Публикация на стене сообщества отключена в настройках VK.",
}

# Минимальный запас времени для отложенной публикации (в секундах).
# Если VK начнёт отклонять близкие даты, увеличьте значение, например, до 300.
MIN_SCHEDULE_DELAY = 60

# =====================================================================
#  НАСТРОЙКИ СТИЛЯ ГЕНЕРАТОРА
#  Эти же правила описаны простыми словами в файле voice.md.
#  Меняйте значения ниже — пост будет меняться.
# =====================================================================

# ДЛИНА ПОСТА.
# Максимальная длина пользовательского описания внутри поста.
# Хотите короткие посты — уменьшите число, длинные — увеличьте.
MAX_DESCRIPTION_LENGTH = 600

# ХЭШТЕГИ.
# Сколько хэштегов добавлять в конце поста.
HASHTAGS_LIMIT = 5
# Общие хэштеги, которые добавляются всем постам.
BASE_HASHTAGS = ["#покупки", "#рекомендую"]
# Заголовок блока с пользой товара.
BENEFIT_HEADING = "✅ Почему это выгодно:"
# Название товара, если пользователь не заполнил поле.
PRODUCT_FALLBACK = "Этот товар"


# ТОН ПОСТА.
# Для каждого настроения можно изменить:
#   emoji    — эмодзи (1-й идёт в заголовок, 2-й в подводку, 3-й в CTA);
#   titles   — варианты заголовка (случайно выбирается один);
#   intro    — вступительная фраза;
#   benefits — пункты пользы для покупателя;
#   cta      — призыв к действию (CTA);
#   hashtags — тематические хэштеги настроения.
# Чтобы добавить новое настроение, скопируйте любой блок и дайте ему новый ключ.
MOODS = {
    "friendly": {
        "name": "Дружелюбное",
        "emoji": ["😊", "👋", "💚"],
        "titles": [
            "{emoji} {product} — с заботой о вас",
            "{emoji} Знакомьтесь: {product}",
            "{emoji} {product}, который делает день добрее",
        ],
        "intro": "Привет! У нас есть кое-что, что точно пригодится.",
        "benefits": [
            "Помогает закрыть задачу без лишних хлопот.",
            "Сделан так, чтобы пользоваться было просто и приятно.",
        ],
        "cta": "Загляните в карточку товара — будем рады помочь с выбором! {emoji}",
        "hashtags": ["#забота", "#удобство", "#длясебя"],
    },
    "energetic": {
        "name": "Энергичное",
        "emoji": ["🔥", "⚡", "🚀"],
        "titles": [
            "{emoji} {product} — заряжаем на результат!",
            "{emoji} Это {product}. И это мощно!",
            "{emoji} {product}, от которого сложно отказаться",
        ],
        "intro": "Готовы к апгрейду? Тогда смотрите!",
        "benefits": [
            "Экономит время и силы каждый день.",
            "Даёт максимум пользы здесь и сейчас.",
        ],
        "cta": "Не откладывайте — оформите заказ прямо сейчас! {emoji}",
        "hashtags": ["#энергия", "#апгрейд", "#выбор"],
    },
    "premium": {
        "name": "Премиальное",
        "emoji": ["✨", "🖤", "🥂"],
        "titles": [
            "{emoji} {product} — безупречный выбор",
            "{emoji} {product}: качество в деталях",
            "{emoji} Для тех, кто выбирает лучшее: {product}",
        ],
        "intro": "Когда важны детали, этот выбор говорит сам за себя.",
        "benefits": [
            "Продуманное качество в каждой детали.",
            "Подчёркивает ваш вкус и статус.",
        ],
        "cta": "Выберите своё — оформите заказ и оцените детали. {emoji}",
        "hashtags": ["#качество", "#премиум", "#стиль"],
    },
    "expert": {
        "name": "Экспертное",
        "emoji": ["🧠", "📌", "✅"],
        "titles": [
            "{emoji} {product}: коротко о главном",
            "{emoji} {product} — разбираем по полочкам",
            "{emoji} {product}: почему стоит присмотреться",
        ],
        "intro": "Разберём, почему этот товар заслуживает внимания.",
        "benefits": [
            "Практичное решение для повседневных задач.",
            "Понятная польза без лишних обещаний.",
        ],
        "cta": "Посмотрите подробности и оформите заказ, если решение подходит. {emoji}",
        "hashtags": ["#польза", "#практично", "#советы"],
    },
    "funny": {
        "name": "С юмором",
        "emoji": ["😄", "😎", "🎉"],
        "titles": [
            "{emoji} {product}, который лучше, чем понедельник",
            "{emoji} {product}: вы не знали, что вам это нужно",
            "{emoji} Осторожно: {product} вызывает улыбку",
        ],
        "intro": "Спойлер: это не просто товар, это маленький праздник.",
        "benefits": [
            "Делает обычный день чуть приятнее.",
            "Работает так, что вы успеете и кофе попить.",
        ],
        "cta": "Хватит думать — добавьте в корзину и улыбнитесь! {emoji}",
        "hashtags": ["#сюмором", "#настроение", "#покупки"],
    },
}


def _capitalize(text: str) -> str:
    """Делает первую букву заглавной, не трогая остальной текст."""
    return text[0].upper() + text[1:] if text else text


def _clean_text(text: str) -> str:
    """Убирает лишние пробелы и пустые строки, сохраняя абзацы."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]

    cleaned = []
    for line in lines:
        # Не оставляем больше одной пустой строки подряд.
        if line == "" and (not cleaned or cleaned[-1] == ""):
            continue
        cleaned.append(line)

    return "\n".join(cleaned).strip()


def _with_period(text: str) -> str:
    """Добавляет точку в конце, если её нет."""
    if text and text[-1] not in ".!?…:;":
        text += "."
    return text


def _prepare_product(product: str) -> str:
    """Готовит название товара для подстановки в заголовок."""
    product = _clean_text(product)
    if not product:
        return PRODUCT_FALLBACK
    return _capitalize(product[:80])


def _prepare_description(description: str) -> str:
    """Чистит описание и ограничивает его длину (настройка MAX_DESCRIPTION_LENGTH)."""
    text = _clean_text(description)

    if len(text) > MAX_DESCRIPTION_LENGTH:
        text = text[:MAX_DESCRIPTION_LENGTH].rsplit(" ", 1)[0].rstrip(" ,.;:")
        text += "…"

    return _with_period(_capitalize(text))


def _prepare_price(price: str) -> str:
    """Готовит строку с ценой или выгодой. Если поле пустое — строки не будет."""
    price = _clean_text(price).replace("\n", " ")
    if not price:
        return ""
    return f"💰 {_with_period(_capitalize(price))}"


def _emoji(mood: dict, index: int) -> str:
    """Берёт эмодзи по кругу, чтобы не было ошибки при коротком списке."""
    emojis = mood["emoji"]
    return emojis[index % len(emojis)]


def _hashtag_from_product(product: str) -> str:
    """Собирает хэштег из названия товара: «Кожаная куртка» -> «#кожанаякуртка»."""
    if not product or product == PRODUCT_FALLBACK:
        return ""

    words = [word for word in re.findall(r"[^\W_]+", product.lower(), flags=re.UNICODE) if len(word) > 1]
    if not words:
        return ""

    return "#" + "".join(words[:3])[:30]


def _build_hashtags(product: str, mood_key: str) -> str:
    """Собирает хэштеги без повторов и ограничивает их количество."""
    hashtags = []
    candidates = [
        _hashtag_from_product(product),
        *MOODS[mood_key]["hashtags"],
        *BASE_HASHTAGS,
    ]

    for tag in candidates:
        if not tag:
            continue
        if tag.lower() not in {item.lower() for item in hashtags}:
            hashtags.append(tag)
        if len(hashtags) >= HASHTAGS_LIMIT:
            break

    return " ".join(hashtags)


def generate_post(product: str, description: str, price: str, mood_key: str) -> str:
    """Собирает готовый пост из заголовка, текста, пользы, CTA и хэштегов."""
    mood = MOODS[mood_key]

    product = _prepare_product(product)
    description_text = _prepare_description(description)
    price_line = _prepare_price(price)

    # ЗАГОЛОВОК: случайный вариант под выбранное настроение.
    title = random.choice(mood["titles"]).format(
        emoji=_emoji(mood, 0),
        product=product,
    )

    # CTA: призыв к действию под настроение.
    cta = mood["cta"].format(emoji=_emoji(mood, 2))

    # ХЭШТЕГИ: один из названия товара + тематические + общие.
    hashtags = _build_hashtags(product, mood_key)

    # Собираем пост по блокам. Пустая строка "" создаёт отступ между блоками.
    lines = [
        title,
        "",
        f"{_emoji(mood, 1)} {mood['intro']}",  # подводка с эмодзи
        "",
        description_text,                       # основной текст
        "",
        BENEFIT_HEADING,                        # польза товара
    ]
    lines.extend(f"• {benefit}" for benefit in mood["benefits"])

    if price_line:
        lines.extend(["", price_line])

    lines.extend(["", cta])

    if hashtags:
        lines.extend(["", hashtags])

    return "\n".join(lines).strip()


@app.route("/", methods=["GET", "POST"])
def index():
    """Главная страница: показывает форму и, если нужно, готовый пост."""
    form = {
        "product": "",
        "description": "",
        "price": "",
        "mood": "friendly",
    }
    post = ""
    error = ""

    if request.method == "POST":
        form["product"] = request.form.get("product", "").strip()
        form["description"] = request.form.get("description", "").strip()
        form["price"] = request.form.get("price", "").strip()

        mood_key = request.form.get("mood", "friendly")
        if mood_key not in MOODS:
            mood_key = "friendly"
        form["mood"] = mood_key

        # Проверка: без описания товара пост не собираем.
        if not form["description"]:
            error = "Добавьте описание товара"
        else:
            post = generate_post(
                product=form["product"],
                description=form["description"],
                price=form["price"],
                mood_key=mood_key,
            )

    return render_template(
        "index.html",
        moods=MOODS,
        form=form,
        post=post,
        error=error,
    )


def _vk_owner_id() -> str:
    """Превращает ID сообщества в owner_id для VK: 123456789 -> -123456789."""
    group_id = VK_GROUP_ID.lstrip("-")
    return f"-{group_id}" if group_id.isdigit() else ""


def publish_to_vk(text: str, publish_date: int = None):
    """
    Публикует текст на стене сообщества VK.

    Если передан publish_date (Unix-время), VK отложит запись до этой даты.
    Возвращает кортеж: (успех, текст_ошибки, ссылка_на_пост).
    Токен нигде не выводится и не возвращается в браузер.
    """
    owner_id = _vk_owner_id()
    mode = "schedule" if publish_date is not None else "now"

    if not VK_ACCESS_TOKEN or not owner_id:
        logger.warning("wall.post not configured: token=%s owner_id=%s", bool(VK_ACCESS_TOKEN), bool(owner_id))
        return (
            False,
            "Публикация не настроена: заполните VK_ACCESS_TOKEN и VK_GROUP_ID в .env.",
            None,
        )

    logger.info(
        "wall.post start: mode=%s publish_date=%s text_len=%d",
        mode,
        publish_date,
        len(text),
    )

    payload = {
        "owner_id": owner_id,
        "from_group": 1,
        "message": text,
        "access_token": VK_ACCESS_TOKEN,
        "v": VK_API_VERSION,
    }

    # publish_date включает режим отложенной публикации.
    if publish_date is not None:
        payload["publish_date"] = int(publish_date)

    try:
        response = requests.post(VK_API_URL, data=payload, timeout=20)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        logger.warning("wall.post network error: mode=%s error=%s", mode, exc)
        return False, "Не удалось связаться с VK. Проверьте интернет и попробуйте ещё раз.", None
    except ValueError:
        logger.warning("wall.post returned invalid JSON: mode=%s", mode)
        return False, "VK вернул некорректный ответ. Попробуйте ещё раз.", None

    if "error" in data:
        error = data.get("error") or {}
        code = error.get("error_code")
        logger.warning(
            "wall.post rejected: mode=%s code=%s vk_msg=%s",
            mode,
            code,
            (error.get("error_msg") or "")[:300],
        )
        message = VK_ERROR_MESSAGES.get(code)
        if not message:
            vk_message = error.get("error_msg") or "VK отклонил публикацию."
            if code == 100 and "publish_date" in vk_message.lower():
                message = "VK не принял дату публикации. Выберите другое время."
            else:
                message = f"VK: {vk_message}"
        return False, message, None

    post_id = (data.get("response") or {}).get("post_id")
    if not post_id:
        logger.warning("wall.post returned no post_id: mode=%s", mode)
        return False, "VK не вернул номер опубликованного поста.", None

    logger.info(
        "wall.post ok: mode=%s post_id=%s publish_date=%s",
        mode,
        post_id,
        publish_date,
    )

    post_url = f"https://vk.com/wall{owner_id}_{post_id}"
    return True, "", post_url


def _read_post_text(data):
    """Достаёт текст поста из JSON и проверяет его длину."""
    text = (data.get("text") or "").strip()
    if not text:
        return "", "Сначала сформируйте пост."
    if len(text) > 15000:
        return "", "Пост слишком длинный для VK."
    return text, ""


def _post_id_from_url(post_url):
    """Достаёт номер записи из ссылки вида https://vk.com/wall-123456789_12."""
    if not post_url:
        return None
    try:
        return int(post_url.rsplit("_", 1)[-1])
    except (TypeError, ValueError):
        return None


@app.post("/publish")
def publish():
    """
    Принимает готовый текст от кнопки «Опубликовать пост» и отправляет его в VK.
    Принимаем только JSON, чтобы сторонние сайты не могли дернуть публикацию формой.
    """
    data = request.get_json(silent=True) or {}
    text, error = _read_post_text(data)

    if error:
        logger.info("publish rejected: reason=%s", error)
        return jsonify(ok=False, error=error), 400

    success, error, post_url = publish_to_vk(text)
    if not success:
        logger.warning("publish failed: error=%s", error)
        return jsonify(ok=False, error=error), 502

    return jsonify(
        ok=True,
        post_url=post_url,
        post_id=_post_id_from_url(post_url),
    )


@app.post("/schedule")
def schedule():
    """
    Отложенная публикация: принимает текст и Unix-время в JSON.
    VK создаёт запись в «Отложенных записях» сообщества.
    """
    data = request.get_json(silent=True) or {}
    text, error = _read_post_text(data)

    if error:
        logger.info("schedule rejected: reason=%s", error)
        return jsonify(ok=False, error=error), 400

    # int() отсекает пустые значения, строки с буквами и некорректные даты.
    try:
        publish_date = int(data.get("publish_date"))
    except (TypeError, ValueError):
        logger.info("schedule rejected: no valid publish_date")
        return jsonify(ok=False, error="Выберите дату и время публикации."), 400

    # Небольшой запас, чтобы запрос не оказался в прошлом из-за задержки сети.
    now = int(time.time())
    if publish_date <= now + MIN_SCHEDULE_DELAY:
        logger.info(
            "schedule rejected: publish_date=%s now=%s reason=too_soon",
            publish_date,
            now,
        )
        return jsonify(ok=False, error="Дата публикации должна быть минимум на минуту в будущем."), 400

    success, error, post_url = publish_to_vk(text, publish_date=publish_date)
    if not success:
        logger.warning(
            "schedule failed: publish_date=%s error=%s",
            publish_date,
            error,
        )
        return jsonify(ok=False, error=error), 502

    return jsonify(
        ok=True,
        post_url=post_url,
        post_id=_post_id_from_url(post_url),
        publish_date=publish_date,
    )


if __name__ == "__main__":
    # debug=True удобен при разработке: сервер сам перезапускается после правок.
    # Порт 5001 выбран, потому что 5000 часто заняты другими проектами.
    # HOST и PORT читаются из окружения: в Docker-контейнере сервер обязан
    # слушать 0.0.0.0, иначе проброс порта снаружи не работает.
    app.run(
        debug=True,
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", 5001)),
    )
