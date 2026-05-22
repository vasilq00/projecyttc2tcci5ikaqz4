# ============================================================
#  app.py — главный файл сервера, запускается командой:
#  python app.py
#
#  Здесь живёт вся логика маршрутов (routes) — то есть
#  что происходит когда браузер заходит на тот или иной URL.
#
#  Маршруты которые есть в этом файле:
#    /              → редирект: вошёл? → дашборд, нет? → логин
#    /login         → страница входа (GET показывает, POST проверяет)
#    /logout        → очищаем сессию и уходим на логин
#    /dashboard     → главная страница после входа
#    /api/rates     → загрузить курсы валют (вызывается Ajax'ом)
#    /api/ask       → отправить вопрос AI (вызывается Ajax'ом)
#    /api/export    → скачать свои данные в JSON
# ============================================================


# Flask — сам веб-фреймворк
# render_template — рендерит HTML из папки templates/
# redirect        — перенаправляет браузер на другой URL
# url_for         — генерирует URL по имени функции (не хардкодим строки)
# request         — данные входящего запроса (форма, JSON, метод)
# session         — хранилище между запросами, живёт в зашифрованной куке
# jsonify         — превращает Python dict в JSON-ответ
# send_file       — отправляет файл на скачивание
from flask import (
    Flask, render_template, redirect, url_for,
    request, session, jsonify, send_file
)

# json — стандартная библиотека для работы с JSON
# io   — для создания файла в памяти (без записи на диск)
import json, io

# wraps нужен для декоратора — сохраняет имя оборачиваемой функции
from functools import wraps

# datetime — чтобы штамповать время экспорта
from datetime import datetime

# Наши собственные модули
from config   import SECRET_KEY, USERS, BASE_CURRENCY  # ключи и настройки
from database import save_rates, save_query, get_queries, weekly_change, load  # работа с файлами
from apis     import fetch_rates, ask_mistral  # запросы к внешним API


# Создаём Flask-приложение. __name__ говорит Flask где искать шаблоны и статику
app = Flask(__name__)

# Секретный ключ нужен Flask чтобы подписывать сессионные куки
# Без него session работать не будет
app.secret_key = SECRET_KEY


# ── Словарь с метаданными валют ───────────────────────────────
# Ключ — код валюты (ISO 4217), значение — (название, флаг)
# Используется при формировании таблицы курсов
CURRENCY_META = {
    "USD": ("Доллар США",        "🇺🇸"),
    "GBP": ("Фунт стерлингов",   "🇬🇧"),
    "JPY": ("Японская иена",     "🇯🇵"),
    "CHF": ("Швейцарский франк", "🇨🇭"),
    "CNY": ("Китайский юань",    "🇨🇳"),
    "RUB": ("Российский рубль",  "🇷🇺"),
    "AUD": ("Австр. доллар",     "🇦🇺"),
    "CAD": ("Канадский доллар",  "🇨🇦"),
    "KRW": ("Южнокор. вона",     "🇰🇷"),
    "INR": ("Индийская рупия",   "🇮🇳"),
    "BRL": ("Бразильский реал",  "🇧🇷"),
    "MXN": ("Мексиканское песо", "🇲🇽"),
    "SEK": ("Шведская крона",    "🇸🇪"),
    "NOK": ("Норвежская крона",  "🇳🇴"),
    "PLN": ("Польский злотый",   "🇵🇱"),
    "TRY": ("Турецкая лира",     "🇹🇷"),
    "ZAR": ("Южноафр. рэнд",    "🇿🇦"),
    "SGD": ("Сингап. доллар",    "🇸🇬"),
    "HKD": ("Гонконг. доллар",   "🇭🇰"),
    "NZD": ("Новозел. доллар",   "🇳🇿"),
    "DKK": ("Датская крона",     "🇩🇰"),
    "CZK": ("Чешская крона",     "🇨🇿"),
    "HUF": ("Венгерский форинт", "🇭🇺"),
    "AED": ("Дирхам ОАЭ",        "🇦🇪"),
    "THB": ("Тайский бат",       "🇹🇭"),
}


# ── Декоратор login_required ──────────────────────────────────
# Декоратор — это функция которая "оборачивает" другую функцию.
# Ставим @login_required перед маршрутом — и он автоматически
# проверяет что пользователь вошёл, прежде чем выполнить код маршрута.
# Если не вошёл — редиректит на /login.
def login_required(f):
    @wraps(f)  # сохраняем имя оригинальной функции — Flask это требует
    def wrapper(*args, **kwargs):
        if "username" not in session:       # нет имени в сессии — не вошёл
            return redirect(url_for("login"))
        return f(*args, **kwargs)           # всё ок — выполняем оригинальный маршрут
    return wrapper


# ============================================================
#  МАРШРУТЫ
# ============================================================

# Корень сайта — просто определяем куда идти дальше
@app.route("/")
def index():
    if "username" in session:               # если уже залогинен — сразу на дашборд
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))       # иначе на страницу входа


