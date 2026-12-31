import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict
import pytz
from config import EVENT_CHAT_ID, EVENT_SCHEDULE

logger = logging.getLogger(__name__)

MOSCOW_TZ = pytz.timezone('Europe/Moscow')


class EventScheduler:
    def __init__(self, vk):
        self.vk = vk
        self.running = False
        self._task = None
        self._last_sent = {}  # Защита от повторной отправки
        self._total_sent = 0  # Счётчик отправленных уведомлений
        self._chat_accessible = False  # Флаг доступности чата

    async def start(self):
        """Запуск планировщика событий"""
        logger.info(f"📅 Инициализация планировщика событий...")
        logger.info(f"📅 EVENT_CHAT_ID из .env: {EVENT_CHAT_ID}")
        logger.info(f"📅 Загружено событий в расписании: {len(EVENT_SCHEDULE)}")

        for name, data in EVENT_SCHEDULE.items():
            if "days" in data:
                days_str = ", ".join(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][d] for d in data["days"])
            else:
                days_str = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][data["day"]]
            logger.info(f"📅   • {name}: {days_str} {data['hour']:02d}:{data['minute']:02d} МСК")

        if EVENT_CHAT_ID == 0:
            logger.warning("⚠️ EVENT_CHAT_ID не установлен в .env (равен 0) — уведомления отключены!")
            logger.warning("⚠️ Добавьте в .env строку: EVENT_CHAT_ID=2000000XXX")
            return

        # Проверяем доступность чата (опционально — не блокирует запуск)
        try:
            bot_info = self.vk.groups.getById()[0]
            bot_id = bot_info['id']
            members = self.vk.messages.getConversationMembers(
                peer_id=EVENT_CHAT_ID,
                fields=['profile']
            )
            bot_in_chat = any(
                m.get('member_id') == -bot_id
                for m in members.get('items', [])
            )
            if bot_in_chat:
                logger.info(f"✅ Бот успешно находится в чате {EVENT_CHAT_ID}")
                self._chat_accessible = True
            else:
                logger.warning(f"⚠️ Бот НЕ найден в списке участников чата {EVENT_CHAT_ID}")
                logger.warning(f"⚠️ Уведомления могут не отправляться. Проверьте права бота в беседе.")
                self._chat_accessible = False
        except Exception as e:
            # Ошибка проверки — НЕ блокируем запуск!
            logger.warning(f"⚠️ Не удалось проверить чат {EVENT_CHAT_ID}: {e}")
            logger.warning(f"⚠️ Продолжаем работу — уведомления будут отправляться по расписанию.")
            logger.warning(f"💡 Если уведомления не приходят — проверьте:")
            logger.warning(f"   • Бот добавлен в чат как участник")
            logger.warning(f"   • У бота есть право 'Просматривать информацию о беседе'")
            logger.warning(f"   • ID чата указан верно")
            self._chat_accessible = False

        self.running = True
        self._task = asyncio.create_task(self._schedule_loop())
        logger.info(f"📅 Планировщик событий ЗАПУЩЕН (чат: {EVENT_CHAT_ID})")

    async def stop(self):
        """Остановка планировщика"""
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info(f"📅 Планировщик событий остановлен. Всего отправлено: {self._total_sent}")

    async def _schedule_loop(self):
        """Основной цикл планировщика"""
        logger.info("📅 Цикл проверки расписания запущен")
        check_count = 0

        while self.running:
            try:
                now = datetime.now(MOSCOW_TZ)
                check_count += 1

                # Логируем каждые 10 проверок (примерно каждые 2.5 минуты)
                if check_count % 10 == 0:
                    logger.info(f"📅 Проверка #{check_count} | Текущее время МСК: {now.strftime('%d.%m.%Y %H:%M:%S')} ({['Пн','Вт','Ср','Чт','Пт','Сб','Вс'][now.weekday()]})")

                # Проверяем каждое событие
                for event_name, event_data in EVENT_SCHEDULE.items():
                    await self._check_event(event_name, event_data, now)

                # Ждём 15 секунд перед следующей проверкой
                await asyncio.sleep(15)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"❌ Ошибка в планировщике событий: {e}", exc_info=True)
                await asyncio.sleep(60)

    async def _check_event(self, event_name: str, event_data: dict, now: datetime):
        """Проверка, нужно ли отправить уведомление о событии"""
        if "days" in event_data:
            target_days = event_data["days"]
        else:
            target_days = [event_data["day"]]

        target_hour = event_data["hour"]
        target_minute = event_data["minute"]

        # Проверяем совпадение времени
        if (now.weekday() in target_days and
            now.hour == target_hour and
            now.minute == target_minute):

            # Защита от повторной отправки в ту же минуту
            time_key = f"{event_name}_{now.strftime('%Y-%m-%d_%H:%M')}"
            if time_key in self._last_sent:
                return

            logger.info(f"🎯 НАЙДЕНО СОВПАДЕНИЕ! Отправка: {event_name}")

            # Отправляем уведомление
            success = await self._send_event_notification(event_name, event_data["text"])

            if success:
                self._last_sent[time_key] = True
                self._total_sent += 1
                self._cleanup_old_records(now)

    async def _send_event_notification(self, event_name: str, text: str) -> bool:
        """Отправка уведомления о событии с @all. Возвращает True при успехе."""
        try:
            message = f"@all\n\n{text}"

            self.vk.messages.send(
                peer_id=EVENT_CHAT_ID,
                message=message,
                random_id=0
            )

            logger.info(f"✅ УСПЕШНО отправлено уведомление: {event_name}")
            self._chat_accessible = True  # Если отправка прошла — чат доступен
            return True

        except Exception as e:
            logger.error(f"❌ ОШИБКА отправки уведомления {event_name}: {e}")
            self._chat_accessible = False
            return False

    async def send_test_notification(self, event_name: str = None) -> Dict:
        """Отправка тестового уведомления (для отладки)"""
        if EVENT_CHAT_ID == 0:
            return {"success": False, "error": "EVENT_CHAT_ID не установлен в .env"}

        if event_name and event_name in EVENT_SCHEDULE:
            text = EVENT_SCHEDULE[event_name]["text"]
        else:
            text = "🧪 Это тестовое уведомление от планировщика событий.\n\nЕсли вы видите это сообщение — значит, автоуведомления работают корректно!"

        try:
            message = f"@all\n\n{text}"
            self.vk.messages.send(
                peer_id=EVENT_CHAT_ID,
                message=message,
                random_id=0
            )
            self._total_sent += 1
            self._chat_accessible = True
            return {"success": True, "message": f"✅ Тестовое уведомление отправлено в чат {EVENT_CHAT_ID}"}
        except Exception as e:
            self._chat_accessible = False
            return {"success": False, "error": str(e)}

    def get_status(self) -> Dict:
        """Получение статуса планировщика"""
        now = datetime.now(MOSCOW_TZ)

        # Находим следующее событие
        next_event = None
        min_minutes_until = float('inf')

        for event_name, event_data in EVENT_SCHEDULE.items():
            if "days" in event_data:
                target_days = event_data["days"]
            else:
                target_days = [event_data["day"]]

            target_hour = event_data["hour"]
            target_minute = event_data["minute"]

            # Перебираем ближайшие 8 дней
            for days_ahead in range(8):
                check_date = now.date() + timedelta(days=days_ahead)
                if check_date.weekday() not in target_days:
                    continue

                check_datetime = MOSCOW_TZ.localize(
                    datetime(check_date.year, check_date.month, check_date.day,
                             target_hour, target_minute)
                )

                if check_datetime > now:
                    minutes_until = int((check_datetime - now).total_seconds() / 60)
                    if minutes_until < min_minutes_until:
                        min_minutes_until = minutes_until
                        next_event = {
                            "name": event_name,
                            "time": check_datetime.strftime("%d.%m.%Y %H:%M"),
                            "weekday": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][check_date.weekday()],
                            "minutes_until": minutes_until
                        }
                    break

        return {
            "running": self.running,
            "chat_id": EVENT_CHAT_ID,
            "chat_accessible": self._chat_accessible,
            "total_sent": self._total_sent,
            "current_time_msk": now.strftime("%d.%m.%Y %H:%M:%S"),
            "current_weekday": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][now.weekday()],
            "next_event": next_event,
            "scheduled_events": len(EVENT_SCHEDULE)
        }

    def _cleanup_old_records(self, now: datetime):
        """Очистка старых записей из _last_sent"""
        keys_to_remove = []
        for key in self._last_sent.keys():
            parts = key.rsplit('_', 1)
            if len(parts) == 2:
                try:
                    date_time_str = parts[1]
                    record_date = datetime.strptime(date_time_str, "%Y-%m-%d_%H:%M")
                    record_date = MOSCOW_TZ.localize(record_date)

                    if (now - record_date).days > 1:
                        keys_to_remove.append(key)
                except ValueError:
                    continue

        for key in keys_to_remove:
            del self._last_sent[key]


scheduler = None


def init_scheduler(vk):
    """Инициализация планировщика"""
    global scheduler
    scheduler = EventScheduler(vk)
    return scheduler


def get_scheduler():
    """Получение экземпляра планировщика"""
    return scheduler