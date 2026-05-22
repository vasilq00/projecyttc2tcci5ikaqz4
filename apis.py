# ============================================================
#  apis.py — всё что касается запросов к внешним сервисам
#
#  Здесь два раздела:
#  1. Fixer.io  — получаем актуальные курсы валют
#  2. Mistral AI — отправляем вопрос и получаем аналитику
#
#  Оба раздела изолированы в отдельные функции — app.py просто
#  импортирует их и вызывает, не зная деталей реализации.
# ============================================================

# requests — сторонняя библиотека для HTTP-запросов
# без неё пришлось бы работать с urllib — гораздо сложнее
import requests

# json нужен для сборки контекста который передаём в Mistral
import json

# datetime — ставим временную метку на каждый снимок курсов
from datetime import datetime

# Импортируем ключи и настройки из нашего config.py
from config import FIXER_API_KEY, MISTRAL_API_KEY, BASE_CURRENCY, SYSTEM_PROMPT


# ============================================================
#  FIXER.IO — загрузка курсов валют
# ============================================================

def fetch_rates():
    """
    Делает GET-запрос к Fixer.io и возвращает снимок курсов.

    Успех: возвращает dict с полями date, timestamp, base, rates
    Ошибка: возвращает dict с полем error — app.py проверит его
    """

    try:
        # requests.get — отправляем HTTP GET запрос
        # params — словарь с query-параметрами, requests сам добавит их к URL:
        # итоговый URL будет: https://data.fixer.io/api/latest?access_key=...&base=EUR
        # timeout=10 — если сервер не отвечает 10 секунд, бросаем исключение
        resp = requests.get(
            "https://data.fixer.io/api/latest",
            params={"access_key": FIXER_API_KEY, "base": BASE_CURRENCY},
            timeout=10
        )

        # raise_for_status() — если HTTP-статус >= 400 (ошибка сервера),
        # автоматически бросает исключение. Без этого пришлось бы проверять вручную.
        resp.raise_for_status()

        # Разбираем JSON-ответ в Python dict
        data = resp.json()

        # Fixer возвращает {"success": false, "error": {...}} при проблемах с ключом
        # Проверяем это отдельно, потому что HTTP-статус при этом всё равно 200
        if not data.get("success"):
            error = data.get("error", {})
            raise Exception(error.get("info", "Неизвестная ошибка Fixer"))

        # Формируем чистый снимок — берём только то что нам нужно
        # data["rates"] — это словарь вида {"USD": 1.087, "GBP": 0.856, ...}
        return {
            "date":      data["date"],                    # дата курсов, например "2026-05-14"
            "timestamp": datetime.now().isoformat(),      # точное время нашего запроса
            "base":      data["base"],                    # базовая валюта (EUR)
            "rates":     data["rates"]                    # словарь всех курсов
        }

    except Exception as e:
        # Ловим любую ошибку — сеть упала, ключ неверный, таймаут и т.д.
        # Возвращаем dict с ключом "error" — app.py это проверит и вернёт 500
        return {"error": str(e)}


# ============================================================
#  MISTRAL AI — аналитика по валюте
# ============================================================

def ask_mistral(question, currency, snapshot, change_pct):
    """
    Отправляет вопрос пользователя в Mistral AI вместе с данными о валюте.

    Аргументы:
      question   — вопрос от пользователя ("почему падает USD?")
      currency   — код валюты ("USD")
      snapshot   — снимок курсов который уже есть у фронтенда
      change_pct — недельное изменение в % из нашей БД

    Возвращает: строку с ответом AI, или строку с ошибкой
    """

    # Достаём конкретный курс из снимка
    rate = snapshot["rates"].get(currency)

    # Форматируем: если курс есть — 4 знака после запятой, иначе "н/д"
    rate_str = f"{rate:.4f}" if rate else "н/д"

    # Собираем текстовый контекст для AI — это то что он "знает" о валюте
    # Без этого AI мог бы галлюцинировать цифры из своих тренировочных данных
    # :+.2f — форматирование с обязательным знаком: +0.31% или -1.20%
    context = (
        f"=== ДАННЫЕ ===\n"
        f"Валюта: {currency}\n"
        f"Текущий курс: 1 {snapshot['base']} = {rate_str} {currency}\n"
        f"Дата: {snapshot['date']}\n"
        f"Изменение за неделю: {change_pct:+.2f}%\n"
        f"==============\n\n"
        f"ВОПРОС: {question}"
    )

    try:
        # POST-запрос к Mistral — отличие от GET в том, что мы отправляем тело запроса
        resp = requests.post(
            "https://api.mistral.ai/v1/chat/completions",

            # headers — заголовки HTTP запроса
            # Authorization: Bearer — стандартный способ передачи API-ключа
            # Content-Type: application/json — говорим серверу что шлём JSON
            headers={
                "Authorization": f"Bearer {MISTRAL_API_KEY}",
                "Content-Type": "application/json"
            },

            # json= — requests сам сериализует dict в JSON и поставит правильный Content-Type
            json={
                "model": "mistral-large-latest",  # самая умная модель Mistral

                # temperature — "креативность" модели:
                # 0.0 = строго и точно, 1.0 = творчески и разнообразно
                # 0.4 — хороший баланс для аналитических ответов
                "temperature": 0.4,

                # max_tokens — максимальная длина ответа в токенах (~500 слов)
                "max_tokens": 500,

                # messages — история диалога в формате OpenAI Chat
                # "system" — это инструкция-личность, кем должен быть AI
                # "user"   — это наш вопрос с данными
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": context}
                ]
            },

            timeout=30  # AI может думать долго — даём 30 секунд
        )

        resp.raise_for_status()

        # Ответ приходит в виде:
        # {"choices": [{"message": {"content": "текст ответа"}}]}
        # Вытаскиваем текст через цепочку ключей
        return resp.json()["choices"][0]["message"]["content"]

    except Exception as e:
        # Не падаем — возвращаем строку с ошибкой, фронтенд её покажет
        return f"Ошибка Mistral: {e}"
