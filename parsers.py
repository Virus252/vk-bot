import re
import unicodedata
from typing import Dict, List
from config import MAX_FWD_MESSAGES


# ==========================================
# НОРМАЛИЗАЦИЯ ТЕКСТА
# ==========================================
def normalize_text(text: str) -> str:
    """
    Приводит текст к единому виду для парсинга.
    """
    if not text:
        return ""
    
    text = unicodedata.normalize('NFC', text)
    text = text.replace('\uFE0F', '')
    text = text.replace('\uFE0E', '')
    text = re.sub(r'\s*:\s*', ': ', text)
    text = re.sub(r'[ \t]+', ' ', text)
    
    return text


# ==========================================
# ГИБКИЕ ПАРСЕРЫ
# ==========================================
class ProfileFieldParser:
    def __init__(self, key: str, patterns: List[re.Pattern], 
                 group_index: int = 1, type_cast: type = int):
        self.key = key
        self.patterns = patterns if isinstance(patterns, list) else [patterns]
        self.group_index = group_index
        self.type_cast = type_cast

    def parse(self, text: str, profile: Dict) -> bool:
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
    return [re.compile(p, flags) for p in patterns]


# ==========================================
# ПАТТЕРНЫ
# ==========================================

_LEVEL_PATTERNS = _compile([
    r'Уровень:\s*(\d+)',
    r'Ур\.?\s*:\s*(\d+)',
])

_EXP_CURRENT_PATTERNS = _compile([
    r'Опыт:\s*([\d.,]+)\s*кк?\s*/',
])

_EXP_MAX_PATTERNS = _compile([
    r'Опыт:\s*[\d.,]+\s*кк?\s*/\s*([\d.,]+)\s*кк?',
])

_HP_PATTERNS = _compile([
    r'❤\s*(?:Здоровье|HP|ХП)?:\s*\d+\s*/\s*(\d+)',
    r'❤\s*(?:Здоровье|HP|ХП)?:\s*(\d+)',
])

_MANA_PATTERNS = _compile([
    r'💙\s*(?:Мана|MP|МП)?:\s*\d+\s*/\s*(\d+)',
    r'💙\s*(?:Мана|MP|МП)?:\s*(\d+)',
])

_STAMINA_PATTERNS = _compile([
    r'🤍\s*(?:Стамина|Stamina|СТ)?:\s*\d+\s*/\s*(\d+)',
    r'🤍\s*(?:Стамина|Stamina|СТ)?:\s*(\d+)',
])

_STRENGTH_PATTERNS = _compile([
    r'💪\s*Сила:\s*(\d+)',
    r'💪:\s*(\d+)',
])

_INTELLIGENCE_PATTERNS = _compile([
    r'🎓\s*(?:Интеллект|Инт):\s*(\d+)',
    r'🎓:\s*(\d+)',
])

_AGILITY_PATTERNS = _compile([
    r'🌀\s*(?:Ловкость|Лов):\s*(\d+)',
    r'🌀:\s*(\d+)',
])

_LUCK_PATTERNS = _compile([
    r'🍀\s*Удача:\s*(\d+)',
    r'🍀:\s*(\d+)',
])

_SPEED_PATTERNS = _compile([
    r'(?:⚡|🏃)\s*(?:Скорость|Скор):\s*(\d+)',
    r'(?:⚡|🏃):\s*(\d+)',
])

_CRIT_PATTERNS = _compile([
    r'💥\s*Крит:\s*([\d.,]+)\s*%?',
])

_CHANCE_PATTERNS = _compile([
    r'🎲\s*Шанс:\s*([\d.,]+)\s*%?',
])

_PHYS_DMG_PATTERNS = _compile([
    r'🗡\s*(?:Ф\.?урон|Физ\.?\s*урон|Урон|Атака):\s*(\d+)\s*-\s*(\d+)',
])

_MAGIC_DMG_PATTERNS = _compile([
    r'✨\s*(?:М\.?\s*урон|Маг\.?\s*урон|Спец\.?|Специальный):\s*(\d+)\s*-\s*(\d+)',
])

# ИСПРАВЛЕНО: Добавлено "Ядра" (именительный падеж)
_CORES_PATTERNS = _compile([
    r'🔮\s*(?:Ядра|Ядер):\s*(\d+)',
    r'🔮\s*:\s*(\d+)',
    r'(?:Ядра|Ядер):\s*(\d+)',
])

_RND_PATTERNS = _compile([
    r'🪙\s*RND:\s*(\d+)',
    r'🪙:\s*(\d+)',
])

_RESEARCH_POINTS_PATTERNS = _compile([
    r'[🔎🔬]\s*Очки исследования:\s*(\d+)\s*/\s*\d+',
])

_RESEARCH_MAX_PATTERNS = _compile([
    r'[🔎🔬]\s*Очки исследования:\s*\d+\s*/\s*(\d+)',
])

# ИСПРАВЛЕНО: Добавлено "Очки улучшений"
_UPGRADES_PATTERNS = _compile([
    r'⚡\s*(?:Очки улучшений|Доступных улучшений|Улучшений):\s*(\d+)',
    r'(?:Очки улучшений|Доступных улучшений|Улучшений):\s*(\d+)',
])

