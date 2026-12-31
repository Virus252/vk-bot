import re
from typing import Dict, List
from database import db


def parse_price(price_str: str) -> int:
    """Парсинг цены только в ядрах: '700к', '80к ядер', '80к 🔮' -> 80000"""
    price_str = price_str.strip().lower()
    num_match = re.search(r'(\d+)\s*(к)?', price_str)
    if not num_match:
        return 0
    num = int(num_match.group(1))
    if num_match.group(2):
        num *= 1000
    return num


def parse_items_from_text(text: str) -> List[Dict]:
    """
    Парсинг списка товаров из сообщения (улучшенный парсер).
    Поддерживает оба формата:
    - С дефисом: "Меч +15 [💙1508] - 700к"
    - Без дефиса: "Меч +15 [💙1508] 700к"
    """
    items = []
    lines = text.strip().split('\n')

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Убираем номер в начале (если есть)
        line = re.sub(r'^\d+\.\s*', '', line)

        # === ВАРИАНТ 1: Цена после дефиса (старый формат) ===
        price_match = re.search(
            r'(?:-|—|–)\s*(\d+(?:[.,]\d+)?[кk]?(?:к)?)\s*(?:🔮|ядер)?\s*$',
            line, re.IGNORECASE
        )

        if not price_match:
            # === ВАРИАНТ 2: Цена без дефиса (новый формат) ===
            price_match = re.search(
                r'\s+(\d+(?:[.,]\d+)?[кk]?(?:к)?)\s*(?:🔮|ядер)?\s*$',
                line, re.IGNORECASE
            )

        if not price_match:
            continue

        price_str = price_match.group(1).strip()
        price = parse_price(price_str)

        if price <= 0:
            continue

        # Убираем цену из строки
        item_part = line[:price_match.start()].strip()

        # Убираем разделитель (дефис/тире), если он остался
        item_part = re.sub(r'\s*(?:-|—|–)\s*$', '', item_part).strip()

        if not item_part:
            continue

        # Извлекаем статы в квадратных скобках
        stats_match = re.search(r'(\[.*?\])', item_part)
        stats = stats_match.group(1) if stats_match else ""

        # Убираем статы из строки
        if stats_match:
            item_part = item_part[:stats_match.start()].strip()

        # Извлекаем уровень улучшения (+15)
        level_match = re.search(r'(\+\d+)', item_part)
        level = level_match.group(1) if level_match else ""

        # Убираем уровень из строки
        if level_match:
            item_part = item_part[:level_match.start()].strip()

        # Оставшееся — название предмета
        name = item_part.strip()

        if name and price > 0:
            items.append({
                "item_name": name,
                "item_level": level,
                "item_stats": stats,
                "price": price
            })

    return items


def format_lot_display(lot: Dict) -> str:
    """Красивый вывод лота (всегда в ядрах 🔮)"""
    parts = [f"📦 {lot['item_name']}"]
    if lot.get('item_level'):
        parts.append(lot['item_level'])
    if lot.get('item_stats'):
        parts.append(lot['item_stats'])
    price_str = f"{lot['price'] // 1000}к 🔮" if lot['price'] >= 1000 else f"{lot['price']} 🔮"
    parts.append(f"- {price_str}")
    return " ".join(parts)


async def get_user_rating_display(vk, user_id: int) -> str:
    """Красивое отображение рейтинга пользователя"""
    rating_data = await db.get_user_rating(user_id)

    try:
        user_info = vk.users.get(user_ids=user_id, fields=['screen_name'])[0]
        screen = user_info.get('screen_name')
        name = f"@{screen}" if screen else f"{user_info['first_name']} {user_info['last_name']}".strip()
    except Exception:
        name = f"ID: {user_id}"

    stars = "⭐" * int(rating_data['rating'])
    half_star = "✨" if rating_data['rating'] % 1 >= 0.5 else ""

    return (
        f"👤 {name}\n"
        f"📊 Всего сделок: {rating_data['total_deals']}\n"
        f"✅ Успешных: {rating_data['successful_deals']}\n"
        f"❌ Неудачных: {rating_data['failed_deals']}\n"
        f"🏆 Рейтинг: {rating_data['rating']:.1f}/5.0 {stars}{half_star}"
    )


