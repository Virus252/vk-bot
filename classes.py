from datetime import datetime, time as dt_time
from typing import Dict, List

RACE_CLASSES = {
    "Орк": ["Берсерк", "Шаман"],
    "Человек": ["Послушник", "Рыцарь ордена Башни"],
    "Эльф": ["Танцующий с клинками", "Друид"],
    "Гоблин": ["Трикстер", "Шулер"],
}

UNIVERSAL_CLASSES = [
    "Гладиатор", "Бастион", "Жнец", "Алый предвестник",
    "Идущий по грани", "Мародер", "Мистический скульптор",
    "Мученик", "Отродье", "Ассасин", "Ронин",
    "Рунический клинок", "Шут", "Элементалист",
]

CLASS_REQUIREMENTS = {
    "Гладиатор": {"intelligence": "<=99", "strength": ">300", "stamina": ">300"},
    "Бастион": {"stamina": ">500", "phys_def": ">300", "magic_def": ">300"},
    "Жнец": {"hp": ">300", "mana": ">15", "intelligence": ">15"},
    "Берсерк": {"hp": ">30", "strength": ">15", "stamina": ">20"},
    "Шаман": {"mana": ">50", "intelligence": ">20"},
    "Послушник": {"hp": ">100", "intelligence": ">20", "mana": ">100"},
    "Рыцарь ордена Башни": {"hp": ">200", "strength": ">50", "stamina": ">50"},
    "Танцующий с клинками": {"hp": ">50", "mana": ">40", "stamina": ">40", "strength": ">15", "agility": ">15"},
    "Друид": {"hp": ">20", "mana": ">15", "stamina": ">15", "strength": ">10", "intelligence": ">10"},
    "Трикстер": {"hp": ">30", "mana": ">20", "stamina": ">20", "strength": ">10", "intelligence": ">10", "agility": ">10", "luck": ">10"},
    "Шулер": {"hp": ">30", "stamina": ">15", "strength": ">10", "agility": ">15", "luck": ">10"},
    "Алый предвестник": {"hp": ">1000", "intelligence": ">500", "mana": ">300", "_special": "time_window_00_03"},
    "Идущий по грани": {"hp": "=5", "mana": "=20", "stamina": "=20", "strength": "=4", "intelligence": "=2", "agility": "=5", "luck": "=5", "deaths": ">=30"},
    "Мародер": {"luck": ">500"},
    "Мистический скульптор": {"strength": "<=50", "mana": ">1500", "intelligence": ">1500"},
    "Мученик": {"hp": ">1100", "agility": "==0", "luck": "<=50"},
    "Отродье": {"hp": ">25", "mana": ">10", "stamina": ">10", "strength": "<=10", "intelligence": "<=10", "agility": "<=10", "luck": "<=10"},
    "Ассасин": {"intelligence": "<=99", "strength": ">200", "speed": ">350"},
    "Ронин": {"speed": ">200", "stamina": ">300"},
    "Рунический клинок": {"mana": ">500", "stamina": ">500", "hp": ">1000"},
    "Шут": {"intelligence": ">500", "speed": ">200"},
    "Элементалист": {"strength": "<=99", "mana": ">500", "intelligence": ">600"},
}


def check_condition(value, condition: str) -> bool:
    condition = condition.strip()
    if '-' in condition and not any(op in condition for op in ['>', '<', '=']):
        try:
            parts = condition.split('-')
            return float(parts[0]) <= value <= float(parts[1])
        except (ValueError, TypeError):
            return False
    try:
        if condition.startswith(">="): return value >= float(condition[2:].strip())
        if condition.startswith("<="): return value <= float(condition[2:].strip())
        if condition.startswith("=="): return value == float(condition[2:].strip())
        if condition.startswith("="): return value == float(condition[1:].strip())
        if condition.startswith(">"): return value > float(condition[1:].strip())
        if condition.startswith("<"): return value < float(condition[1:].strip())
    except (ValueError, TypeError):
        return False
    return False


