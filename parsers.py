import re
import unicodedata
from typing import Dict, List
from config import MAX_FWD_MESSAGES

def normalize_text(text: str) -> str:
    """
    Приводит текст к единому виду для парсинга.
    - Убирает вариативные символы (VS16) из эмодзи
    - Нормализует пробелы вокруг двоеточий
    - Приводит к NFC форме
    """
    if not text:
        return ""
    
    # Приводим к NFC форме (единообразное представление Unicode)
    text = unicodedata.normalize('NFC', text)
    
    # Убираем вариативные символы (VS16 = \uFE0F), которые делают эмодзи "цветными"
    # Это позволяет ❤️ и ❤ работать одинаково
    text = text.replace('\uFE0F', '')
    text = text.replace('\uFE0E', '')
    
    # Нормализуем пробелы вокруг двоеточий (но не внутри чисел)
    text = re.sub(r'\s*:\s*', ': ', text)
    
    # Убираем лишние пробелы
    text = re.sub(r'[ \t]+', ' ', text)
    
    return text


class ProfileFieldParser:
    """Парсер поля профиля с поддержкой нескольких вариантов"""
    
    def __init__(self, key: str, patterns: List[re.Pattern], 
                 group_index: int = 1, type_cast: type = int):
        self.key = key
        self.patterns = patterns if isinstance(patterns, list) else [patterns]
        self.group_index = group_index
        self.type_cast = type_cast

    def parse(self, text: str, profile: Dict) -> bool:
        """Пробует все варианты паттернов, возвращает True при успехе"""
        for pattern in self.patterns:
            match = pattern.search(text)
            if match:
                try:
                    value = match.group(self.group_index)
                    if self.type_cast is str:
                        profile[self.key] = str(value).strip()
                    else:
                        profile[self.key] = self.type_cast(value)
                    return True
                except (ValueError, IndexError):
                    continue
        return False


def _compile(patterns: List[str], flags=re.IGNORECASE) -> List[re.Pattern]:
    """Компилирует список строк-паттернов в regex"""
    return [re.compile(p, flags) for p in patterns]


# Уровень
_LEVEL_PATTERNS = _compile([
    r'Уровень:\s*(\d+)',
    r'Level:\s*(\d+)',
    r'Ур\.?:\s*(\d+)',
    r'LVL:\s*(\d+)',
])

# Опыт (в кк)
_EXP_CURRENT_PATTERNS = _compile([
    r'Опыт:\s*([\d.,]+)\s*кк?\s*/',
    r'EXP:\s*([\d.,]+)\s*[кk]к?\s*/',
])

_EXP_MAX_PATTERNS = _compile([
    r'Опыт:\s*[\d.,]+\s*кк?\s*/\s*([\d.,]+)\s*кк?',
    r'EXP:\s*[\d.,]+\s*[кk]к?\s*/\s*([\d.,]+)\s*[кk]к?',
])

# HP (❤ / ❤️ / Здоровье / HP)
_HP_PATTERNS = _compile([
    r'❤\s*(?:Здоровье|HP)?:\s*\d+\s*/\s*(\d+)',
    r'❤\s*(?:Здоровье|HP)?:\s*(\d+)',
    r'Здоровье:\s*\d+\s*/\s*(\d+)',
    r'HP:\s*\d+\s*/\s*(\d+)',
    r'❤\s*:\s*\d+\s*/\s*(\d+)',
])

# Мана (💙 / Мана / MP)
_MANA_PATTERNS = _compile([
    r'💙\s*(?:Мана|MP)?:\s*\d+\s*/\s*(\d+)',
    r'💙\s*(?:Мана|MP)?:\s*(\d+)',
    r'Мана:\s*\d+\s*/\s*(\d+)',
    r'MP:\s*\d+\s*/\s*(\d+)',
    r'💙\s*:\s*\d+\s*/\s*(\d+)',
])

# Стамина (🤍 / Стамина / Stamina)
_STAMINA_PATTERNS = _compile([
    r'🤍\s*(?:Стамина|Stamina)?:\s*\d+\s*/\s*(\d+)',
    r'🤍\s*(?:Стамина|Stamina)?:\s*(\d+)',
    r'Стамина:\s*\d+\s*/\s*(\d+)',
    r'Stamina:\s*\d+\s*/\s*(\d+)',
    r'🤍\s*:\s*\d+\s*/\s*(\d+)',
])