def parse_transfer_message(text: str) -> str:
    """
    Парсинг сообщения о передаче предмета.
    Возвращает имя получателя или None.
    """
    if 'Вы успешно передали' not in text and 'успешно передал' not in text:
        return None

    patterns = [
        r'пользователю\s+([А-ЯЁа-яёA-Za-z\s]+?)(?:\s*:|\s*\n)',
        r'пользователю\s+(@[a-zA-Z0-9_.]+)',
        r'передали\s+([А-ЯЁа-яёA-Za-z\s]+?)(?:\s*:|\s*\n)',
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = match.group(1).strip()
            name = ' '.join(name.split())
            if name:
                return name

    return None


def extract_transferred_items(text: str) -> List[str]:
    """Извлекает список переданных предметов"""
    items = []
    item_pattern = re.compile(r'^-\s+(.+)$', re.MULTILINE)

    for match in item_pattern.finditer(text):
        item_text = match.group(1).strip()
        if item_text and not item_text.startswith('🔮'):
            items.append(item_text)

    return items[:10]


def parse_payment_message(text: str) -> dict:
    """
    Парсинг сообщения о передаче ядер.
    Возвращает dict с именем получателя и количеством ядер.
    """
    if 'Вы успешно передали' not in text:
        return None

    amount_match = re.search(r'передали\s+([\d.,]+к?)\s*ядер', text, re.IGNORECASE)
    if not amount_match:
        return None

    amount_str = amount_match.group(1).strip().lower().replace(',', '.')

    try:
        if 'кк' in amount_str:
            amount = int(float(amount_str.replace('кк', '')) * 1000000)
        elif 'к' in amount_str:
            amount = int(float(amount_str.replace('к', '')) * 1000)
        else:
            amount = int(float(amount_str))
    except ValueError:
        return None

    if amount <= 0:
        return None

    patterns = [
        r'(?:игроку|пользователю)\s+([А-ЯЁа-яёA-Za-z\s]+?)(?:\.|\n|$)',
    ]

    recipient_name = None
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = match.group(1).strip()
            name = ' '.join(name.split())
            if name:
                recipient_name = name
                break

    if not recipient_name:
        return None

    return {
        "amount": amount,
        "recipient": recipient_name
    }


def parse_quick_deal_args(args: str) -> Dict:
    """
    Парсинг аргументов быстрой сделки.
    Формат: "@ник предмет цена" или "123456 предмет цена"
    """
    if not args:
        return None

    parts = args.split(maxsplit=1)
    if len(parts) < 2:
        return None

    target = parts[0].strip()
    rest = parts[1].strip()

    price_match = re.search(
        r'\s+(\d+(?:[.,]\d+)?[кk]?(?:к)?)\s*(?:🔮|ядер)?\s*$',
        rest, re.IGNORECASE
    )
    if not price_match:
        return None

    price_str = price_match.group(1).strip()
    price = parse_price(price_str)

    if price <= 0:
        return None

    item_full = rest[:price_match.start()].strip()

    if not item_full:
        return None

    stats_match = re.search(r'(\[.*?\])', item_full)
    stats = stats_match.group(1) if stats_match else ""

    level_match = re.search(r'(\+\d+)', item_full)
    level = level_match.group(1) if level_match else ""

    name = item_full
    if stats_match:
        name = name[:stats_match.start()].strip()
    if level_match and level_match.start() < (stats_match.start() if stats_match else len(name)):
        name = name[:level_match.start()].strip()

    name = name.strip()
    if not name:
        return None

    return {
        "target": target,
        "item_full": item_full,
        "item_name": name,
        "item_level": level,
        "item_stats": stats,
        "price": price,
        "price_str": price_str
    }


def is_sale_message(text: str) -> Dict:
    """
    Определяет, является ли сообщение предложением о продаже.
    Возвращает dict с данными лота или None.
    Поддерживает оба формата: с дефисом и без.
    """
    text = text.strip()
    if not text or len(text) < 5:
        return None

    # Эмодзи предметов
    ITEM_EMOJIS = {'🥼', '👞', '🤲', '🎩', '🧤', '👖', '🧥', '🥾', '⚙️', '💠',
                   '🔮', '🟡', '🔴', '⚫', '🗡', '🏹', '🛡', '🪄', '💍', '📿',
                   '🧿', '🎭', '🎪', '🎯', '🔱', '⚔️', '👑', '💎', '🔷', '🔶'}

    has_item_emoji = any(emoji in text for emoji in ITEM_EMOJIS)
    has_level = bool(re.search(r'\+\d+', text))
    has_price = bool(re.search(r'\d+к?\s*(?:🔮|ядер)?', text, re.IGNORECASE))

    # Для автолота нужны как минимум 2 из 3 критериев
    indicators = sum([has_item_emoji, has_level, has_price])
    if indicators < 2:
        return None

    # Пробуем распарсить как обычный лот (с дефисом или без)
    items = parse_items_from_text(text)
    if items:
        return items[0]

    # Упрощённый парсер для одиночных сообщений
    match = re.search(
        r'^(.+?)'
        r'(?:\s+(\+\d+))?'
        r'(?:\s*(\[.*?\]))?'
        r'\s*(?:-|—|–)?\s*'
        r'(\d+(?:[.,]\d+)?[кk]?(?:к)?)\s*(?:🔮|ядер)?\s*$',
        text, re.IGNORECASE
    )

    if match:
        name = match.group(1).strip()
        level = match.group(2) or ""
        stats = match.group(3) or ""
        price_str = match.group(4).strip()
        price = parse_price(price_str)

        if name and price > 0:
            return {
                "item_name": name,
                "item_level": level,
                "item_stats": stats,
                "price": price
            }

    return None