_RACE_PATTERNS = _compile([
    r'🔹\s*([А-ЯЁа-яёA-Za-z]+)\s*\|',
], flags=0)

# ИСПРАВЛЕНО: Парсер класса
_CLASS_PATTERNS = _compile([
    r'⚜️\s*([А-ЯЁа-яёA-Za-z\s]+?)(?:\s*\||\s*$)',
    r'Класс:\s*([А-ЯЁа-яёA-Za-z\s]+?)(?:\s*\||\s*$)',
], flags=0)

_PHYS_DEF_PATTERNS = _compile([
    r'Физ\.?\s*(?:ическая)?\s*защита:\s*(\d+)',
    r'🛡\s*(?:Физ\.?\s*защита)?:\s*(\d+)',
])

_MAGIC_DEF_PATTERNS = _compile([
    r'Маг\.?\s*(?:ическая)?\s*защита:\s*(\d+)',
    r'🌟\s*(?:Маг\.?\s*защита)?:\s*(\d+)',
])

_DEATHS_PATTERNS = _compile([
    r'Смерти:\s*(\d+)',
])

_KILLS_PATTERNS = _compile([
    r'Убийства:\s*(\d+)',
])

_CORES_EMBODIED_PATTERNS = _compile([
    r'Воплощено ядер:\s*(\d+)',
])

_OI_SPENT_PATTERNS = _compile([
    r'Количество потраченных ОИ:\s*(\d+)',
])

_FISHER_LEVEL_PATTERNS = _compile([
    r'🎣\s*Уровень рыбака:\s*(\d+)',
])