# Сила (💪 / Сила / STR)
_STRENGTH_PATTERNS = _compile([
    r'💪\s*Сила:\s*(\d+)',
    r'💪:\s*(\d+)',
    r'Сила:\s*(\d+)',
    r'STR(?:ENGTH)?:\s*(\d+)',
])

# Интеллект (🎓 / Интеллект / INT)
_INTELLIGENCE_PATTERNS = _compile([
    r'🎓\s*Интеллект:\s*(\d+)',
    r'🎓:\s*(\d+)',
    r'Интеллект:\s*(\d+)',
    r'INT(?:ELLIGENCE)?:\s*(\d+)',
])

# Ловкость (🌀 / Ловкость / AGI)
_AGILITY_PATTERNS = _compile([
    r'🌀\s*Ловкость:\s*(\d+)',
    r'🌀:\s*(\d+)',
    r'Ловкость:\s*(\d+)',
    r'AGI(?:LITY)?:\s*(\d+)',
])

# Удача (🍀 / Удача / LUCK)
_LUCK_PATTERNS = _compile([
    r'🍀\s*Удача:\s*(\d+)',
    r'🍀:\s*(\d+)',
    r'Удача:\s*(\d+)',
    r'LUCK:\s*(\d+)',
])

# Скорость (⚡ / 🏃 / Скорость / SPD)
_SPEED_PATTERNS = _compile([
    r'(?:⚡|🏃)\s*Скорость:\s*(\d+)',
    r'(?:⚡|🏃):\s*(\d+)',
    r'Скорость:\s*(\d+)',
    r'SPD(?:EED)?:\s*(\d+)',
])

# Крит (💥 / Крит / CRIT)
_CRIT_PATTERNS = _compile([
    r'💥\s*Крит:\s*([\d.,]+)\s*%?',
    r'Крит:\s*([\d.,]+)\s*%?',
    r'CRIT:\s*([\d.,]+)\s*%?',
])

# Шанс (🎲 / Шанс / CHANCE)
_CHANCE_PATTERNS = _compile([
    r'🎲\s*Шанс:\s*([\d.,]+)\s*%?',
    r'Шанс:\s*([\d.,]+)\s*%?',
    r'CHANCE:\s*([\d.,]+)\s*%?',
])

# Ядра (🔮 / Ядер / CORES)
_CORES_PATTERNS = _compile([
    r'🔮\s*Ядер:\s*(\d+)',
    r'🔮\s*:\s*(\d+)',
    r'Ядер:\s*(\d+)',
    r'CORES:\s*(\d+)',
])

# RND (🪙 / RND)
_RND_PATTERNS = _compile([
    r'🪙\s*RND:\s*(\d+)',
    r'🪙:\s*(\d+)',
    r'RND:\s*(\d+)',
])

# Очки исследования
_RESEARCH_POINTS_PATTERNS = _compile([
    r'[🔎🔬]\s*Очки исследования:\s*(\d+)\s*/\s*\d+',
    r'Очки исследования:\s*(\d+)\s*/\s*\d+',
])

_RESEARCH_MAX_PATTERNS = _compile([
    r'[🔎🔬]\s*Очки исследования:\s*\d+\s*/\s*(\d+)',
    r'Очки исследования:\s*\d+\s*/\s*(\d+)',
])

# Улучшения
_UPGRADES_PATTERNS = _compile([
    r'⚡\s*Доступных улучшений:\s*(\d+)',
    r'Доступных улучшений:\s*(\d+)',
    r'Улучшений:\s*(\d+)',
])

# Раса
_RACE_PATTERNS = _compile([
    r'🔹\s*([А-ЯЁа-яёA-Za-z]+)\s*\|',
    r'Раса:\s*([А-ЯЁа-яёA-Za-z]+)',
    r'RACE:\s*([А-ЯЁа-яёA-Za-z]+)',
], flags=0)  # Без IGNORECASE для рас (сохраняем регистр)

# Физ. защита
_PHYS_DEF_PATTERNS = _compile([
    r'Физ\.?\s*(?:ическая)?\s*защита:\s*(\d+)',
    r'🛡\s*(?:Физ\.?\s*защита)?:\s*(\d+)',
    r'🛡:\s*(\d+)',
    r'PHYS\s*DEF:\s*(\d+)',
])

# Маг. защита
_MAGIC_DEF_PATTERNS = _compile([
    r'Маг\.?\s*(?:ическая)?\s*защита:\s*(\d+)',
    r'🌟\s*(?:Маг\.?\s*защита)?:\s*(\d+)',
    r'🌟:\s*(\d+)',
    r'MAGIC\s*DEF:\s*(\d+)',
])

