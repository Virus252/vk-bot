import os

def load_env_file(env_path=".env"):
    """Читает .env файл и добавляет переменные в os.environ"""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if (value.startswith('"') and value.endswith('"')) or \
                   (value.startswith("'") and value.endswith("'")):
                    value = value[1:-1]
                if key not in os.environ:
                    os.environ[key] = value

load_env_file()


VK_TOKEN = os.getenv("VK_TOKEN")
VK_GROUP_ID = int(os.getenv("VK_GROUP_ID", 241749379))


QUOTE_CHAT_ID = int(os.getenv("QUOTE_CHAT_ID", 2000000152))
QUOTE_INTERVAL_SECONDS = int(os.getenv("QUOTE_INTERVAL_SECONDS", 1200))


MAX_NOTES_PER_USER = int(os.getenv("MAX_NOTES_PER_USER", 100))
MAX_GLOBAL_NOTES = int(os.getenv("MAX_GLOBAL_NOTES", 500))
MAX_NOTE_LENGTH = int(os.getenv("MAX_NOTE_LENGTH", 500))
MAX_FWD_MESSAGES = int(os.getenv("MAX_FWD_MESSAGES", 30))
MAX_TEXT_LENGTH = int(os.getenv("MAX_TEXT_LENGTH", 5000))
STATUS_WAIT_TIMEOUT = int(os.getenv("STATUS_WAIT_TIMEOUT", 15))
NOTES_PER_PAGE = int(os.getenv("NOTES_PER_PAGE", 20))


DB_PATH = os.getenv("DB_PATH", "bot_data.db")
BACKUP_INTERVAL_HOURS = int(os.getenv("BACKUP_INTERVAL_HOURS", 24))


RATE_LIMIT_MESSAGES = 5
RATE_LIMIT_PERIOD = 10


VALID_NOTE_CHARS = set("абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
                       "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
                       "abcdefghijklmnopqrstuvwxyz"
                       "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                       "0123456789 .,!?-_:;()[]{}@#$%^&*+=/\"'<>|~`")


BOT_OWNER_ID = int(os.getenv("BOT_OWNER_ID", 0))


ROLE_HIERARCHY = {
    "GuildMaster": 5,
    "Deputy": 4,
    "Cardinal": 3,
    "Captain": 3,
    "Lieutenant": 2,
    "Private": 1
}

ROLE_NAMES_RU = {
    "GuildMaster": "👑 Глава гильдии",
    "Deputy": "⚔️ Зам главы",
    "Cardinal": "📿 Кардинал",
    "Captain": "🛡️ Капитан",
    "Lieutenant": "🎖️ Лейтенант",
    "Private": "🪖 Рядовой"
}

ROLE_NAMES_FROM_RU = {
    "глава": "GuildMaster",
    "глава гильдии": "GuildMaster",
    "зам": "Deputy",
    "зам главы": "Deputy",
    "кардинал": "Cardinal",
    "капитан": "Captain",
    "лейтенант": "Lieutenant",
    "рядовой": "Private",
    "guildmaster": "GuildMaster",
    "deputy": "Deputy",
    "cardinal": "Cardinal",
    "captain": "Captain",
    "lieutenant": "Lieutenant",
    "private": "Private"
}


MUTE_ALLOWED_ROLES = ["GuildMaster", "Deputy", "Cardinal"]
DEFAULT_MUTE_DURATION = int(os.getenv("DEFAULT_MUTE_DURATION", 3600))


EVENT_CHAT_ID = int(os.getenv("EVENT_CHAT_ID", 0))

EVENT_SCHEDULE = {
    "entities": {
        "day": 1,
        "hour": 0,
        "minute": 0,
        "text": """📜 Сбор сущностей.

• Начинается по вторникам в 00:00 по МСК.
• Длится до 23:59 этого же дня (Фаза фарма только 1 день).
• Выпадают из любых мобов с шансом 10%, обмениваются на всякие мелочи в лавке.
• Лавка для обмена сущностей будет доступна 2 дня. Ассортимент немного отличается для разных уровней. Накопленные сущности не переносятся на следующее аналогичное событие."""
    },
    "relics": {
        "day": 3,
        "hour": 0,
        "minute": 0,
        "text": """📜 Сбор реликвий.

• Начинается по четвергам в 00:00 по МСК.
• Длится до 23:59 этого же дня (Фаза фарма только 1 день).
• Выпадают из любых данжей с шансом 50%, обмениваются на всякие мелочи в лавке.
• Лавка для обмена реликвий будет доступна 2 дня. Ассортимент немного отличается для разных уровней. Накопленные реликвии не переносятся на следующее аналогичное событие."""
    },
    "hunt": {
        "day": 5,
        "hour": 10,
        "minute": 0,
        "text": """📜 Охота проходит с субботы, 10:00 по Мск, до воскресенья 23:59 по Мск

Рейтинговая система: Побеждено / Награды
1. Платиновый ранг: 500+ / 5⚡ 3000🔮/1-2 лег. камня
2. Золотой ранг: 250+ / 4⚡ 2000🔮
3. Серебряный ранг: 150+ / 3⚡ 1500🔮
4. Бронзовый ранг: 100+ / 2⚡ 1000🔮
5. Железный ранг: 50+ / 1⚡ 500🔮"""
    },
    "guild_boss": {
        "days": [0, 2, 4],
        "hour": 12,
        "minute": 0,
        "text": """🏰 ГИЛЬДЕЙСКИЙ БОСС АКТИВЕН!

⚔️ Босс уже ждёт ваших ударов!
🕐 Активен до конца дня

💥 КАЖДЫЙ ДОЛЖЕН УДАРИТЬ БОССА! 💥

📋 Что делать:
• Немедленно атаковать босса
• Нанести максимальный урон
• Не пропустить ни одного удара

🏆 Награды получают все, кто участвовал в битве!

⚡ Не оставайтесь в стороне — каждый удар важен!"""
    }
}


TRADE_CHAT_ID = int(os.getenv("TRADE_CHAT_ID", 0))
AUTO_LOT_ENABLED = os.getenv("AUTO_LOT_ENABLED", "true").lower() == "true"