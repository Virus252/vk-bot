import re
from typing import Dict, List, Optional, Union
from config import MAX_FWD_MESSAGES


# ============================================================================
# УТИЛИТЫ ПАРСИНГА
# ============================================================================

def parse_number(raw: str) -> float:
    """
    Превращает строку вида '38.46кк', '52995', '718/130' в число.
    Поддерживает суффиксы: к (тыс), кк (млн), м/млн (млн), млрд
    Для дробных значений (718/130) возвращает левую часть.
    """
    if not raw:
        return 0.0
    
    raw = raw.strip().replace(',', '.').replace(' ', '')
    
    # Разделитель дроби - берем только текущее значение
    if '/' in raw:
        raw = raw.split('/')[0]
    
    # Суффиксы в порядке убывания (кк ДО к!)
    multipliers = [
        ('млрд', 1_000_000_000),
        ('кк',   1_000_000),
        ('млн',  1_000_000),
        ('м',    1_000_000),
        ('к',    1_000),
        ('тыс',  1_000),
    ]
    
    for suffix, mult in multipliers:
        if raw.lower().endswith(suffix):
            num_str = raw[:-len(suffix)]
            try:
                return float(num_str) * mult
            except ValueError:
                return 0.0
    
    try:
        return float(raw)
    except ValueError:
        return 0.0


def find_value_after(text: str, marker: str) -> Optional[str]:
    """
    Находит значение после маркера-слова.
    Пример: find_value_after("🔮 Ядра: 52995", "Ядра") -> "52995"
    Игнорирует эмодзи и пробелы вокруг.
    """
    # Паттерн: маркер, затем двоеточие/пробел/|, затем значение
    pattern = re.escape(marker) + r'\s*[:|]?\s*([0-9]+[.,]?[0-9]*(?:/[0-9]+[.,]?[0-9]*)?(?:кк?|млн?|тыс|млрд)?)'
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1) if match else None


def find_range_after(text: str, marker: str) -> Optional[tuple]:
    """
    Находит диапазон значений после маркера.
    Пример: find_range_after("🗡 Ф.урон: 44-45", "урон") -> (44, 45)
    """
    pattern = re.escape(marker) + r'.*?(\d+)\s*[-–—]\s*(\d+)'
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        return (int(match.group(1)), int(match.group(2)))
    return None


# ============================================================================
# ПАРСЕР ПРОФИЛЯ ПЕРСОНАЖА
# ============================================================================

