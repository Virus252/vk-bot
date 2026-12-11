import re
import time
import logging
from datetime import datetime
from database import db
from parsers import parse_profile_text, parse_tower_messages, PROFILE_PARSERS
from classes import check_class_eligibility, format_diff, format_tower_report
from sets import format_category, SET_CATEGORIES
from escrow import (parse_items_from_text, format_lot_display, get_user_rating_display,
                    parse_transfer_message, extract_transferred_items,
                    parse_payment_message, parse_quick_deal_args, is_sale_message)
from utils import (check_rate_limit, validate_note_text, is_bot_mentioned,
                   extract_command, increment_metric)
from config import (MAX_NOTE_LENGTH, MAX_GLOBAL_NOTES, MAX_FWD_MESSAGES,
                    MAX_TEXT_LENGTH, STATUS_WAIT_TIMEOUT, NOTES_PER_PAGE,
                    ROLE_HIERARCHY, ROLE_NAMES_RU, ROLE_NAMES_FROM_RU,
                    BOT_OWNER_ID, MUTE_ALLOWED_ROLES, DEFAULT_MUTE_DURATION,
                    TRADE_CHAT_ID, AUTO_LOT_ENABLED)

logger = logging.getLogger(__name__)


def send_message(vk, peer_id: int, text: str):
    try:
        vk.messages.send(peer_id=peer_id, message=text, random_id=0)
        increment_metric("messages_sent")
    except Exception as e:
        logger.error(f"Ошибка отправки в {peer_id}: {e}")
        increment_metric("send_errors")


def resolve_user_id(vk, raw: str):
    raw = (raw or "").strip()
    if not raw:
        return None, "❌ Не указан пользователь"

    m = re.match(r'^\[id(\d+)\|[^\]]*\]$', raw)
    if m:
        return int(m.group(1)), None

    if re.fullmatch(r'\d+', raw):
        return int(raw), None

    screen = raw.lstrip('@')
    for prefix in ('https://vk.com/', 'http://vk.com/', 'https://m.vk.com/',
                   'http://m.vk.com/', 'vk.com/', 'm.vk.com/'):
        if screen.startswith(prefix):
            screen = screen[len(prefix):]
            break
    screen = screen.split('?')[0].strip('/')

    if screen.startswith('id') and screen[2:].isdigit():
        return int(screen[2:]), None

    if not screen:
        return None, "❌ Не удалось определить пользователя"

    try:
        res = vk.utils.resolveScreenName(screen_name=screen)
    except Exception as e:
        logger.error(f"Ошибка resolveScreenName: {e}")
        return None, f"❌ Не удалось найти пользователя: {e}"

    if not res:
        return None, f"❌ Пользователь '{screen}' не найден"
    if res.get('type') != 'user':
        return None, "❌ Это не пользователь (группа или приложение)"

    return res.get('object_id'), None


def get_display_name(vk, user_id: int) -> str:
    try:
        info = vk.users.get(user_ids=user_id, fields=['screen_name'])[0]
        screen = info.get('screen_name')
        if screen:
            return f"@{screen} (ID: {user_id})"
        full = f"{info.get('first_name', '')} {info.get('last_name', '')}".strip()
        return f"{full} (ID: {user_id})" if full else f"ID: {user_id}"
    except Exception as e:
        logger.error(f"Ошибка получения имени пользователя: {e}")
        return f"ID: {user_id}"


def format_duration(seconds: int) -> str:
    if seconds % 86400 == 0:
        return f"{seconds // 86400} дн."
    if seconds % 3600 == 0:
        return f"{seconds // 3600} ч."
    if seconds % 60 == 0:
        return f"{seconds // 60} мин."
    return f"{seconds} сек."