# Смерти
_DEATHS_PATTERNS = _compile([
    r'Смерти:\s*(\d+)',
    r'DEATHS:\s*(\d+)',
])

# Убийства
_KILLS_PATTERNS = _compile([
    r'Убийства:\s*(\d+)',
    r'KILLS:\s*(\d+)',
])

# Воплощено ядер
_CORES_EMBODIED_PATTERNS = _compile([
    r'Воплощено ядер:\s*(\d+)',
])

# Потрачено ОИ
_OI_SPENT_PATTERNS = _compile([
    r'Количество потраченных ОИ:\s*(\d+)',
    r'Потрачено ОИ:\s*(\d+)',
])

# Рыбак
_FISHER_LEVEL_PATTERNS = _compile([
    r'🎣\s*Уровень рыбака:\s*(\d+)',
    r'Уровень рыбака:\s*(\d+)',
])

_FISH_CAUGHT_PATTERNS = _compile([
    r'🐟\s*Всего поймано рыб:\s*(\d+)',
    r'Поймано рыб:\s*(\d+)',
])



PROFILE_PARSERS = [
    ProfileFieldParser("level", _LEVEL_PATTERNS),
    ProfileFieldParser("exp_current", _EXP_CURRENT_PATTERNS, type_cast=float),
    ProfileFieldParser("exp_max", _EXP_MAX_PATTERNS, type_cast=float),

    ProfileFieldParser("hp", _HP_PATTERNS),
    ProfileFieldParser("mana", _MANA_PATTERNS),
    ProfileFieldParser("stamina", _STAMINA_PATTERNS),

    ProfileFieldParser("strength", _STRENGTH_PATTERNS),
    ProfileFieldParser("intelligence", _INTELLIGENCE_PATTERNS),
    ProfileFieldParser("agility", _AGILITY_PATTERNS),
    ProfileFieldParser("luck", _LUCK_PATTERNS),
    ProfileFieldParser("speed", _SPEED_PATTERNS),

    ProfileFieldParser("crit", _CRIT_PATTERNS, type_cast=float),
    ProfileFieldParser("chance", _CHANCE_PATTERNS, type_cast=float),

    ProfileFieldParser("cores", _CORES_PATTERNS),
    ProfileFieldParser("rnd", _RND_PATTERNS),
    ProfileFieldParser("research_points", _RESEARCH_POINTS_PATTERNS),
    ProfileFieldParser("research_max", _RESEARCH_MAX_PATTERNS),
    ProfileFieldParser("upgrades", _UPGRADES_PATTERNS),

    ProfileFieldParser("race", _RACE_PATTERNS, type_cast=str),

    ProfileFieldParser("phys_def", _PHYS_DEF_PATTERNS),
    ProfileFieldParser("magic_def", _MAGIC_DEF_PATTERNS),

    ProfileFieldParser("deaths", _DEATHS_PATTERNS),
    ProfileFieldParser("kills", _KILLS_PATTERNS),
    ProfileFieldParser("cores_embodied", _CORES_EMBODIED_PATTERNS),
    ProfileFieldParser("oi_spent", _OI_SPENT_PATTERNS),
    ProfileFieldParser("fisher_level", _FISHER_LEVEL_PATTERNS),
    ProfileFieldParser("fish_caught", _FISH_CAUGHT_PATTERNS),
]


def parse_profile_text(text: str) -> Dict:
    """Парсинг текста профиля или статистики"""
    # Нормализуем текст перед парсингом
    text = normalize_text(text)
    
    profile = {
        "level": 0, "exp_current": 0.0, "exp_max": 0.0,
        "hp": 0, "mana": 0, "stamina": 0,
        "strength": 0, "intelligence": 0, "agility": 0,
        "luck": 0, "speed": 0, "crit": 0.0, "chance": 0.0,
        "min_dmg": 0, "max_dmg": 0, "min_spec": 0, "max_spec": 0,
        "cores": 0, "rnd": 0, "research_points": 0, "research_max": 0,
        "upgrades": 0,
        "race": "", "phys_def": 0, "magic_def": 0,
        "deaths": 0, "kills": 0, "cores_embodied": 0,
        "oi_spent": 0, "fisher_level": 0, "fish_caught": 0
    }

    # Урон (разные варианты)
    dmg_match = re.search(r'(?:Урон|Атака|🗡|DAMAGE|DMG):\s*(\d+)\s*-\s*(\d+)', text, re.IGNORECASE)
    if dmg_match:
        profile["min_dmg"] = int(dmg_match.group(1))
        profile["max_dmg"] = int(dmg_match.group(2))

    # Спец-урон
    spec_match = re.search(r'(?:Спец\.?|Специальный|✨|SPECIAL):\s*(\d+)\s*-\s*(\d+)', text, re.IGNORECASE)
    if spec_match:
        profile["min_spec"] = int(spec_match.group(1))
        profile["max_spec"] = int(spec_match.group(2))

    # Применяем все парсеры
    for parser in PROFILE_PARSERS:
        parser.parse(text, profile)

    return profile

