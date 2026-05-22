# ForexAI — Запуск

## Структура
```
forexai/
├── config.py          ← ключи API и пользователи
├── app.py             ← Flask сервер
├── apis.py            ← Fixer.io + Mistral AI
├── database.py        ← хранение данных (data/*.json)
├── templates/
│   ├── login.html
│   └── dashboard.html
└── data/              ← создаётся автоматически
```

## Установка
```bash
pip install flask requests
```

## Ключи (config.py)
- **Fixer.io** → https://fixer.io (бесплатно, 100 запросов/месяц)
- **Mistral AI** → https://console.mistral.ai → API Keys

## Запуск
```bash
python app.py
```
Открыть: **http://localhost:5000**

Логин по умолчанию: `admin` / `admin123`  
Добавить пользователей → словарь `USERS` в `config.py`

## Что умеет
- Загрузка курсов от Fixer.io (таблица с двумя колонками курсов)
- Топ-10 валют по изменению за неделю
- AI-анализ через Mistral (выбери валюту → задай вопрос)
- История запросов
- Экспорт данных в JSON по кнопке (не автоматически)
- Данные хранятся в `data/{username}.json`