async def handle_message(event, vk):
    msg = event.object.get('message', {})
    text = (msg.get('text') or '').strip()
    peer_id = msg.get('peer_id')
    from_id = msg.get('from_id')

    if not peer_id or not from_id:
        return

    if not check_rate_limit(from_id):
        send_message(vk, peer_id, "⚠️ Слишком много запросов. Подождите немного.")
        increment_metric("rate_limited")
        return

    if len(text) > MAX_TEXT_LENGTH:
        text = text[:MAX_TEXT_LENGTH]

    is_chat = peer_id > 2000000000
    await db.cleanup_waiting_states()

    # ==========================================
    # АВТОЗАПИСЬ ЛОТОВ ИЗ ТОРГОВОГО ЧАТА
    # ==========================================
    if (is_chat and peer_id == TRADE_CHAT_ID and TRADE_CHAT_ID != 0
            and AUTO_LOT_ENABLED and not text.startswith("/")):

        user_autolot = await db.get_user_autolot_setting(from_id)

        if user_autolot:
            if not msg.get('fwd_messages'):
                lot_data = is_sale_message(text)

                if lot_data:
                    lot_id = await db.create_lot(
                        seller_id=from_id,
                        item_name=lot_data['item_name'],
                        item_level=lot_data['item_level'],
                        item_stats=lot_data['item_stats'],
                        price=lot_data['price']
                    )

                    try:
                        vk.messages.send(
                            peer_id=from_id,
                            message=(f"✅ Ваш лот #{lot_id} автоматически добавлен на рынок!\n\n"
                                     f"📦 {format_lot_display({'item_name': lot_data['item_name'], 'item_level': lot_data['item_level'], 'item_stats': lot_data['item_stats'], 'price': lot_data['price']})}\n\n"
                                     f"💡 Чтобы удалить: /удалить_лот {lot_id}\n"
                                     f"💡 Чтобы отключить автолот: /автолот off"),
                            random_id=0
                        )
                    except Exception as e:
                        logger.error(f"Не удалось отправить ЛС пользователю {from_id}: {e}")

                    increment_metric("auto_lots_created")

    # ==========================================
    # 1. Ответ игрового бота на "Статус"
    # ==========================================
    if is_chat:
        wait_info = await db.get_and_remove_waiting_status(peer_id)
        if wait_info and (time.time() - wait_info["timestamp"]) < STATUS_WAIT_TIMEOUT:
            has_level = any(p.key == "level" and any(pat.search(text) for pat in p.patterns) for p in PROFILE_PARSERS)
            has_stats = any(p.key in ["strength", "hp"] and any(pat.search(text) for pat in p.patterns) for p in PROFILE_PARSERS)

            if has_level and has_stats:
                time_match = re.search(r'(\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2})', text)
                status_time_str = time_match.group(1) if time_match else ""
                current_time_iso = datetime.now().isoformat()
                new_profile = parse_profile_text(text)

                if new_profile["level"] > 0:
                    await db.save_profile_snapshot(wait_info["user_id"], new_profile, current_time_iso)
                    snapshots = await db.get_profile_snapshots(wait_info["user_id"])

                    if len(snapshots) >= 2:
                        old = snapshots[1]
                        send_message(vk, peer_id, format_diff(old["data"], new_profile,
                                                             old["timestamp"], current_time_iso))
                    else:
                        eligible = check_class_eligibility(new_profile, status_time_str)
                        race = str(new_profile.get("race", "")).strip()
                        resp = f"📋 Профиль сохранён!\n🧬 Раса: {race if race else '❌ Не определена'}\n"
                        resp += f"🛡 Физ. защита: {new_profile.get('phys_def', 0)} | " \
                                f"🌟 Маг. защита: {new_profile.get('magic_def', 0)}\n"
                        if eligible:
                            resp += "\n🎭 Доступные классы:\n" + "\n".join(f"• {c}" for c in eligible)
                        else:
                            resp += "\n⚠️ Нет доступных классов по текущим статам."
                        send_message(vk, peer_id, resp)

                    increment_metric("status_parsed")
                    return

    # ==========================================
    # 2. Пересланные сообщения
    # ==========================================
    fwd = msg.get('fwd_messages', [])
    if fwd:
        fwd_text = "\n".join(m.get('text', '') for m in fwd[:MAX_FWD_MESSAGES])

        # === Автоподтверждение передачи предмета ===
        transfer_recipient = parse_transfer_message(fwd_text)
        if transfer_recipient:
            active_deals = await db.get_active_deals_for_seller(from_id)

            if active_deals:
                buyer_ids = [deal['buyer_id'] for deal in active_deals]
                buyer_names = {}

                try:
                    users_info = vk.users.get(user_ids=buyer_ids, fields=['screen_name'])
                    for u in users_info:
                        uid = u['id']
                        full_name = f"{u['first_name']} {u['last_name']}".strip()
                        screen = u.get('screen_name')
                        buyer_names[uid] = {
                            'full_name': full_name.lower(),
                            'screen_name': screen.lower() if screen else '',
                            'display_name': f"@{screen}" if screen else full_name
                        }
                except Exception as e:
                    logger.error(f"Ошибка получения имён покупателей: {e}")

                matched_deal = None
                for deal in active_deals:
                    buyer_info = buyer_names.get(deal['buyer_id'])
                    if not buyer_info:
                        continue

                    recipient_lower = transfer_recipient.lower()
                    if (recipient_lower == buyer_info['full_name'] or
                        recipient_lower == buyer_info['screen_name'] or
                        recipient_lower in buyer_info['full_name'] or
                        buyer_info['full_name'] in recipient_lower):
                        matched_deal = deal
                        break

                if matched_deal:
                    deal_id = matched_deal['id']
                    deal_status = matched_deal['status']

                    if deal_status == 'accepted':
                        await db.update_deal_status(deal_id, 'transferred')
                        items = extract_transferred_items(fwd_text)
                        items_text = "\n".join(f"• {item}" for item in items[:5])
                        if len(items) > 5:
                            items_text += f"\n…и ещё {len(items) - 5} предметов"

                        msg_text = (
                            f"✅ Автоматическое подтверждение передачи!\n\n"
                            f"📦 Сделка #{deal_id}\n"
                            f"👤 Получатель: {buyer_names[matched_deal['buyer_id']]['display_name']}\n\n"
                        )
                        if items_text:
                            msg_text += f"📋 Переданные предметы:\n{items_text}\n\n"
                        msg_text += (
                            f"⏳ Ожидается оплата от покупателя: /оплатить {deal_id}\n"
                            f"💡 Или покупатель может переслать сообщение об оплате"
                        )
                        send_message(vk, peer_id, msg_text)
                        increment_metric("auto_transfer_confirmed")

                    elif deal_status == 'paid':
                        await db.update_deal_status(deal_id, 'completed')
                        await db.update_user_rating(matched_deal['seller_id'], True)
                        await db.update_user_rating(matched_deal['buyer_id'], True)
                        send_message(vk, peer_id,
                                     f"🎉 Сделка #{deal_id} автоматически завершена!\n"
                                     f"✅ Товар передан\n"
                                     f"✅ Оплата получена\n"
                                     f"🏆 Рейтинг обоих участников обновлён")
                        increment_metric("auto_deal_completed")

        # === Автоподтверждение оплаты ===
        payment_info = parse_payment_message(fwd_text)
        if payment_info:
            active_deals = await db.get_active_deals_for_buyer(from_id)

            if active_deals:
                seller_ids = [deal['seller_id'] for deal in active_deals]
                seller_names = {}

                try:
                    users_info = vk.users.get(user_ids=seller_ids, fields=['screen_name'])
                    for u in users_info:
                        uid = u['id']
                        full_name = f"{u['first_name']} {u['last_name']}".strip()
                        screen = u.get('screen_name')
                        seller_names[uid] = {
                            'full_name': full_name.lower(),
                            'screen_name': screen.lower() if screen else '',
                            'display_name': f"@{screen}" if screen else full_name
                        }
                except Exception as e:
                    logger.error(f"Ошибка получения имён продавцов: {e}")

                matched_deal = None
                matched_price = 0

                for deal in active_deals:
                    seller_info = seller_names.get(deal['seller_id'])
                    if not seller_info:
                        continue

                    recipient_lower = payment_info['recipient'].lower()
                    name_matches = (
                        recipient_lower == seller_info['full_name'] or
                        recipient_lower == seller_info['screen_name'] or
                        recipient_lower in seller_info['full_name'] or
                        seller_info['full_name'] in recipient_lower
                    )

                    if not name_matches:
                        continue

                    deal_price = await db.get_deal_total_price(deal['id'])
                    if deal_price > 0 and payment_info['amount'] == deal_price:
                        matched_deal = deal
                        matched_price = deal_price
                        break
                    elif deal_price > 0 and payment_info['amount'] != deal_price:
                        price_str = f"{deal_price // 1000}к 🔮" if deal_price >= 1000 else f"{deal_price} 🔮"
                        sent_str = f"{payment_info['amount'] // 1000}к 🔮" if payment_info['amount'] >= 1000 else f"{payment_info['amount']} 🔮"
                        send_message(vk, peer_id,
                                     f"⚠️ Обнаружена попытка оплаты сделки #{deal['id']}, но сумма не совпадает!\n\n"
                                     f"💰 Ожидалось: {price_str}\n"
                                     f"💸 Передано: {sent_str}\n\n"
                                     f"💡 Проверьте сумму и попробуйте снова")
                        return

                if matched_deal:
                    deal_id = matched_deal['id']
                    deal_status = matched_deal['status']
                    price_str = f"{matched_price // 1000}к 🔮" if matched_price >= 1000 else f"{matched_price} 🔮"

                    if deal_status == 'transferred':
                        await db.update_deal_status(deal_id, 'completed')
                        await db.update_user_rating(matched_deal['seller_id'], True)
                        await db.update_user_rating(matched_deal['buyer_id'], True)
                        send_message(vk, peer_id,
                                     f"🎉 Сделка #{deal_id} автоматически завершена!\n\n"
                                     f"✅ Товар передан\n"
                                     f"✅ Оплата получена: {price_str}\n"
                                     f"👤 Продавец: {seller_names[matched_deal['seller_id']]['display_name']}\n\n"
                                     f"🏆 Рейтинг обоих участников обновлён")
                        increment_metric("auto_deal_completed")

                    elif deal_status in ['pending', 'accepted']:
                        await db.update_deal_status(deal_id, 'paid')
                        send_message(vk, peer_id,
                                     f"✅ Автоматическое подтверждение оплаты!\n\n"
                                     f"📦 Сделка #{deal_id}\n"
                                     f"💰 Сумма: {price_str}\n"
                                     f"👤 Продавец: {seller_names[matched_deal['seller_id']]['display_name']}\n\n"
                                     f"⏳ Ожидается передача товара от продавца\n"
                                     f"💡 Продавец может переслать сообщение от игрового бота о передаче")
                        increment_metric("auto_payment_confirmed")

        # === Остальная логика пересланных сообщений ===
        is_tower = bool(re.search(
            r'(Вам выпало:|Камень|Древесина|Осталось ядер|Вскрыто ядер|Башня|Предел|Очки предела)',
            fwd_text))
        is_profile = bool(re.search(r'(Уровень:|Характеристики:|Здоровье:)', fwd_text))

        if is_tower:
            snapshots = await db.get_profile_snapshots(from_id)
            user_profile = snapshots[0]["data"] if snapshots else None

            tower_stats = parse_tower_messages(fwd)
            tr = format_tower_report(tower_stats, user_profile)

            if tr:
                send_message(vk, peer_id, tr)
            else:
                send_message(vk, peer_id, "❌ Не удалось распознать данные Башни или предметы.")

            increment_metric("tower_parsed")
            return

        elif is_profile:
            if is_chat and not is_bot_mentioned(text):
                pass
            else:
                ct = datetime.now().isoformat()
                np = parse_profile_text(fwd_text)
                time_match = re.search(r'(\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2})', fwd_text)
                status_time_str = time_match.group(1) if time_match else ""

                await db.save_profile_snapshot(from_id, np, ct)
                snapshots = await db.get_profile_snapshots(from_id)

                if len(snapshots) >= 2:
                    old = snapshots[1]
                    send_message(vk, peer_id, format_diff(old["data"], np, old["timestamp"], ct))
                else:
                    eligible = check_class_eligibility(np, status_time_str)
                    race = np.get("race") or "не определена"
                    resp = f"📋 Первый профиль сохранён!\n🧬 Раса: {race}\n"
                    resp += f"🛡 Физ. защита: {np.get('phys_def', 0)} | " \
                            f"🌟 Маг. защита: {np.get('magic_def', 0)}\n"
                    if eligible:
                        resp += "\n🎭 Доступные классы:\n" + "\n".join(f"• {c}" for c in eligible)
                    send_message(vk, peer_id, resp)

                increment_metric("profile_parsed")
                return

    # ==========================================
    # 3. Команда "Статус" (тег бота)
    # ==========================================
    if is_chat and re.match(r'^статус$',
                            extract_command(text) if is_bot_mentioned(text) else text,
                            re.IGNORECASE):
        await db.add_waiting_status(peer_id, from_id)
        increment_metric("status_wait")
        return

    # ==========================================
    # 4. Команды
    # ==========================================
    clean_text = (extract_command(text) if is_bot_mentioned(text) else text).strip()

    if not clean_text.startswith("/"):
        return

    parts = clean_text.split(maxsplit=2)
    cmd = parts[0].lower()
    args = parts[1].strip() if len(parts) > 1 else ""
    arg2 = parts[2].strip() if len(parts) > 2 else ""
    full_args = clean_text[len(parts[0]):].strip()

    user_role = await db.get_user_role(from_id)
    if from_id == BOT_OWNER_ID and user_role == "Private":
        await db.set_user_role(from_id, "GuildMaster")
        user_role = "GuildMaster"
    user_level = ROLE_HIERARCHY.get(user_role, 1)

    # Команды гильдии
    is_add_cmd = cmd in ["/add", "/добавить", "/добав", "/заметка"]
    is_list_cmd = cmd in ["/list", "/заметки", "/список", "/летопись"]
    is_del_cmd = cmd in ["/del", "/удалить", "/удал"]
    is_role_cmd = cmd in ["/role", "/роль", "/назначить", "/ранг"]
    is_roles_cmd = cmd in ["/roles", "/роли", "/списокролей", "/ранги"]
    is_mute_cmd = cmd in ["/mute", "/мут", "/заглушить"]
    is_unmute_cmd = cmd in ["/unmute", "/размут", "/снятьмут", "/разглушить"]
    is_myrole_cmd = cmd in ["/myrole", "/мояроль", "/мойранг"]

    # Команды сетов
    is_set_phys_cmd = cmd in ["/сетфиз", "/сетфизический", "/setphys"]
    is_set_mp_cmd = cmd in ["/сетмп", "/сетмана", "/setmp"]
    is_set_hp_cmd = cmd in ["/сехп", "/сетздоровье", "/sethp"]
    is_set_magic_cmd = cmd in ["/сетмаг", "/сетмагический", "/setmagic"]
    is_set_st_cmd = cmd in ["/сетст", "/сетстамина", "/setst"]
    is_set_def_cmd = cmd in ["/сетдеф", "/сетзащита", "/setdef"]

    # Команды гаранта
    is_sell_cmd = cmd in ["/продажа", "/sell", "/продать"]
    is_deal_cmd = cmd in ["/сделка", "/deal", "/быстраясделка"]
    is_cancel_cmd = cmd in ["/отмена", "/cancel", "/отменить"]
    is_autolot_cmd = cmd in ["/автолот", "/autolot", "/автолоты"]
    is_remove_lot_cmd = cmd in ["/удалить_лот", "/removelot", "/убрать_лот"]
    is_lots_cmd = cmd in ["/лоты", "/lots", "/товары", "/лот"]
    is_buy_cmd = cmd in ["/купить", "/buy"]
    is_inspect_cmd = cmd in ["/осмотр", "/inspect", "/профиль"]
    is_accept_cmd = cmd in ["/принять", "/accept"]
    is_transfer_cmd = cmd in ["/передать", "/transfer"]
    is_pay_cmd = cmd in ["/оплатить", "/pay"]

    is_help_cmd = cmd in ["/help", "/помощь", "/справка"]
    is_start_cmd = cmd in ["/start", "/старт", "/начать"]

    # ========== ГИЛЬДИЯ ==========
    if is_add_cmd:
        if user_level < ROLE_HIERARCHY["Captain"]:
            send_message(vk, peer_id, "❌ Только Капитаны и выше могут оставлять записи в летописи гильдии.")
            return

        if not full_args:
            send_message(vk, peer_id, "❌ Укажите текст: /добавить Текст")
            return
        if not validate_note_text(full_args):
            send_message(vk, peer_id, "❌ Некорректный текст заметки (недопустимые символы)")
            return

        res = await db.add_note_global(from_id, full_args, user_role)
        if res is None:
            send_message(vk, peer_id, f"❌ Текст слишком длинный (макс. {MAX_NOTE_LENGTH})")
        elif res == "limit":
            send_message(vk, peer_id, f"❌ Летопись переполнена (лимит {MAX_GLOBAL_NOTES} записей)")
        else:
            send_message(vk, peer_id, f"✅ Запись #{res['id']} внесена в летопись гильдии!")
            increment_metric("notes_added")

    elif is_list_cmd:
        notes = await db.get_all_notes()
        if not notes:
            send_message(vk, peer_id, "📭 Летопись гильдии пуста. Будьте первым, кто оставит след!")
            return

        t = f"📜 Летопись гильдии ({len(notes)} записей):\n\n"
        for n in notes[:NOTES_PER_PAGE]:
            author_role_name = ROLE_NAMES_RU.get(n['role'], n['role'])
            short_text = n['text'][:50] + "..." if len(n['text']) > 50 else n['text']
            t += f"#{n['id']} | {author_role_name}: {short_text}\n"

        if len(notes) > NOTES_PER_PAGE:
            t += f"\n…и ещё {len(notes) - NOTES_PER_PAGE} записей\n"

        t += "\n💡 /удалить [номер] — удалить запись (если есть права)"
        send_message(vk, peer_id, t)
        increment_metric("notes_listed")

    elif is_del_cmd:
        if user_level < ROLE_HIERARCHY["Deputy"]:
            send_message(vk, peer_id, "❌ Только Зам главы и Глава гильдии могут удалять записи из летописи.")
            return

        if not args:
            send_message(vk, peer_id, "❌ /удалить [номер]")
            return
        try:
            nid = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ Номер должен быть числом")
            return

        note_info = await db.get_note_by_id(nid)
        if not note_info:
            send_message(vk, peer_id, f"❌ Запись #{nid} не найдена в летописи")
            return

        note_author_level = ROLE_HIERARCHY.get(note_info['role'], 1)

        can_delete = False
        if user_role == "GuildMaster":
            can_delete = True
        elif user_role == "Deputy" and note_author_level < ROLE_HIERARCHY["Deputy"]:
            can_delete = True
        elif note_info['author_id'] == from_id:
            can_delete = True

        if can_delete:
            if await db.delete_note_global(nid):
                send_message(vk, peer_id, f"✅ Страница #{nid} вырвана из летописи")
                increment_metric("notes_deleted")
            else:
                send_message(vk, peer_id, "❌ Ошибка удаления")
        else:
            send_message(vk, peer_id, "❌ У вас нет прав удалять записи этого ранга.")

    elif is_role_cmd:
        if user_role != "GuildMaster":
            send_message(vk, peer_id, "❌ Только Глава гильдии может назначать ранги.")
            return

        if not args or not arg2:
            send_message(vk, peer_id,
                         "❌ Использование: /роль [@ник или id] [ранг]\n"
                         "Примеры:\n"
                         "• /роль 123456789 Капитан\n"
                         "• /роль @wodyano1 Капитан\n"
                         "• /роль vodyano1 Зам главы\n\n"
                         "Ранги: Глава, Зам, Кардинал, Капитан, Лейтенант, Рядовой")
            return

        target_id, err = resolve_user_id(vk, args)
        if err:
            send_message(vk, peer_id, err)
            return

        new_role = ROLE_NAMES_FROM_RU.get(arg2.lower())
        if not new_role:
            send_message(vk, peer_id,
                         "❌ Неизвестный ранг. Доступны: Глава, Зам, Кардинал, Капитан, Лейтенант, Рядовой")
            return

        await db.set_user_role(target_id, new_role)
        ru_role = ROLE_NAMES_RU.get(new_role, new_role)
        send_message(vk, peer_id,
                     f"✅ Пользователю {get_display_name(vk, target_id)} присвоен ранг: {ru_role}")
        increment_metric("roles_assigned")

    elif is_roles_cmd:
        all_roles = await db.get_all_roles()

        if not all_roles:
            send_message(vk, peer_id,
                         "📋 В гильдии пока нет назначенных ролей.\n\n"
                         "💡 Все пользователи по умолчанию — 🪖 Рядовые.\n"
                         "Используйте /роль [@ник] [ранг] для назначения (только Глава).")
            return

        roles_by_rank = {role: [] for role in ROLE_HIERARCHY.keys()}
        for entry in all_roles:
            role = entry['role']
            if role in roles_by_rank:
                roles_by_rank[role].append(entry['user_id'])

        all_user_ids = [uid for uids in roles_by_rank.values() for uid in uids]
        user_names = {}

        if all_user_ids:
            try:
                batch_size = 500
                for i in range(0, len(all_user_ids), batch_size):
                    batch = all_user_ids[i:i + batch_size]
                    users_info = vk.users.get(user_ids=batch, fields=['screen_name'])
                    for u in users_info:
                        uid = u['id']
                        screen = u.get('screen_name')
                        if screen:
                            user_names[uid] = f"@{screen}"
                        else:
                            user_names[uid] = f"{u['first_name']} {u['last_name']}".strip()
            except Exception as e:
                logger.error(f"Ошибка получения имён пользователей: {e}")

        t = "📋 Роли гильдии:\n\n"

        for role_key in ["GuildMaster", "Deputy", "Cardinal", "Captain", "Lieutenant", "Private"]:
            role_name = ROLE_NAMES_RU.get(role_key, role_key)
            users = roles_by_rank.get(role_key, [])

            if users:
                t += f"{role_name} ({len(users)}):\n"
                for uid in users:
                    name = user_names.get(uid, f"ID: {uid}")
                    t += f"  • {name} (ID: {uid})\n"
                t += "\n"

        t += "💡 Все остальные пользователи по умолчанию — 🪖 Рядовые"

        send_message(vk, peer_id, t)
        increment_metric("roles_listed")

    elif is_myrole_cmd:
        ru_role = ROLE_NAMES_RU.get(user_role, user_role)
        send_message(vk, peer_id, f"🎖 Ваш ранг в гильдии: {ru_role}")

    elif is_mute_cmd:
        if not is_chat:
            send_message(vk, peer_id, "❌ Мут работает только в беседах")
            return

        if user_role not in MUTE_ALLOWED_ROLES:
            send_message(vk, peer_id, "❌ Только Глава, Зам главы и Кардинал могут мутить пользователей")
            return

        target_id = None
        reason = ""

        reply_msg = msg.get('reply_message')
        if reply_msg:
            target_id = reply_msg.get('from_id')
            reason = full_args.strip()
        elif args:
            target_id, err = resolve_user_id(vk, args)
            if err:
                send_message(vk, peer_id, err)
                return
            reason = arg2.strip()
        else:
            send_message(vk, peer_id,
                         "❌ Укажите пользователя:\n"
                         "• Ответьте на сообщение командой /мут [причина]\n"
                         "• Или: /мут [@ник или id] [причина]\n"
                         f"⏳ Длительность по умолчанию: {format_duration(DEFAULT_MUTE_DURATION)}")
            return

        if not target_id:
            send_message(vk, peer_id, "❌ Не удалось определить пользователя")
            return

        if target_id == from_id:
            send_message(vk, peer_id, "❌ Нельзя мутить себя")
            return

        target_role = await db.get_user_role(target_id)
        target_level = ROLE_HIERARCHY.get(target_role, 1)

        if target_level >= user_level:
            send_message(vk, peer_id, "❌ Нельзя мутить пользователей с равным или высшим рангом")
            return

        try:
            end_date = int(time.time()) + DEFAULT_MUTE_DURATION
            vk.messages.ban(
                peer_id=peer_id,
                owner_id=target_id,
                reason=reason if reason else "Нарушение правил",
                end_date=end_date
            )

            reason_text = f"\n📄 Причина: {reason}" if reason else ""
            send_message(vk, peer_id,
                         f"🔇 Пользователь {get_display_name(vk, target_id)} заглушен "
                         f"на {format_duration(DEFAULT_MUTE_DURATION)}{reason_text}")
            increment_metric("users_muted")

        except Exception as e:
            logger.error(f"Ошибка мута: {e}")
            if "already banned" in str(e).lower():
                send_message(vk, peer_id, "❌ Пользователь уже заглушен")
            else:
                send_message(vk, peer_id,
                             f"❌ Ошибка мута: {e}\n\n"
                             "Убедитесь, что бот — администратор беседы с правом управления участниками")

    elif is_unmute_cmd:
        if not is_chat:
            send_message(vk, peer_id, "❌ Размут работает только в беседах")
            return

        if user_role not in MUTE_ALLOWED_ROLES:
            send_message(vk, peer_id, "❌ Только Глава, Зам главы и Кардинал могут снимать мут")
            return

        target_id = None

        reply_msg = msg.get('reply_message')
        if reply_msg:
            target_id = reply_msg.get('from_id')
        elif args:
            target_id, err = resolve_user_id(vk, args)
            if err:
                send_message(vk, peer_id, err)
                return
        else:
            send_message(vk, peer_id,
                         "❌ Укажите пользователя:\n"
                         "• Ответьте на сообщение командой /размут\n"
                         "• Или: /размут [@ник или id]")
            return

        if not target_id:
            send_message(vk, peer_id, "❌ Не удалось определить пользователя")
            return

        try:
            vk.messages.unban(peer_id=peer_id, owner_id=target_id)
            send_message(vk, peer_id, f"🔊 Пользователь {get_display_name(vk, target_id)} разглушен")
            increment_metric("users_unmuted")
        except Exception as e:
            logger.error(f"Ошибка размута: {e}")
            if "not banned" in str(e).lower():
                send_message(vk, peer_id, "❌ Пользователь не заглушен")
            else:
                send_message(vk, peer_id, f"❌ Ошибка размута: {e}")

    # ========== СЕТЫ ==========
    elif is_set_phys_cmd:
        send_message(vk, peer_id, f"🔥 Сеты для физического урона:\n\n{format_category('phys')}")
        increment_metric("sets_viewed")

    elif is_set_mp_cmd:
        send_message(vk, peer_id, f"💙 Сеты для маны:\n\n{format_category('mp')}")
        increment_metric("sets_viewed")

    elif is_set_hp_cmd:
        send_message(vk, peer_id, f"❤️ Сеты для здоровья:\n\n{format_category('hp')}")
        increment_metric("sets_viewed")

    elif is_set_magic_cmd:
        send_message(vk, peer_id, f"🔮 Сеты для магического урона:\n\n{format_category('magic')}")
        increment_metric("sets_viewed")

    elif is_set_st_cmd:
        send_message(vk, peer_id, f"🤍 Сеты для стамины:\n\n{format_category('stamina')}")
        increment_metric("sets_viewed")

    elif is_set_def_cmd:
        send_message(vk, peer_id, f"🛡️ Сеты для защиты:\n\n{format_category('def')}")
        increment_metric("sets_viewed")

    # ========== ГАРАНТОР ==========
    elif is_sell_cmd:
        if not full_args:
            send_message(vk, peer_id,
                         "❌ Укажите товары для продажи. Пример:\n\n"
                         "/продажа\n"
                         "1. 🥼 💠 Мантия Тайн +15 [💙1508 🤍51]-700к\n"
                         "2. ⚙️ Мозговой чип-80к 🔮")
            return

        items = parse_items_from_text(full_args)
        if not items:
            send_message(vk, peer_id, "❌ Не удалось распознать товары. Проверьте формат (Название - Цена).")
            return

        created_ids = []
        for item in items:
            lot_id = await db.create_lot(
                from_id, item['item_name'], item['item_level'],
                item['item_stats'], item['price']
            )
            created_ids.append(lot_id)

        resp = f"✅ Создано {len(created_ids)} лот(ов):\n\n"
        for lot_id in created_ids:
            lot = await db.get_lot_by_id(lot_id)
            resp += f"🆔 {lot['id']} | {format_lot_display(lot)}\n"
        resp += "\n💡 /лоты — посмотреть свои товары\n💡 Другие игроки: /купить [ID]"
        send_message(vk, peer_id, resp)
        increment_metric("lots_created")

    elif is_deal_cmd:
        if not full_args:
            send_message(vk, peer_id,
                         "❌ Использование: /сделка [@ник или id] [предмет] [цена]\n\n"
                         "Примеры:\n"
                         "• /сделка @wodyano1 Меч +15 700к\n"
                         "• /сделка @wodyano1 Меч +15 [💙1508] 700к 🔮\n"
                         "• /сделка 123456789 Мантия Тайн +15 700к\n\n"
                         "💡 Сделка создаётся сразу активной — не нужно /принять")
            return

        parsed = parse_quick_deal_args(full_args)
        if not parsed:
            send_message(vk, peer_id,
                         "❌ Не удалось распознать формат.\n\n"
                         "Используйте: /сделка @ник предмет цена\n"
                         "Пример: /сделка @wodyano1 Меч +15 700к")
            return

        buyer_id, err = resolve_user_id(vk, parsed['target'])
        if err:
            send_message(vk, peer_id, err)
            return

        if buyer_id == from_id:
            send_message(vk, peer_id, "❌ Нельзя создать сделку с самим собой")
            return

        result = await db.create_quick_deal(
            seller_id=from_id,
            buyer_id=buyer_id,
            item_name=parsed['item_name'],
            item_level=parsed['item_level'],
            item_stats=parsed['item_stats'],
            price=parsed['price']
        )

        deal_id = result['deal_id']
        price_str = f"{parsed['price'] // 1000}к 🔮" if parsed['price'] >= 1000 else f"{parsed['price']} 🔮"
        buyer_name = get_display_name(vk, buyer_id)

        msg = (f"🤝 Быстрая сделка #{deal_id} создана!\n\n"
               f"📦 Товар: {parsed['item_full']}\n"
               f"💰 Цена: {price_str}\n"
               f"👤 Продавец: {get_display_name(vk, from_id)}\n"
               f"👤 Покупатель: {buyer_name}\n\n"
               f"⚡ Сделка уже активна — не нужно /принять!\n\n"
               f"📋 Следующие шаги:\n"
               f"• Продавец: передайте предмет и перешлите сообщение от игрового бота\n"
               f"• Покупатель: передайте {price_str} и перешлите сообщение от игрового бота\n\n"
               f"💡 /отмена {deal_id} — отменить сделку")
        send_message(vk, peer_id, msg)
        increment_metric("quick_deals_created")

    elif is_cancel_cmd:
        if not args:
            send_message(vk, peer_id, "❌ Укажите ID сделки: /отмена [номер]")
            return
        try:
            deal_id = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ ID сделки должен быть числом")
            return

        result = await db.cancel_deal(deal_id, from_id)

        if not result['success']:
            send_message(vk, peer_id, f"❌ {result['error']}")
            return

        send_message(vk, peer_id,
                     f"✅ Сделка #{deal_id} отменена\n"
                     f"💡 Лот возвращён в активное состояние")
        increment_metric("deals_cancelled")

    elif is_autolot_cmd:
        if args.lower() in ["off", "выкл", "выключить", "0", "нет", "false"]:
            await db.set_user_autolot_setting(from_id, False)
            send_message(vk, peer_id,
                         "🔕 Автолот отключён\n"
                         "💡 Теперь ваши сообщения в торговом чате не будут автоматически добавляться на рынок\n"
                         "💡 Используйте /продажа для ручного добавления\n"
                         "💡 Чтобы включить снова: /автолот on")
            increment_metric("autolot_disabled")
        elif args.lower() in ["on", "вкл", "включить", "1", "да", "true", ""]:
            await db.set_user_autolot_setting(from_id, True)
            send_message(vk, peer_id,
                         "🔔 Автолот включён\n"
                         "💡 Ваши сообщения о продаже в торговом чате будут автоматически добавляться на рынок\n"
                         "💡 Чтобы отключить: /автолот off")
            increment_metric("autolot_enabled")
        else:
            current = await db.get_user_autolot_setting(from_id)
            status = "🔔 ВКЛЮЧЁН" if current else "🔕 ВЫКЛЮЧЕН"
            send_message(vk, peer_id,
                         f"📋 Автолот: {status}\n\n"
                         f"💡 /автолот on — включить\n"
                         f"💡 /автолот off — отключить")

    elif is_remove_lot_cmd:
        if not args:
            send_message(vk, peer_id, "❌ Укажите ID лота: /удалить_лот [номер]")
            return
        try:
            lot_id = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ ID лота должен быть числом")
            return

        result = await db.cancel_lot(lot_id, from_id)

        if not result['success']:
            send_message(vk, peer_id, f"❌ {result['error']}")
            return

        send_message(vk, peer_id, f"✅ Лот #{lot_id} удалён с рынка")
        increment_metric("lots_removed")

    elif is_lots_cmd:
        # Вариант 1: /лот [ID]
        if args and args.isdigit():
            try:
                lot_id = int(args)
                lot = await db.get_lot_by_id(lot_id)

                if not lot:
                    send_message(vk, peer_id, f"❌ Лот #{lot_id} не найден")
                    return

                try:
                    seller_info = vk.users.get(user_ids=lot['seller_id'], fields=['screen_name'])[0]
                    screen = seller_info.get('screen_name')
                    seller_name = f"@{screen}" if screen else f"{seller_info['first_name']} {seller_info['last_name']}".strip()
                except Exception:
                    seller_name = f"ID: {lot['seller_id']}"

                price_str = f"{lot['price'] // 1000}к 🔮" if lot['price'] >= 1000 else f"{lot['price']} 🔮"

                msg = f"📦 Лот #{lot['id']}\n\n"
                msg += f"🏷 Название: {lot['item_name']}\n"
                if lot.get('item_level'):
                    msg += f"📈 Уровень: {lot['item_level']}\n"
                if lot.get('item_stats'):
                    msg += f"📊 Характеристики: {lot['item_stats']}\n"
                msg += f"💰 Цена: {price_str}\n"
                msg += f"👤 Продавец: {seller_name}\n\n"
                msg += "💡 /купить [ID] — купить этот лот"

                send_message(vk, peer_id, msg)
                increment_metric("lot_viewed")
                return
            except ValueError:
                pass

        # Вариант 2: /лоты @ник
        if args and not args.lower() in ["все", "all", "чат", "рынок", "маркет"]:
            target_id, err = resolve_user_id(vk, args)
            if err:
                send_message(vk, peer_id, err)
                return

            if target_id != from_id:
                lots = await db.get_lots_by_seller(target_id)
                if not lots:
                    send_message(vk, peer_id, f"📭 У пользователя нет активных лотов")
                    return

                try:
                    seller_info = vk.users.get(user_ids=target_id, fields=['screen_name'])[0]
                    screen = seller_info.get('screen_name')
                    seller_name = f"@{screen}" if screen else f"{seller_info['first_name']} {seller_info['last_name']}".strip()
                except Exception:
                    seller_name = f"ID: {target_id}"

                msg = f"📦 Лоты продавца {seller_name} ({len(lots)}):\n\n"
                for lot in lots:
                    msg += f"🆔 {lot['id']} | {format_lot_display(lot)}\n"
                msg += "\n💡 /лот [ID] — подробная информация\n💡 /купить [ID] — купить лот"
                send_message(vk, peer_id, msg)
                increment_metric("seller_lots_viewed")
                return

        # Вариант 3: /лоты все
        show_all = args.lower() in ["все", "all", "чат", "рынок", "маркет", ""]

        if show_all:
            lots = await db.get_all_active_lots()
            if not lots:
                send_message(vk, peer_id, "📭 На рынке сейчас нет активных лотов.")
                return

            seller_ids = list(set(lot['seller_id'] for lot in lots))
            seller_names = {}

            if seller_ids:
                try:
                    batch_size = 500
                    for i in range(0, len(seller_ids), batch_size):
                        batch = seller_ids[i:i + batch_size]
                        users_info = vk.users.get(user_ids=batch, fields=['screen_name'])
                        for u in users_info:
                            uid = u['id']
                            screen = u.get('screen_name')
                            if screen:
                                seller_names[uid] = f"@{screen}"
                            else:
                                seller_names[uid] = f"{u['first_name']} {u['last_name']}".strip()
                except Exception as e:
                    logger.error(f"Ошибка получения имён продавцов: {e}")

            msg = f"🛒 Все лоты на рынке ({len(lots)}):\n\n"
            for lot in lots:
                price_str = f"{lot['price'] // 1000}к 🔮" if lot['price'] >= 1000 else f"{lot['price']} 🔮"
                lot_line = f"🆔 {lot['id']} | 📦 {lot['item_name']} - {price_str}"
                seller_name = seller_names.get(lot['seller_id'], f"ID: {lot['seller_id']}")
                lot_line += f"\n   👤 {seller_name}\n"
                msg += lot_line

            msg += "\n💡 /лот [ID] — подробная информация\n💡 /купить [ID] — купить лот"
            send_message(vk, peer_id, msg)
            increment_metric("market_viewed")
        else:
            # Вариант 4: /лоты — свои лоты
            lots = await db.get_active_lots(from_id)
            if not lots:
                send_message(vk, peer_id,
                             "📭 У вас нет активных лотов.\n\n"
                             "💡 /продажа [список] — выставить товары\n"
                             "💡 /сделка @ник предмет цена — быстрая сделка\n"
                             "💡 /лоты все — посмотреть рынок")
                return
            msg = "📦 Ваши активные лоты:\n\n"
            for lot in lots:
                msg += f"🆔 {lot['id']} | {format_lot_display(lot)}\n"
            msg += "\n💡 /лот [ID] — подробная информация\n💡 /купить [ID] — купить лот"
            send_message(vk, peer_id, msg)
            increment_metric("lots_viewed")

    elif is_buy_cmd:
        if not args:
            send_message(vk, peer_id, "❌ Укажите ID лота. Пример: /купить 5")
            return
        try:
            lot_id = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ ID лота должен быть числом.")
            return

        lot = await db.get_lot_by_id(lot_id)
        if not lot or lot['status'] != 'active':
            send_message(vk, peer_id, "❌ Лот не найден или уже продан.")
            return
        if lot['seller_id'] == from_id:
            send_message(vk, peer_id, "❌ Нельзя купить свой собственный лот.")
            return

        deal_id = await db.create_deal(lot['seller_id'], from_id)
        await db.link_lot_to_deal(lot_id, deal_id)

        price_str = f"{lot['price'] // 1000}к 🔮" if lot['price'] >= 1000 else f"{lot['price']} 🔮"

        msg = (f"🤝 Сделка #{deal_id} создана!\n\n"
               f"📦 Товар: {lot['item_name']} {lot['item_level']} {lot['item_stats']}\n"
               f"💰 Цена: {price_str}\n"
               f"👤 Продавец: ID {lot['seller_id']}\n"
               f"👤 Покупатель: ID {from_id}\n\n"
               f"Команды:\n"
               f"• /осмотр — проверить рейтинг (ответьте на сообщение)\n"
               f"• /принять {deal_id} — согласиться (для обеих сторон)\n"
               f"• /отмена — отменить сделку")
        send_message(vk, peer_id, msg)
        increment_metric("deals_created")

    elif is_inspect_cmd:
        target_id = None

        reply_msg = msg.get('reply_message')
        if reply_msg:
            target_id = reply_msg.get('from_id')

        if not target_id:
            if not args:
                send_message(vk, peer_id,
                             "❌ Укажите пользователя:\n"
                             "• Ответьте на сообщение командой /осмотр\n"
                             "• Или: /осмотр 123456789\n"
                             "• Или: /осмотр @wodyano1")
                return

            target_id, err = resolve_user_id(vk, args)
            if err:
                send_message(vk, peer_id, err)
                return

        if not target_id:
            send_message(vk, peer_id, "❌ Не удалось определить пользователя")
            return

        rating_msg = await get_user_rating_display(vk, target_id)
        send_message(vk, peer_id, rating_msg)
        increment_metric("users_inspected")

    elif is_accept_cmd:
        if not args:
            send_message(vk, peer_id, "❌ Укажите ID сделки. Пример: /принять 15")
            return
        try:
            deal_id = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ ID сделки должен быть числом.")
            return

        deal = await db.get_deal_by_id(deal_id)
        if not deal:
            send_message(vk, peer_id, "❌ Сделка не найдена.")
            return
        if from_id not in [deal['seller_id'], deal['buyer_id']]:
            send_message(vk, peer_id, "❌ Вы не участвуете в этой сделке.")
            return

        if deal['status'] == 'pending':
            await db.update_deal_status(deal_id, 'accepted')
            send_message(vk, peer_id,
                         f"✅ Вы подтвердили сделку #{deal_id}. Ожидается подтверждение второй стороны.\n\n"
                         f"После принятия обоими:\n"
                         f"• Продавец: /передать {deal_id}\n"
                         f"• Покупатель: /оплатить {deal_id}")
        elif deal['status'] == 'accepted':
            send_message(vk, peer_id,
                         f"⏳ Сделка #{deal_id} уже ожидает действий:\n"
                         f"• Продавец: /передать {deal_id}\n"
                         f"• Покупатель: /оплатить {deal_id}")
        else:
            send_message(vk, peer_id, f"❌ Сделка #{deal_id} уже завершена или отменена.")

    elif is_transfer_cmd:
        if not args:
            send_message(vk, peer_id, "❌ Укажите ID сделки.")
            return
        try:
            deal_id = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ ID должен быть числом.")
            return

        deal = await db.get_deal_by_id(deal_id)
        if not deal or from_id != deal['seller_id']:
            send_message(vk, peer_id, "❌ Только продавец может использовать эту команду для этой сделки.")
            return

        if deal['status'] == 'accepted':
            await db.update_deal_status(deal_id, 'transferred')
            send_message(vk, peer_id,
                         f"✅ Вы подтвердили передачу товара в сделке #{deal_id}.\n"
                         f"Ожидается оплата от покупателя: /оплатить {deal_id}")
        elif deal['status'] == 'paid':
            await db.update_deal_status(deal_id, 'completed')
            await db.update_user_rating(deal['seller_id'], True)
            await db.update_user_rating(deal['buyer_id'], True)
            send_message(vk, peer_id,
                         f"🎉 Сделка #{deal_id} успешно завершена!\n"
                         f"Товар передан, оплата получена.\n"
                         f"Ваш рейтинг обновлён.")
        else:
            send_message(vk, peer_id, f"❌ Неверный статус сделки #{deal_id} для этой команды.")

    elif is_pay_cmd:
        if not args:
            send_message(vk, peer_id, "❌ Укажите ID сделки.")
            return
        try:
            deal_id = int(args)
        except ValueError:
            send_message(vk, peer_id, "❌ ID должен быть числом.")
            return

        deal = await db.get_deal_by_id(deal_id)
        if not deal or from_id != deal['buyer_id']:
            send_message(vk, peer_id, "❌ Только покупатель может использовать эту команду для этой сделки.")
            return

        if deal['status'] == 'accepted':
            await db.update_deal_status(deal_id, 'paid')
            send_message(vk, peer_id,
                         f"✅ Вы подтвердили оплату в сделке #{deal_id}.\n"
                         f"Ожидается подтверждение передачи товара от продавца: /передать {deal_id}")
        elif deal['status'] == 'transferred':
            await db.update_deal_status(deal_id, 'completed')
            await db.update_user_rating(deal['seller_id'], True)
            await db.update_user_rating(deal['buyer_id'], True)
            send_message(vk, peer_id,
                         f"🎉 Сделка #{deal_id} успешно завершена!\n"
                         f"Товар передан, оплата получена.\n"
                         f"Ваш рейтинг обновлён.")
        else:
            send_message(vk, peer_id, f"❌ Неверный статус сделки #{deal_id} для этой команды.")

    # ========== СПРАВКА ==========
    elif is_help_cmd:
        h = ("📖 Команды гильдии:\n"
             "/добавить [текст] — внести запись (Капитан+)\n"
             "/заметки — читать летопись (Все)\n"
             "/удалить [номер] — удалить запись (Зам главы+)\n"
             "/роль [@ник или id] [ранг] — назначить ранг (Глава)\n"
             "/роли — посмотреть всех с ролями (Все)\n"
             "/мояроль — показать свой ранг\n"
             "/мут — заглушить пользователя (ответьте на сообщение)\n"
             "/мут [@ник или id] [причина] — заглушить вручную (Глава/Зам/Кардинал)\n"
             "/размут — снять заглушение (ответьте на сообщение)\n"
             "/размут [@ник или id] — снять заглушение вручную (Глава/Зам/Кардинал)\n\n"
             "🎖 Ранги: 👑 Глава → ⚔️ Зам → 📿 Кардинал → "
             "🛡️ Капитан → 🎖️ Лейтенант → 🪖 Рядовой\n\n"
             "🏰 Tower of Random:\n"
             "• Перешлите ядра — посчитаю\n"
             "• Перешлите статы — покажу классы\n"
             "• '@бот статус' — динамика профиля\n\n"
             "⚔️ Сеты брони:\n"
             "• /сетФиз, /сетМп, /сетХп, /сетМаг, /сетСт, /сетДеф\n\n"
             "🤝 Гарант сделок:\n"
             "• /продажа [список] — выставить товары\n"
             "• /сделка @ник предмет цена — быстрая сделка (автопринятие)\n"
             "• /лоты — мои товары\n"
             "• /лоты все — все лоты на рынке\n"
             "• /лоты @ник — лоты конкретного продавца\n"
             "• /лот [ID] — подробная информация о лоте\n"
             "• /купить [ID] — купить лот\n"
             "• /отмена [ID] — отменить сделку\n"
             "• /автолот [on/off] — вкл/выкл автозапись лотов из торгового чата\n"
             "• /удалить_лот [ID] — удалить свой лот с рынка\n"
             "• /осмотр — рейтинг пользователя (ответ на сообщение)\n"
             "• /принять [ID] — согласиться на сделку\n"
             "• /передать [ID] — продавец подтверждает передачу\n"
             "• /оплатить [ID] — покупатель подтверждает оплату\n"
             "• 💡 Перешлите сообщение от игрового бота — автоподтверждение!\n\n"
             "💡 Все цены в ядрах 🔮")
        send_message(vk, peer_id, h)
        increment_metric("help_shown")

    elif is_start_cmd:
        send_message(vk, peer_id, "👋 Приветствую в гильдии! Напиши /помощь для списка команд")
        increment_metric("start_shown")

    else:
        send_message(vk, peer_id, "❓ Неизвестная команда. Напиши /помощь")