def has_level_in_text(text: str) -> bool:
    """Проверка, есть ли в тексте уровень"""
    text = normalize_text(text)
    return any(p.patterns[0].search(text) for p in PROFILE_PARSERS if p.key == "level")


def has_stats_in_text(text: str) -> bool:
    """Проверка, есть ли в тексте основные статы"""
    text = normalize_text(text)
    stat_keys = ["strength", "hp", "mana", "stamina"]
    for p in PROFILE_PARSERS:
        if p.key in stat_keys:
            for pattern in p.patterns:
                if pattern.search(text):
                    return True
    return False

def parse_tower_messages(fwd: List[Dict]) -> Dict:
    """Парсинг сообщений Башни"""
    stats = {
        "stone": 0, "sharpening_stone": 0, "wood": 0,
        "strength": 0, "agility": 0, "intelligence": 0,
        "cores_left": 0, "inventory_slots": 0,
        "gold_items": 0, "red_items": 0, "black_items": 0,
        "gear_items": 0, "diamond_items": 0,
        "messages_count": len(fwd),
        "limits": {},
        "op_points": 0,
        "cores_opened": 0
    }

    limited_fwd = fwd[:MAX_FWD_MESSAGES]
    txt = "\n".join(m.get('text', '') for m in limited_fwd)
    
    # Нормализуем текст
    txt = normalize_text(txt)

    if not txt:
        return stats

    lines = txt.split('\n')

    # === Предметы ===
    for line in lines:
        if 'Вам выпало:' in line:
            count_match = re.search(r'\(х(\d+)\)', line)
            c = int(count_match.group(1)) if count_match else 1
            if '🟡' in line: stats["gold_items"] += c
            elif '🔴' in line: stats["red_items"] += c
            elif '⚫' in line: stats["black_items"] += c
            elif '⚙' in line: stats["gear_items"] += c
            elif '💠' in line: stats["diamond_items"] += c

    # === Материалы ===
    sharpening_matches = re.findall(r'[Кк]амень заточки\s*\(х(\d+)\)', txt)
    if sharpening_matches:
        stats["sharpening_stone"] = sum(int(x) for x in sharpening_matches)

    stone_simple = re.findall(r'(?<!заточки )[Кк]амень\s*[xхX](\d+)', txt)
    stone_emoji = re.findall(r'🧱.*?[xх\(]\s*(\d+)', txt)
    stats["stone"] = sum(int(x) for x in stone_simple) + sum(int(x) for x in stone_emoji)

    wood_paren = re.findall(r'[Дд]ревесина\s*\(х(\d+)\)', txt)
    wood_simple = re.findall(r'[Дд]ревесина\s*[xхX](\d+)', txt)
    wood_emoji = re.findall(r'🪵.*?[xх\(]\s*(\d+)', txt)
    stats["wood"] = (sum(int(x) for x in wood_paren)
                     + sum(int(x) for x in wood_simple)
                     + sum(int(x) for x in wood_emoji))

    # === Характеристики ===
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

    # === Служебное ===
    if cm := re.search(r'🔮\s*Осталось ядер:\s*(\d+)', txt):
        stats["cores_left"] = int(cm.group(1))

    if sl := re.search(r'🎒\s*Свободных слотов инвентаря:\s*(\d+)', txt):
        stats["inventory_slots"] = int(sl.group(1))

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

    # === Пределы ===
    limit_pattern = re.compile(r'(💪|🎓|🌀|❤|💙|🤍)\s*([^:]+):\s*\d+\s*\(Предел\s*(\d+)\)')
    for emoji, name, limit_val in limit_pattern.findall(txt):
        stats["limits"][name.strip()] = int(limit_val)

    if op_match := re.search(r'🧬\s*Очки предела\s*\(ОП\):\s*(\d+)', txt):
        stats["op_points"] = int(op_match.group(1))

    return stats