def check_class_eligibility(profile: Dict, status_time_str: str = "") -> List[str]:
    eligible = []
    current_time = datetime.now().time()
    status_time_obj = None

    if status_time_str:
        try:
            status_time_obj = datetime.strptime(status_time_str, "%d.%m.%Y %H:%M").time()
        except ValueError:
            pass

    race = str(profile.get("race", "")).strip()
    if race in RACE_CLASSES:
        allowed_classes = set(RACE_CLASSES[race] + UNIVERSAL_CLASSES)
    else:
        allowed_classes = set(CLASS_REQUIREMENTS.keys())

    for class_name, reqs in CLASS_REQUIREMENTS.items():
        if class_name not in allowed_classes:
            continue

        is_eligible = True
        special_time = False

        for key, cond in reqs.items():
            if key.startswith("_"):
                if key == "_special" and cond == "time_window_00_03":
                    special_time = True
                continue
            if key not in profile or not check_condition(profile[key], cond):
                is_eligible = False
                break

        if special_time:
            check_time = status_time_obj if status_time_obj else current_time
            if not (dt_time(0, 0) <= check_time <= dt_time(3, 0)):
                is_eligible = False

        if is_eligible:
            eligible.append(class_name)

    return eligible


def format_diff(old_p: Dict, new_p: Dict, old_ts: str, new_ts: str) -> str: 
    def fmt_exp(val_kk):
        val_abs = val_kk * 1000000  # переводим кк в абсолютные числа
        if val_abs >= 1000000:
            return f"{val_kk:.2f}кк"
        elif val_abs >= 1000:
            return f"{val_abs/1000:.1f}к"
        else:
            return f"{int(val_abs)}"

    ch = []
    
    # Уровень
    if new_p.get("level") != old_p.get("level"):
        ch.append(f"⭐ Уровень: {old_p.get('level', 0)} → {new_p.get('level', 0)}")

    # Опыт (с новым форматированием)
    diff_exp_kk = (new_p.get("exp_current", 0) or 0) - (old_p.get("exp_current", 0) or 0)
    if abs(diff_exp_kk) > 0.0001:
        current_str = fmt_exp(new_p.get("exp_current", 0))
        max_str = fmt_exp(new_p.get("exp_max", 0))
        ch.append(f"✨ Опыт: {current_str}/{max_str}")

    # Ядра
    diff_cores = (new_p.get("cores", 0) or 0) - (old_p.get("cores", 0) or 0)
    if diff_cores != 0:
        sign = "+" if diff_cores > 0 else ""
        ch.append(f"🔮 Ядра: {sign}{diff_cores}")

    # Статы
    stats_map = {
        "strength": ("💪 Сила", "str"),
        "intelligence": ("🎓 Инт", "int"),
        "agility": ("🌀 Лов", "agi"),
        "luck": ("🍀 Удача", "luck"),
        "speed": ("🏃 Скор", "spd"),
        "hp": ("❤ ХП", "hp"),
        "mana": ("💙 МП", "mp"),
        "stamina": ("🤍 СТ", "st")
    }

    for key, (name, _) in stats_map.items():
        new_val = new_p.get(key, 0) or 0
        old_val = old_p.get(key, 0) or 0
        if new_val != old_val:
            diff = new_val - old_val
            sign = "+" if diff > 0 else ""
            ch.append(f"{name}: {sign}{diff}")

    # Защита
    for key, name in [("phys_def", "🛡 Физ. защита"), ("magic_def", "🌟 Маг. защита")]:
        new_val = new_p.get(key, 0) or 0
        old_val = old_p.get(key, 0) or 0
        if new_val != old_val:
            diff = new_val - old_val
            sign = "+" if diff > 0 else ""
            ch.append(f"{name}: {sign}{diff}")

    if not ch:
        return "📋 Профиль обновлён, но значимых изменений не обнаружено."

    return "\n".join(ch)

    def check_damage_change(min_key, max_key, single_key, label):
        old_min = old_p.get(min_key, 0) or 0
        new_min = new_p.get(min_key, 0) or 0
        old_max = old_p.get(max_key, 0) or 0
        new_max = new_p.get(max_key, 0) or 0

        if (old_min or old_max or new_min or new_max) and (old_min != old_max or new_min != new_max):
            d_min = new_min - old_min
            d_max = new_max - old_max
            if abs(d_min) <= 0.001 and abs(d_max) <= 0.001:
                return
            if d_min == d_max:
                f_val = format_number_with_suffix(d_min)
                if f_val:
                    ch.append(f"{label}: {f_val}")
            else:
                f_min = format_number_with_suffix(d_min) or "+0"
                f_max = format_number_with_suffix(d_max) or "+0"
                ch.append(f"{label}: {f_min}..{f_max}")
        else:
            val_old = old_p.get(single_key) or old_max or old_min or 0
            val_new = new_p.get(single_key) or new_max or new_min or 0
            d = val_new - val_old
            if abs(d) > 0.001:
                f_val = format_number_with_suffix(d)
                if f_val:
                    ch.append(f"{label}: {f_val}")

    check_damage_change("min_dmg", "max_dmg", "phys_dmg", "🗡 Физ.урон")
    check_damage_change("min_spec", "max_spec", "mag_dmg", "✨ Маг. урон")

    def check_percent_change(keys, label):
        val_old = 0.0
        val_new = 0.0
        if isinstance(keys, str):
            keys = [keys]
        for k in keys:
            if k in old_p and old_p[k] is not None:
                val_old = float(old_p[k])
                break
        for k in keys:
            if k in new_p and new_p[k] is not None:
                val_new = float(new_p[k])
                break
        d = val_new - val_old
        if abs(d) <= 0.001:
            return
        sign = '+' if d > 0 else ''
        if abs(d - round(d)) < 0.01:
            val_str = f"{sign}{int(round(d))}%"
        else:
            val_str = f"{sign}{d:.1f}%"
        ch.append(f"{label}: {val_str}")

    check_percent_change(["crit_dmg", "crit"], "💥 Крит. урон")
    check_percent_change(["crit_chance", "chance"], "🎲 Крит. шанс")


    if not ch:
        r += "✅ Изменений не обнаружено.\n"
    else:
        r += "📈 Динамика:\n" + "\n".join(ch) + "\n"

    return r