# Страница входа
# methods=["GET", "POST"] — маршрут обрабатывает оба метода:
#   GET  — просто показываем форму
#   POST — пришли данные формы, проверяем логин/пароль
@app.route("/login", methods=["GET", "POST"])
def login():
    error = None

    if request.method == "POST":
        # Берём данные из формы. .strip() убирает лишние пробелы
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # Сверяем с нашим словарём USERS из config.py
        if USERS.get(username) == password:
            session["username"] = username          # записываем в сессию — теперь "вошёл"
            return redirect(url_for("dashboard"))   # и сразу на дашборд
        else:
            error = "Неверный логин или пароль"     # передадим ошибку в шаблон

    # render_template берёт login.html из папки templates/ и рендерит его
    # error=error — передаём переменную в шаблон (там она доступна как {{ error }})
    return render_template("login.html", error=error)


# Выход из аккаунта — просто очищаем всю сессию и обратно на логин
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# Главная страница — требует входа (@login_required проверит за нас)
@app.route("/dashboard")
@login_required
def dashboard():
    username = session["username"]

    # Подгружаем последние 8 запросов к AI чтобы показать в истории
    queries = get_queries(username, limit=8)

    # Передаём в шаблон: имя пользователя, базовую валюту и историю
    return render_template("dashboard.html",
        username=username,
        base=BASE_CURRENCY,
        queries=queries
    )


# ── /api/rates — загрузить курсы ─────────────────────────────
# Этот маршрут вызывается не браузером напрямую, а JavaScript'ом
# на странице (Ajax). Возвращает JSON, а не HTML.
@app.route("/api/rates", methods=["POST"])
@login_required
def api_rates():
    username = session["username"]

    # Идём в Fixer.io за свежими курсами (функция из apis.py)
    snapshot = fetch_rates()

    # Если fetch_rates вернул ошибку — передаём её фронтенду
    if "error" in snapshot:
        return jsonify({"success": False, "error": snapshot["error"]}), 500

    # Сохраняем снимок в файл пользователя (нужно для расчёта недельного изменения)
    save_rates(username, snapshot)

    # Формируем список строк для таблицы
    # Берём только те валюты, которые есть в нашем словаре CURRENCY_META
    rows = []
    for code, (name, flag) in CURRENCY_META.items():
        rate = snapshot["rates"].get(code)
        if not rate:
            continue  # Fixer иногда не возвращает некоторые валюты — пропускаем

        # Считаем % изменения курса за последнюю неделю из сохранённой истории
        change = weekly_change(username, code)

        rows.append({
            "code":   code,
            "name":   name,
            "flag":   flag,
            "rate":   round(rate, 4),  # округляем до 4 знаков — достаточно для отображения
            "change": change
        })

    # Топ-10 самых волатильных валют за неделю
    # sorted + lambda: сортируем по модулю изменения (abs), от большего к меньшему
    top = sorted(rows, key=lambda x: abs(x["change"]), reverse=True)[:10]

    # Отдаём фронтенду всё что ему нужно для рендера таблицы и топа
    return jsonify({
        "success": True,
        "date":    snapshot["date"],   # дата курсов от Fixer
        "base":    snapshot["base"],   # базовая валюта (EUR)
        "rows":    rows,               # все строки таблицы
        "top":     top                 # топ-10 для правой колонки
    })


# ── /api/ask — запрос к AI ────────────────────────────────────
# JavaScript отправляет сюда POST с JSON-телом:
# { "question": "...", "currency": "USD", "snapshot": {...} }
@app.route("/api/ask", methods=["POST"])
@login_required
def api_ask():
    username = session["username"]

    # Читаем JSON из тела запроса
    body = request.get_json()

    question = body.get("question", "").strip()
    currency = body.get("currency", "").upper().strip()
    snapshot = body.get("snapshot", {})  # снимок курсов, который уже есть у фронтенда

    # Базовая валидация — всё должно быть заполнено
    if not question or not currency or not snapshot:
        return jsonify({"success": False, "error": "Заполните все поля"}), 400

    # Недельное изменение нужно добавить в контекст для AI
    change = weekly_change(username, currency)

    # Отправляем запрос к Mistral (функция из apis.py)
    answer = ask_mistral(question, currency, snapshot, change)

    # Сохраняем вопрос и ответ в историю пользователя
    save_query(username, currency, question, answer)

    return jsonify({"success": True, "answer": answer})


# ── /api/export — скачать свои данные ────────────────────────
@app.route("/api/export")
@login_required
def api_export():
    username = session["username"]

    # Загружаем все данные пользователя из его JSON-файла
    data = load(username)
    data["exported_at"] = datetime.now().isoformat()  # добавляем метку времени экспорта

    # Сериализуем dict в JSON-строку, кодируем в байты
    # ensure_ascii=False — кириллица сохраняется как есть, не как \u0446
    # indent=2 — красивые отступы, файл читаем руками
    json_bytes = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")

    # io.BytesIO — файл в памяти, не пишем ничего на диск
    buf = io.BytesIO(json_bytes)
    buf.seek(0)  # перематываем курсор в начало — иначе Flask отдаст пустой файл

    # Имя файла: forexai_admin_20260514.json
    filename = f"forexai_{username}_{datetime.now().strftime('%Y%m%d')}.json"

    # send_file отдаёт браузеру файл на скачивание
    return send_file(buf, as_attachment=True,
                     download_name=filename, mimetype="application/json")


# Точка входа — этот блок выполняется только при прямом запуске файла
# debug=True: сервер перезапускается при изменении кода + показывает ошибки в браузере
if __name__ == "__main__":
    app.run(debug=True, port=5000)