def parse_profile_text(text: str) -> Dict:
    """
    Парсит статус персонажа из текстового сообщения.
    Устойчив к изменениям формата - ищет данные по ключевым словам.
    """
    profile = {
        # Базовые характеристики
        "level": 0,
        "exp_current": 0.0,
        "exp_max": 0.0,
        
        # Ресурсы жизни
        "hp": 0,
        "mana": 0,
        "stamina": 0,
        
        # Атрибуты
        "strength": 0,
        "intelligence": 0,
        "agility": 0,
        "luck": 0,
        "speed": 0,
        
        # Крит и урон
        "crit": 0.0,
        "crit_dmg": 0.0,
        "chance": 0.0,
        "crit_chance": 0.0,
        "min_dmg": 0,
        "max_dmg": 0,
        "phys_dmg": 0,
        "min_spec": 0,
        "max_spec": 0,
        "mag_dmg": 0,
        
        # Ресурсы
        "cores": 0,
        "rnd": 0,
        "research_points": 0,
        "research_max": 0,
        "upgrades": 0,
        
        # Прочее
        "race": "",
        "phys_def": 0,
        "magic_def": 0,
        "deaths": 0,
        "kills": 0,
        "cores_embodied": 0,
        "oi_spent": 0,
        "fisher_level": 0,
        "fish_caught": 0,
    }
    
    # === БАЗОВЫЕ ХАРАКТЕРИСТИКИ ===
    
    # Уровень
    if (v := find_value_after(text, "Уровень")) is not None:
        profile["level"] = int(parse_number(v))
    
    # Опыт: 38.46кк/83.89кк
    exp_match = re.search(r'Опыт[:\s]*([\d.]+кк?)/([\d.]+кк?)', text, re.IGNORECASE)
    if exp_match:
        profile["exp_current"] = parse_number(exp_match.group(1))
        profile["exp_max"] = parse_number(exp_match.group(2))
    
    # === РЕСУРСЫ ЖИЗНИ ===
    
    # ХП: 10338/10338
    if (v := find_value_after(text, "ХП")) is not None and '/' in v:
        cur, mx = v.split('/')
        profile["hp"] = int(parse_number(mx))  # Берем максимум
    
    # МП: 2053/2053
    if (v := find_value_after(text, "МП")) is not None and '/' in v:
        cur, mx = v.split('/')
        profile["mana"] = int(parse_number(mx))
    
    # СТ: 332/332
    if (v := find_value_after(text, "СТ")) is not None and '/' in v:
        cur, mx = v.split('/')
        profile["stamina"] = int(parse_number(mx))
    
    # === АТРИБУТЫ ===
    
    if (v := find_value_after(text, "Сила")) is not None:
        profile["strength"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Инт")) is not None:
        profile["intelligence"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Лов")) is not None:
        profile["agility"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Удача")) is not None:
        profile["luck"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Скор")) is not None:
        profile["speed"] = int(parse_number(v))
    
    # === КРИТ И УРОН ===
    
    # Крит: 1000.0%
    if (v := find_value_after(text, "Крит")) is not None:
        profile["crit"] = parse_number(v)
        profile["crit_dmg"] = profile["crit"]
    
    # Шанс: 100.00%
    if (v := find_value_after(text, "Шанс")) is not None:
        profile["chance"] = parse_number(v)
        profile["crit_chance"] = profile["chance"]
    
    # Физический урон: 44-45
    phys_range = find_range_after(text, "Ф.урон")
    if not phys_range:
        phys_range = find_range_after(text, "Физ")
    if phys_range:
        profile["min_dmg"] = min(phys_range)
        profile["max_dmg"] = max(phys_range)
        profile["phys_dmg"] = profile["max_dmg"]
    
    # Магический урон: 14899-14900
    mag_range = find_range_after(text, "М. урон")
    if not mag_range:
        mag_range = find_range_after(text, "М.урон")
    if not mag_range:
        mag_range = find_range_after(text, "Маг")
    if mag_range:
        profile["min_spec"] = min(mag_range)
        profile["max_spec"] = max(mag_range)
        profile["mag_dmg"] = profile["max_spec"]
    
    # === РЕСУРСЫ ===
    
    # 🔮 Ядра: 52995
    if (v := find_value_after(text, "Ядра")) is not None:
        profile["cores"] = int(parse_number(v))
    
    # 🪙 RND: 2
    if (v := find_value_after(text, "RND")) is not None:
        profile["rnd"] = int(parse_number(v))
    
    # 🔎 Очки исследований: 718/130
    research_match = re.search(r'Очки исследований[:\s]*(\d+)/(\d+)', text, re.IGNORECASE)
    if research_match:
        profile["research_points"] = int(research_match.group(1))
        profile["research_max"] = int(research_match.group(2))
    
    # ⚡ Очки улучшений: 9
    if (v := find_value_after(text, "Очки улучшений")) is not None:
        profile["upgrades"] = int(parse_number(v))
    
    # === ПРОЧЕЕ ===
    
    # Раса
    race_match = re.search(r'🔹\s*([А-ЯЁа-яёA-Za-z]+)\s*\|', text)
    if race_match:
        profile["race"] = race_match.group(1).strip()
    
    # Защита
    if (v := find_value_after(text, "Физ. защита")) is not None:
        profile["phys_def"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Маг. защита")) is not None:
        profile["magic_def"] = int(parse_number(v))
    
    # Статистика
    if (v := find_value_after(text, "Смерти")) is not None:
        profile["deaths"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Убийства")) is not None:
        profile["kills"] = int(parse_number(v))
    
    if (v := find_value_after(text, "Воплощено ядер")) is not None:
        profile["cores_embodied"] = int(parse_number(v))
    
    if (v := find_value_after(text, "потраченных ОИ")) is not None:
        profile["oi_spent"] = int(parse_number(v))
    
    # Рыбалка
    if (v := find_value_after(text, "Уровень рыбака")) is not None:
        profile["fisher_level"] = int(parse_number(v))
    
    if (v := find_value_after(text, "поймано рыб")) is not None:
        profile["fish_caught"] = int(parse_number(v))
    
    return profile


# ============================================================================
# ПАРСЕР СООБЩЕНИЙ БАШНИ
# ============================================================================

def parse_tower_messages(fwd: List[Dict]) -> Dict:
    """
    Парсит сообщения о прохождении башни/подземелья.
    Извлекает статистику лута, изменения характеристик и лимиты.
    """
    stats = {
        "stone": 0,
        "sharpening_stone": 0,
        "wood": 0,
        "strength": 0,
        "agility": 0,
        "intelligence": 0,
        "cores_left": 0,
        "inventory_slots": 0,
        "gold_items": 0,
        "red_items": 0,
        "black_items": 0,
        "gear_items": 0,
        "diamond_items": 0,
        "messages_count": len(fwd),
        "limits": {},
        "op_points": 0,
        "cores_opened": 0,
    }
    
    # Ограничиваем количество сообщений
    limited_fwd = fwd[:MAX_FWD_MESSAGES]
    txt = "\n".join(m.get('text', '') for m in limited_fwd)
    
    if not txt:
        return stats
    
    lines = txt.split('\n')
    
    # === ЛУТ ПРЕДМЕТОВ ===
    for line in lines:
        if 'Вам выпало:' in line:
            count_match = re.search(r'\(х(\d+)\)', line)
            c = int(count_match.group(1)) if count_match else 1
            
            if '🟡' in line:
                stats["gold_items"] += c
            elif '🔴' in line:
                stats["red_items"] += c
            elif '⚫' in line:
                stats["black_items"] += c
            elif '⚙' in line:
                stats["gear_items"] += c
            elif '💠' in line:
                stats["diamond_items"] += c
    
    # === КАМНИ ЗАТОЧКИ ===
    sharpening_matches = re.findall(r'[Кк]амень заточки\s*\(х(\d+)\)', txt)
    if sharpening_matches:
        stats["sharpening_stone"] = sum(int(x) for x in sharpening_matches)
    
    # === ОБЫЧНЫЕ КАМНИ ===
    stone_simple = re.findall(r'(?<!заточки )[Кк]амень\s*[xхX](\d+)', txt)
    stone_emoji = re.findall(r'🧱.*?[xх\(]\s*(\d+)', txt)
    stats["stone"] = sum(int(x) for x in stone_simple) + sum(int(x) for x in stone_emoji)
    
    # === ДРЕВЕСИНА ===
    wood_paren = re.findall(r'[Дд]ревесина\s*\(х(\d+)\)', txt)
    wood_simple = re.findall(r'[Дд]ревесина\s*[xхX](\d+)', txt)
    wood_emoji = re.findall(r'🪵.*?[xх\(]\s*(\d+)', txt)
    stats["wood"] = (sum(int(x) for x in wood_paren) +
                     sum(int(x) for x in wood_simple) +
                     sum(int(x) for x in wood_emoji))
    
    # === ИЗМЕНЕНИЯ ХАРАКТЕРИСТИК ===
    char_map = {
        "strength": ["💪", "Сила"],
        "agility": ["🌀", "Ловкость"],
        "intelligence": ["🎓", "Интеллект"]
    }
    
    for stat_key, identifiers in char_map.items():
        emoji, name_ru = identifiers
        for line in lines:
            if emoji in line or name_ru in line:
                val_match = re.search(r'на\s+(\d+)', line)
                count_match = re.search(r'\(х(\d+)\)', line)
                if val_match and count_match:
                    total = int(val_match.group(1)) * int(count_match.group(1))
                    if 'уменьшена' in line.lower() or '⬇️' in line:
                        stats[stat_key] -= total
                    elif 'увеличена' in line.lower() or '⬆️' in line:
                        stats[stat_key] += total
    
    # === ОСТАВШИЕСЯ ЯДРА ===
    if (v := find_value_after(txt, "Осталось ядер")) is not None:
        stats["cores_left"] = int(parse_number(v))
    
    # === СЛОТЫ ИНВЕНТАРЯ ===
    if (v := find_value_after(txt, "Свободных слотов")) is not None:
        stats["inventory_slots"] = int(parse_number(v))
    
    # === ВСКРЫТО ЯДЕР ===
    opened_patterns = [
        r'Вскрыто ядер:\s*(\d+)',
        r'Ядер вскрыто:\s*(\d+)',
        r'Всего вскрыто(?: ядер)?:\s*(\d+)',
        r'🔮\s*Вскрыто:\s*(\d+)',
    ]
    
    for pattern in opened_patterns:
        matches = re.findall(pattern, txt, re.IGNORECASE)
        if matches:
            stats["cores_opened"] = max(int(x) for x in matches)
            break
    
    if not stats["cores_opened"]:
        cnt = len(re.findall(r'(?:Вы вскрыли ядро|Вскрытие ядра)', txt, re.IGNORECASE))
        if cnt:
            stats["cores_opened"] = cnt
    
    # === ЛИМИТЫ ХАРАКТЕРИСТИК ===
    limit_pattern = re.compile(r'(💪|🎓|🌀|❤|💙|🤍)\s*([^:]+):\s*\d+\s*\(Предел\s*(\d+)\)')
    for emoji, name, limit_val in limit_pattern.findall(txt):
        stats["limits"][name.strip()] = int(limit_val)
    
    # === ОЧКИ ПРЕДЕЛА ===
    if (v := find_value_after(txt, "Очки предела")) is not None:
        stats["op_points"] = int(parse_number(v))
    elif (v := find_value_after(txt, "ОП")) is not None:
        stats["op_points"] = int(parse_number(v))
    
    return stats