import asyncio
import logging
from datetime import datetime
import pytz
from config import EVENT_CHAT_ID, EVENT_SCHEDULE

logger = logging.getLogger(__name__)

MOSCOW_TZ = pytz.timezone('Europe/Moscow')


class EventScheduler:
    def __init__(self, vk):
        self.vk = vk
        self.running = False
        self._task = None
        self._last_sent = {}

    async def start(self):
        if EVENT_CHAT_ID == 0:
            logger.warning("⚠️ EVENT_CHAT_ID не установлен в .env — уведомления о событиях отключены")
            return

        self.running = True
        self._task = asyncio.create_task(self._schedule_loop())
        logger.info(f"📅 Планировщик событий запущен (чат: {EVENT_CHAT_ID})")

    async def stop(self):
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("📅 Планировщик событий остановлен")

    async def _schedule_loop(self):
        while self.running:
            try:
                now = datetime.now(MOSCOW_TZ)

                for event_name, event_data in EVENT_SCHEDULE.items():
                    await self._check_event(event_name, event_data, now)

                await asyncio.sleep(30)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Ошибка в планировщике событий: {e}", exc_info=True)
                await asyncio.sleep(60)

    async def _check_event(self, event_name: str, event_data: dict, now: datetime):
        if "days" in event_data:
            target_days = event_data["days"]
        else:
            target_days = [event_data["day"]]

        target_hour = event_data["hour"]
        target_minute = event_data["minute"]

        if (now.weekday() in target_days and
            now.hour == target_hour and
            now.minute == target_minute):

            time_key = f"{event_name}_{now.date()}_{now.hour}:{now.minute}"
            if time_key in self._last_sent:
                return

            await self._send_event_notification(event_name, event_data["text"])
            self._last_sent[time_key] = True
            self._cleanup_old_records(now)

    async def _send_event_notification(self, event_name: str, text: str):
        try:
            message = f"@all\n\n{text}"

            self.vk.messages.send(
                peer_id=EVENT_CHAT_ID,
                message=message,
                random_id=0
            )

            logger.info(f"✅ Отправлено уведомление о событии: {event_name}")

        except Exception as e:
            logger.error(f"Ошибка отправки уведомления {event_name}: {e}")

    def _cleanup_old_records(self, now: datetime):
        keys_to_remove = []
        for key in self._last_sent.keys():
            parts = key.split('_')
            if len(parts) >= 3:
                try:
                    date_str = parts[1]
                    time_str = parts[2]
                    record_date = datetime.strptime(f"{date_str}_{time_str}", "%Y-%m-%d_%H:%M")
                    record_date = MOSCOW_TZ.localize(record_date)

                    if (now - record_date).days > 1:
                        keys_to_remove.append(key)
                except ValueError:
                    continue

        for key in keys_to_remove:
            del self._last_sent[key]


scheduler = None


def init_scheduler(vk):
    global scheduler
    scheduler = EventScheduler(vk)
    return scheduler