_FISH_CAUGHT_PATTERNS = _compile([
    r'🐟\s*Всего поймано рыб:\s*(\d+)',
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
    ProfileFieldParser("class_name", _CLASS_PATTERNS, type_cast=str),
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
    text = normalize_text(text)
    
    profile = {
        "level": 0, "exp_current": 0.0, "exp_max": 0.0,
        "hp": 0, "mana": 0, "stamina": 0,
        "strength": 0, "intelligence": 0, "agility": 0,
        "luck": 0, "speed": 0, "crit": 0.0, "chance": 0.0,
        "min_dmg": 0, "max_dmg": 0, "min_spec": 0, "max_spec": 0,
        "cores": 0, "rnd": 0, "research_points": 0, "research_max": 0,
        "upgrades": 0,
        "race": "", "class_name": "", "phys_def": 0, "magic_def": 0,
        "deaths": 0, "kills": 0, "cores_embodied": 0,
        "oi_spent": 0, "fisher_level": 0, "fish_caught": 0
    }

    dmg_match = re.search(r'🗡\s*(?:Ф\.?урон|Физ\.?\s*урон|Урон|Атака):\s*(\d+)\s*-\s*(\d+)', text, re.IGNORECASE)
    if dmg_match:
        profile["min_dmg"] = int(dmg_match.group(1))
        profile["max_dmg"] = int(dmg_match.group(2))

    spec_match = re.search(r'✨\s*(?:М\.?\s*урон|Маг\.?\s*урон|Спец\.?|Специальный):\s*(\d+)\s*-\s*(\d+)', text, re.IGNORECASE)
    if spec_match:
        profile["min_spec"] = int(spec_match.group(1))
        profile["max_spec"] = int(spec_match.group(2))

    for parser in PROFILE_PARSERS:
        parser.parse(text, profile)

    return profile


def has_level_in_text(text: str) -> bool:
    text = normalize_text(text)
    for p in PROFILE_PARSERS:
        if p.key == "level":
            for pattern in p.patterns:
                if pattern.search(text):
                    return True
    return False


def has_stats_in_text(text: str) -> bool:
    text = normalize_text(text)
    stat_keys = ["strength", "hp", "mana", "stamina"]
    for p in PROFILE_PARSERS:
        if p.key in stat_keys:
            for pattern in p.patterns:
                if pattern.search(text):
                    return True
    return False


def parse_tower_messages(fwd: List[Dict]) -> Dict:
    stats = {
        "stone": 0, "sharpening_stone": 0, "wood": 0,
        "strength": 0, "agility": 0, "intelligence": 0,
        "cores_left": 0, "inventory_slots": 0,
        "white_items": 0, "green_items": 0, "blue_items": 0,
        "purple_items": 0, "gold_items": 0, "red_items": 0, "black_items": 0,
        "gear_items": 0, "diamond_items": 0,
        "messages_count": len(fwd),
        "limits": {},
        "op_points": 0,
        "cores_opened": 0
    }

    limited_fwd = fwd[:MAX_FWD_MESSAGES]
    txt = "\n".join(m.get('text', '') for m in limited_fwd)
    txt = normalize_text(txt)

    if not txt:
        return stats

    lines = txt.split('\n')

    # ==========================================
    # ПРЕДМЕТЫ (все цвета)
    # ==========================================
    color_map = {
        '⚪': 'white_items',
        '🟢': 'green_items',
        '🔵': 'blue_items',
        '🟣': 'purple_items',
        '🟡': 'gold_items',
        '🔴': 'red_items',
        '⚫': 'black_items',
        '⚙': 'gear_items',
        '💠': 'diamond_items',
    }
    
    for line in lines:
        if 'вещь' in line.lower() or 'выпало' in line.lower():
            for emoji, stat_key in color_map.items():
                if emoji in line:
                    # Ищем количество: "(+280 ядер)", "(х5)", "x5"
                    count_match = re.search(r'\(\s*\+?\s*(\d+)\s*ядер', line)
                    if not count_match:
                        count_match = re.search(r'\(\s*[xхХ]\s*(\d+)\s*\)', line)
                    if not count_match:
                        count_match = re.search(r'[xхХ]\s*(\d+)', line)
                    if not count_match:
                        count_match = re.search(r'^(\d+)', line.strip())
                    
                    if count_match:
                        stats[stat_key] += int(count_match.group(1))
                    else:
                        stats[stat_key] += 1
                    break

    # ==========================================
    # МАТЕРИАЛЫ
    # ==========================================
    # Камень заточки (🧿 или текст)
    sharpening_patterns = [
        r'🧿\s*[Кк]амень заточки\s*\(?\s*[xхХ]?\s*(\d+)',
        r'🧿.*?[xх\(]\s*(\d+)',
        r'[Кк]амень заточки\s*\(?\s*[xхХ]?\s*(\d+)',
    ]
    for pattern in sharpening_patterns:
        matches = re.findall(pattern, txt)
        if matches:
            stats["sharpening_stone"] += sum(int(x) for x in matches)

    # Обычный камень (🧱 или текст)
    stone_patterns = [
        r'🧱\s*[Кк]амень\s*[xхХ]?\s*(\d+)',
        r'🧱.*?[xх\(]\s*(\d+)',
        r'(?<![заточки])[Кк]амень\s*[xхХ]\s*(\d+)',
    ]
    for pattern in stone_patterns:
        matches = re.findall(pattern, txt)
        if matches:
            stats["stone"] += sum(int(x) for x in matches)

    # Древесина (🪵 или текст)
    wood_patterns = [
        r'🪵.*?[xх\(]\s*(\d+)',
        r'[Дд]ревесина\s*\(?\s*[xхХ]?\s*(\d+)',
    ]
    for pattern in wood_patterns:
        matches = re.findall(pattern, txt)
        if matches:
            stats["wood"] += sum(int(x) for x in matches)

    # ==========================================
    # ХАРАКТЕРИСТИКИ (через "увеличен/уменьшен")
    # ==========================================
    char_keywords = {
        "strength": ["💪", "Сила"],
        "agility": ["🌀", "Ловкость", "Лов"],
        "intelligence": ["🎓", "Интеллект", "Инт"],
    }

    for stat_key, keywords in char_keywords.items():
        for line in lines:
            # Проверяем, относится ли строка к этой характеристике
            line_matches_char = any(kw in line for kw in keywords)
            if not line_matches_char:
                continue

            # Ищем значение изменения: "на 1." или "на 1"
            val_match = re.search(r'на\s+(\d+)', line)
            if not val_match:
                continue
            value = int(val_match.group(1))

            # Ищем количество: "(х10)" или "x10"
            count_match = re.search(r'\(\s*[xхХ]\s*(\d+)\s*\)', line)
            if not count_match:
                count_match = re.search(r'[xхХ]\s*(\d+)', line)
            count = int(count_match.group(1)) if count_match else 1

            total = value * count

            # Определяем направление: увеличена или уменьшена
            if 'уменьшен' in line.lower() or '⬇️' in line or '⬇' in line:
                stats[stat_key] -= total
            elif 'увеличен' in line.lower() or '⬆️' in line or '⬆' in line:
                stats[stat_key] += total

    # ==========================================
    # СЛУЖЕБНОЕ
    # ==========================================
    if cm := re.search(r'🔮\s*(?:Ядра|Ядер|Осталось ядер):\s*(\d+)', txt):
        stats["cores_left"] = int(cm.group(1))

    if sl := re.search(r'🎒\s*(?:Свободных слотов инвентаря|Слотов):\s*(\d+)', txt):
        stats["inventory_slots"] = int(sl.group(1))

    # Вскрыто ядер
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
        # Считаем по количеству строк с "+N ядер"
        cores_from_items = re.findall(r'\(\s*\+\s*(\d+)\s*ядер\s*\)', txt)
        if cores_from_items:
            stats["cores_opened"] = len(cores_from_items)

    # Пределы
    limit_pattern = re.compile(r'(💪|🎓|🌀|❤|💙|🤍)\s*([^:]+):\s*\d+\s*\(Предел\s*(\d+)\)')
    for emoji, name, limit_val in limit_pattern.findall(txt):
        stats["limits"][name.strip()] = int(limit_val)

    if op_match := re.search(r'🧬\s*Очки предела\s*\(ОП\):\s*(\d+)', txt):
        stats["op_points"] = int(op_match.group(1))

    return stats