def format_tower_report(stats: Dict, user_profile: Dict = None) -> str:
    """Форматирование отчёта по Башне"""
    if not stats or stats.get("messages_count", 0) == 0:
        return ""

    lines = ["🏰 📊 Отчёт по Башне\n"]

    # === Предметы ===
    items_parts = []
    item_labels = [
        ("white_items", "⚪ Белые"),
        ("green_items", "🟢 Зелёные"),
        ("blue_items", "🔵 Синие"),
        ("purple_items", "🟣 Фиолетовые"),
        ("gold_items", "🟡 Легендарные"),
        ("red_items", "🔴 Мифические"),
        ("black_items", "⚫ Проклятые"),
        ("gear_items", "⚙️ Моды"),
        ("diamond_items", "💠 Сетовые"),
    ]
    
    for key, label in item_labels:
        count = stats.get(key, 0)
        if count > 0:
            items_parts.append(f"{label}: {count}")

    if items_parts:
        lines.append("🎁 **Предметы:**")
        lines.extend(f"  • {p}" for p in items_parts)
        lines.append("")

    # === Материалы ===
    mat_parts = []
    if stats.get("stone", 0) > 0:
        mat_parts.append(f"🧱 Камень: {stats['stone']}")
    if stats.get("sharpening_stone", 0) > 0:
        mat_parts.append(f"🧿 Камень заточки: {stats['sharpening_stone']}")
    if stats.get("wood", 0) > 0:
        mat_parts.append(f"🪵 Древесина: {stats['wood']}")

    if mat_parts:
        lines.append("🧱 **Материалы:**")
        lines.extend(f"  • {p}" for p in mat_parts)
        lines.append("")

    # === Характеристики ===
    char_parts = []
    char_labels = [
        ("strength", "💪 Сила"),
        ("intelligence", "🎓 Интеллект"),
        ("agility", "🌀 Ловкость"),
    ]
    
    for key, label in char_labels:
        val = stats.get(key, 0)
        if val != 0:
            sign = "+" if val > 0 else ""
            char_parts.append(f"{label}: {sign}{val}")

    if char_parts:
        lines.append("✨ **Изменения характеристик:**")
        lines.extend(f"  • {p}" for p in char_parts)
        lines.append("")

    # === Ядра ===
    if stats.get("cores_opened", 0) > 0:
        lines.append(f"🔮 **Вскрыто ядер:** {stats['cores_opened']}")
    if stats.get("cores_left", 0) > 0:
        lines.append(f"💎 **Осталось ядер:** {stats['cores_left']}")

    # === Служебное ===
    if stats.get("inventory_slots", 0) > 0:
        lines.append(f"🎒 Свободных слотов: {stats['inventory_slots']}")
    if stats.get("op_points", 0) > 0:
        lines.append(f"🧬 Очки предела: {stats['op_points']}")

    # === Пределы ===
    if stats.get("limits"):
        lines.append("\n📈 **Пределы:**")
        for name, val in stats["limits"].items():
            lines.append(f"  • {name}: {val}")

    # === Сравнение с профилем ===
    if user_profile:
        lines.append("\n📊 **Сравнение с профилем:**")
        # Можно добавить сравнение статов с сохранённым профилем

    return "\n".join(lines)