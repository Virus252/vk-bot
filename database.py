import aiosqlite
import asyncio
import logging
import os
import shutil
import json
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Union
from config import (DB_PATH, BACKUP_INTERVAL_HOURS, MAX_GLOBAL_NOTES,
                    MAX_NOTE_LENGTH, STATUS_WAIT_TIMEOUT)

logger = logging.getLogger(__name__)


class Database:
    def __init__(self):
        self.db_path = DB_PATH
        self.backup_interval = BACKUP_INTERVAL_HOURS * 3600
        self._backup_task = None

    async def init(self):
        async with aiosqlite.connect(self.db_path) as db:
            # Таблица общих заметок гильдии
            await db.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    author_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    role_at_creation TEXT DEFAULT 'Private'
                )
            """)

            # Таблица ролей пользователей
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_roles (
                    user_id INTEGER PRIMARY KEY,
                    role TEXT NOT NULL DEFAULT 'Private'
                )
            """)

            # Таблица профилей
            await db.execute("""
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    data TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
            """)

            # Таблица ожидания статуса
            await db.execute("""
                CREATE TABLE IF NOT EXISTS waiting_status (
                    peer_id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    timestamp REAL NOT NULL
                )
            """)

            # === ТАБЛИЦЫ ГАРАНТА ===
            await db.execute("""
                CREATE TABLE IF NOT EXISTS deals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    seller_id INTEGER NOT NULL,
                    buyer_id INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS lots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    deal_id INTEGER,
                    seller_id INTEGER NOT NULL,
                    item_name TEXT NOT NULL,
                    item_level TEXT,
                    item_stats TEXT,
                    price INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_ratings (
                    user_id INTEGER PRIMARY KEY,
                    total_deals INTEGER DEFAULT 0,
                    successful_deals INTEGER DEFAULT 0,
                    failed_deals INTEGER DEFAULT 0,
                    rating REAL DEFAULT 5.0
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    deal_id INTEGER NOT NULL,
                    reviewer_id INTEGER NOT NULL,
                    reviewee_id INTEGER NOT NULL,
                    rating INTEGER NOT NULL,
                    comment TEXT,
                    created_at TEXT NOT NULL
                )
            """)

            # Таблица настроек автолота
            await db.execute("""
                CREATE TABLE IF NOT EXISTS autolot_settings (
                    user_id INTEGER PRIMARY KEY,
                    enabled INTEGER NOT NULL DEFAULT 1
                )
            """)

            # Таблица предложений брака
            await db.execute("""
                CREATE TABLE IF NOT EXISTS marriage_proposals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    proposer_id INTEGER NOT NULL,
                    target_id INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL
                )
            """)

            # Таблица активных браков
            await db.execute("""
                CREATE TABLE IF NOT EXISTS marriages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user1_id INTEGER NOT NULL,
                    user2_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active'
                )
            """)

            await db.commit()
            await self._migrate_notes(db)

            await db.execute("CREATE INDEX IF NOT EXISTS idx_notes_author ON notes(author_id)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_profiles_user ON profiles(user_id)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_profiles_timestamp ON profiles(timestamp)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_lots_seller ON lots(seller_id)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_deals_seller ON deals(seller_id)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_deals_buyer ON deals(buyer_id)")
            await db.commit()
            logger.info(f"✅ База данных инициализирована: {self.db_path}")

    async def _migrate_notes(self, db):
        """Перенос старой таблицы заметок (user_id) в новую (author_id)"""
        cursor = await db.execute("PRAGMA table_info(notes)")
        cols = [row[1] for row in await cursor.fetchall()]
        if "author_id" in cols or "user_id" not in cols:
            return
        logger.warning("🔄 Обнаружена старая таблица заметок — выполняю миграцию...")
        try:
            await db.execute("ALTER TABLE notes RENAME TO notes_old")
            await db.execute("""
                CREATE TABLE notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    author_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    role_at_creation TEXT DEFAULT 'Private'
                )
            """)
            await db.execute("""
                INSERT INTO notes (author_id, text, created_at, role_at_creation)
                SELECT user_id, text, created_at, 'Private' FROM notes_old
            """)
            await db.execute("DROP TABLE notes_old")
            await db.commit()
            logger.info("✅ Миграция заметок завершена")
        except Exception as e:
            logger.error(f"Ошибка миграции заметок: {e}")
            await db.rollback()

    # ==========================================
    # БЭКАПЫ
    # ==========================================
    async def start_backup_scheduler(self):
        self._backup_task = asyncio.create_task(self._backup_loop())
        logger.info(f"💾 Планировщик бэкапов запущен (интервал: {self.backup_interval}с)")

    async def _backup_loop(self):
        while True:
            try:
                await asyncio.sleep(self.backup_interval)
                await self.create_backup()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Ошибка в цикле бэкапов: {e}")

    async def create_backup(self):
        if not os.path.exists(self.db_path):
            return
        backup_dir = "backups"
        os.makedirs(backup_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(backup_dir, f"bot_data_{timestamp}.db")
        try:
            shutil.copy2(self.db_path, backup_path)
            logger.info(f"💾 Бэкап создан: {backup_path}")
            backups = sorted([f for f in os.listdir(backup_dir) if f.startswith("bot_data_")])
            if len(backups) > 10:
                for old_backup in backups[:-10]:
                    os.remove(os.path.join(backup_dir, old_backup))
                    logger.info(f"🗑 Удалён старый бэкап: {old_backup}")
        except Exception as e:
            logger.error(f"Ошибка создания бэкапа: {e}")

    # ==========================================
    # РОЛИ
    # ==========================================
    async def get_user_role(self, user_id: int) -> str:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT role FROM user_roles WHERE user_id = ?", (user_id,)
            )
            row = await cursor.fetchone()
            return row[0] if row else "Private"

    async def set_user_role(self, user_id: int, role: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO user_roles (user_id, role) VALUES (?, ?)",
                (user_id, role)
            )
            await db.commit()

    async def get_all_roles(self) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT user_id, role FROM user_roles ORDER BY role"
            )
            rows = await cursor.fetchall()
            return [{"user_id": r[0], "role": r[1]} for r in rows]

    # ==========================================
    # ОБЩИЕ ЗАМЕТКИ
    # ==========================================
    async def add_note_global(self, author_id: int, text: str, role: str) -> Union[Dict, str, None]:
        if len(text) > MAX_NOTE_LENGTH:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM notes")
            count = (await cursor.fetchone())[0]
            if count >= MAX_GLOBAL_NOTES:
                return "limit"

            created_at = datetime.now().strftime("%d.%m.%Y %H:%M")
            cursor = await db.execute(
                "INSERT INTO notes (author_id, text, created_at, role_at_creation) VALUES (?, ?, ?, ?)",
                (author_id, text, created_at, role)
            )
            note_id = cursor.lastrowid
            await db.commit()
            return {"id": note_id, "text": text, "created_at": created_at, "author_id": author_id}

    async def get_all_notes(self) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT id, author_id, text, created_at, role_at_creation FROM notes ORDER BY id DESC"
            )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "author_id": r[1], "text": r[2], "created_at": r[3], "role": r[4]}
                for r in rows
            ]

    async def get_note_by_id(self, note_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT id, author_id, text, role_at_creation FROM notes WHERE id = ?",
                (note_id,)
            )
            row = await cursor.fetchone()
            if row:
                return {"id": row[0], "author_id": row[1], "text": row[2], "role": row[3]}
            return None

    async def delete_note_global(self, note_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            await db.commit()
            return cursor.rowcount > 0

    # ==========================================
    # ПРОФИЛИ
    # ==========================================
    async def save_profile_snapshot(self, user_id: int, data: Dict, timestamp: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO profiles (user_id, data, timestamp) VALUES (?, ?, ?)",
                (user_id, json.dumps(data, ensure_ascii=False), timestamp)
            )
            await db.execute("""
                DELETE FROM profiles
                WHERE user_id = ? AND id NOT IN (
                    SELECT id FROM profiles
                    WHERE user_id = ?
                    ORDER BY timestamp DESC
                    LIMIT 10
                )
            """, (user_id, user_id))
            await db.commit()

    async def get_profile_snapshots(self, user_id: int) -> List[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT data, timestamp FROM profiles WHERE user_id = ? ORDER BY timestamp DESC LIMIT 10",
                (user_id,)
            )
            rows = await cursor.fetchall()
            return [{"data": json.loads(r[0]), "timestamp": r[1]} for r in rows]

    # ==========================================
    # ОЖИДАНИЕ СТАТУСА
    # ==========================================
    async def add_waiting_status(self, peer_id: int, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO waiting_status (peer_id, user_id, timestamp) VALUES (?, ?, ?)",
                (peer_id, user_id, time.time())
            )
            await db.commit()

    async def get_and_remove_waiting_status(self, peer_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT user_id, timestamp FROM waiting_status WHERE peer_id = ?", (peer_id,)
            )
            row = await cursor.fetchone()
            if row:
                await db.execute("DELETE FROM waiting_status WHERE peer_id = ?", (peer_id,))
                await db.commit()
                return {"user_id": row[0], "timestamp": row[1]}
            return None

    async def cleanup_waiting_states(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "DELETE FROM waiting_status WHERE ? - timestamp > ?",
                (time.time(), STATUS_WAIT_TIMEOUT)
            )
            await db.commit()

    # ==========================================
    # ГАРАНТ: ЛОТЫ
    # ==========================================
    async def create_lot(self, seller_id: int, item_name: str, item_level: str,
                         item_stats: str, price: int) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO lots (seller_id, item_name, item_level, item_stats, price, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'active', datetime('now', 'localtime'))""",
                (seller_id, item_name, item_level, item_stats, price)
            )
            await db.commit()
            return cursor.lastrowid

    async def get_active_lots(self, seller_id: int = None) -> List[Dict]:
        """Получение своих активных лотов"""
        async with aiosqlite.connect(self.db_path) as db:
            if seller_id:
                cursor = await db.execute(
                    "SELECT * FROM lots WHERE seller_id = ? AND status = 'active' ORDER BY id DESC",
                    (seller_id,)
                )
            else:
                cursor = await db.execute(
                    "SELECT * FROM lots WHERE status = 'active' ORDER BY id DESC LIMIT 30"
                )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "seller_id": r[2], "item_name": r[3],
                 "item_level": r[4], "item_stats": r[5], "price": r[6]}
                for r in rows
            ]

    async def get_all_active_lots(self) -> List[Dict]:
        """Получение всех активных лотов на рынке (кратко)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT id, seller_id, item_name, price
                   FROM lots WHERE status = 'active'
                   ORDER BY id DESC LIMIT 50"""
            )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "seller_id": r[1], "item_name": r[2], "price": r[3]}
                for r in rows
            ]

    async def get_lot_by_id(self, lot_id: int) -> Optional[Dict]:
        """Получение полного лота по ID (с характеристиками)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT * FROM lots WHERE id = ?", (lot_id,))
            row = await cursor.fetchone()
            if row:
                return {
                    "id": row[0], "deal_id": row[1], "seller_id": row[2],
                    "item_name": row[3], "item_level": row[4], "item_stats": row[5],
                    "price": row[6], "status": row[7]
                }
            return None

    async def link_lot_to_deal(self, lot_id: int, deal_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE lots SET deal_id = ?, status = 'in_deal' WHERE id = ?",
                (deal_id, lot_id)
            )
            await db.commit()

    async def get_lots_by_seller(self, seller_id: int) -> List[Dict]:
        """Получение активных лотов конкретного продавца (для /лоты @ник)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT id, item_name, item_level, item_stats, price
                   FROM lots
                   WHERE seller_id = ? AND status = 'active'
                   ORDER BY id DESC LIMIT 30""",
                (seller_id,)
            )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "item_name": r[1], "item_level": r[2],
                 "item_stats": r[3], "price": r[4]}
                for r in rows
            ]

    async def cancel_lot(self, lot_id: int, user_id: int) -> Dict:
        """Отмена лота (возврат в статус 'cancelled'). Только владелец может отменить."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM lots WHERE id = ?", (lot_id,)
            )
            row = await cursor.fetchone()
            if not row:
                return {"success": False, "error": "Лот не найден"}

            lot = {
                "id": row[0], "deal_id": row[1], "seller_id": row[2],
                "item_name": row[3], "status": row[7]
            }

            if lot['seller_id'] != user_id:
                return {"success": False, "error": "Вы можете удалять только свои лоты"}

            if lot['status'] != 'active':
                return {"success": False, "error": f"Лот уже не активен (статус: {lot['status']})"}

            await db.execute(
                "UPDATE lots SET status = 'cancelled' WHERE id = ?",
                (lot_id,)
            )
            await db.commit()

            return {"success": True, "lot": lot}

    # ==========================================
    # ГАРАНТ: СДЕЛКИ
    # ==========================================
    async def create_deal(self, seller_id: int, buyer_id: int) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO deals (seller_id, buyer_id, status, created_at)
                   VALUES (?, ?, 'pending', datetime('now', 'localtime'))""",
                (seller_id, buyer_id)
            )
            await db.commit()
            return cursor.lastrowid

    async def create_quick_deal(self, seller_id: int, buyer_id: int,
                                 item_name: str, item_level: str,
                                 item_stats: str, price: int) -> Dict:
        """
        Создание быстрой сделки одной командой.
        Сделка сразу создаётся со статусом 'accepted' (автопринятие).
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO deals (seller_id, buyer_id, status, created_at)
                   VALUES (?, ?, 'accepted', datetime('now', 'localtime'))""",
                (seller_id, buyer_id)
            )
            deal_id = cursor.lastrowid

            cursor = await db.execute(
                """INSERT INTO lots (deal_id, seller_id, item_name, item_level,
                                     item_stats, price, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'in_deal', datetime('now', 'localtime'))""",
                (deal_id, seller_id, item_name, item_level, item_stats, price)
            )
            lot_id = cursor.lastrowid

            await db.commit()
            return {"deal_id": deal_id, "lot_id": lot_id}

    async def get_deal_by_id(self, deal_id: int) -> Optional[Dict]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT * FROM deals WHERE id = ?", (deal_id,))
            row = await cursor.fetchone()
            if row:
                return {
                    "id": row[0], "seller_id": row[1], "buyer_id": row[2], "status": row[3]
                }
            return None

    async def update_deal_status(self, deal_id: int, status: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE deals SET status = ? WHERE id = ?", (status, deal_id))
            await db.commit()

    async def get_active_deals_for_seller(self, seller_id: int) -> List[Dict]:
        """Получение всех активных сделок продавца"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT * FROM deals 
                   WHERE seller_id = ? AND status IN ('pending', 'accepted')
                   ORDER BY created_at DESC""",
                (seller_id,)
            )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "seller_id": r[1], "buyer_id": r[2], "status": r[3]}
                for r in rows
            ]

    async def get_active_deals_for_buyer(self, buyer_id: int) -> List[Dict]:
        """Получение всех активных сделок покупателя"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT * FROM deals 
                   WHERE buyer_id = ? AND status IN ('pending', 'accepted', 'transferred')
                   ORDER BY created_at DESC""",
                (buyer_id,)
            )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "seller_id": r[1], "buyer_id": r[2], "status": r[3]}
                for r in rows
            ]

    async def get_deal_total_price(self, deal_id: int) -> int:
        """Получение общей стоимости сделки (сумма цен всех лотов)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT COALESCE(SUM(price), 0) FROM lots WHERE deal_id = ?",
                (deal_id,)
            )
            row = await cursor.fetchone()
            return row[0] if row else 0

    async def cancel_deal(self, deal_id: int, user_id: int) -> Dict:
        """
        Отмена сделки. Возвращает лот в статус 'active'.
        Может отменить только продавец или покупатель.
        """
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM deals WHERE id = ?", (deal_id,)
            )
            row = await cursor.fetchone()
            if not row:
                return {"success": False, "error": "Сделка не найдена"}

            deal = {
                "id": row[0], "seller_id": row[1], "buyer_id": row[2], "status": row[3]
            }

            if user_id not in [deal['seller_id'], deal['buyer_id']]:
                return {"success": False, "error": "Вы не участвуете в этой сделке"}

            if deal['status'] not in ['pending', 'accepted']:
                return {"success": False,
                        "error": f"Сделку в статусе '{deal['status']}' нельзя отменить"}

            await db.execute(
                "UPDATE lots SET deal_id = NULL, status = 'active' WHERE deal_id = ?",
                (deal_id,)
            )

            await db.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
            await db.commit()

            return {"success": True, "deal": deal}

    # ==========================================
    # ГАРАНТ: РЕЙТИНГИ
    # ==========================================
    async def get_user_rating(self, user_id: int) -> Dict:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT * FROM user_ratings WHERE user_id = ?", (user_id,)
            )
            row = await cursor.fetchone()
            if row:
                return {
                    "total_deals": row[1], "successful_deals": row[2],
                    "failed_deals": row[3], "rating": row[4]
                }
            return {"total_deals": 0, "successful_deals": 0, "failed_deals": 0, "rating": 5.0}

    async def update_user_rating(self, user_id: int, success: bool):
        async with aiosqlite.connect(self.db_path) as db:
            current = await self.get_user_rating(user_id)
            new_total = current['total_deals'] + 1
            new_success = current['successful_deals'] + (1 if success else 0)
            new_failed = current['failed_deals'] + (0 if success else 1)
            new_rating = current['rating'] + (0.1 if success else -0.3)
            new_rating = max(1.0, min(5.0, new_rating))
            await db.execute(
                """INSERT OR REPLACE INTO user_ratings
                   (user_id, total_deals, successful_deals, failed_deals, rating)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, new_total, new_success, new_failed, new_rating)
            )
            await db.commit()

    # ==========================================
    # АВТОЛОТ (настройки пользователей)
    # ==========================================
    async def get_user_autolot_setting(self, user_id: int) -> bool:
        """Получение настройки автолота для пользователя (по умолчанию True)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT enabled FROM autolot_settings WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            return bool(row[0]) if row else True  # По умолчанию включено

    async def set_user_autolot_setting(self, user_id: int, enabled: bool):
        """Установка настройки автолота для пользователя"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO autolot_settings (user_id, enabled) VALUES (?, ?)",
                (user_id, 1 if enabled else 0)
            )
            await db.commit()

    # ==========================================
    # БРАК
    # ==========================================
    async def create_marriage_proposal(self, proposer_id: int, target_id: int) -> int:
        """Создание предложения брака. Возвращает ID предложения."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO marriage_proposals (proposer_id, target_id, status, created_at)
                   VALUES (?, ?, 'pending', datetime('now', 'localtime'))""",
                (proposer_id, target_id)
            )
            await db.commit()
            return cursor.lastrowid

    async def get_marriage_proposal(self, proposal_id: int) -> Optional[Dict]:
        """Получение предложения брака по ID"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT id, proposer_id, target_id, status FROM marriage_proposals WHERE id = ?",
                (proposal_id,)
            )
            row = await cursor.fetchone()
            if row:
                return {"id": row[0], "proposer_id": row[1], "target_id": row[2], "status": row[3]}
            return None

    async def update_proposal_status(self, proposal_id: int, status: str):
        """Обновление статуса предложения (accepted/rejected)"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE marriage_proposals SET status = ? WHERE id = ?",
                (status, proposal_id)
            )
            await db.commit()

    async def create_marriage(self, user1_id: int, user2_id: int) -> bool:
        """Создание брака. Возвращает True если успешно."""
        async with aiosqlite.connect(self.db_path) as db:
            # Проверяем, нет ли уже активных браков
            for uid in [user1_id, user2_id]:
                cursor = await db.execute(
                    "SELECT id FROM marriages WHERE (user1_id = ? OR user2_id = ?) AND status = 'active'",
                    (uid, uid)
                )
                if await cursor.fetchone():
                    return False

            created_at = datetime.now().strftime("%d.%m.%Y %H:%M")
            await db.execute(
                "INSERT INTO marriages (user1_id, user2_id, created_at, status) VALUES (?, ?, ?, 'active')",
                (user1_id, user2_id, created_at)
            )
            await db.commit()
            return True

    async def get_user_marriage(self, user_id: int) -> Optional[Dict]:
        """Получение информации о браке пользователя"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT id, user1_id, user2_id, created_at 
                   FROM marriages 
                   WHERE (user1_id = ? OR user2_id = ?) AND status = 'active'""",
                (user_id, user_id)
            )
            row = await cursor.fetchone()
            if row:
                partner_id = row[2] if row[1] == user_id else row[1]
                return {"id": row[0], "partner_id": partner_id, "created_at": row[3]}
            return None

    async def get_all_active_marriages(self) -> List[Dict]:
        """Получение списка всех активных браков"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT id, user1_id, user2_id, created_at FROM marriages WHERE status = 'active'"
            )
            rows = await cursor.fetchall()
            return [
                {"id": r[0], "user1_id": r[1], "user2_id": r[2], "created_at": r[3]}
                for r in rows
            ]

    # ==========================================
    # НЕАКТИВ (последний статус)
    # ==========================================
    async def get_user_last_status_date(self, user_id: int) -> Optional[str]:
        """Получение даты последнего показа статуса пользователем (ISO формат)"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT timestamp FROM profiles 
                   WHERE user_id = ? 
                   ORDER BY timestamp DESC LIMIT 1""",
                (user_id,)
            )
            row = await cursor.fetchone()
            return row[0] if row else None

    async def get_all_users_with_last_status(self) -> List[Dict]:
        """Получение всех пользователей с датой последнего статуса"""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT user_id, MAX(timestamp) as last_ts 
                   FROM profiles 
                   GROUP BY user_id 
                   ORDER BY last_ts DESC"""
            )
            rows = await cursor.fetchall()
            return [{"user_id": r[0], "last_status": r[1]} for r in rows]

    # ==========================================
    # ЗАКРЫТИЕ БД
    # ==========================================
    async def close(self):
        if self._backup_task:
            self._backup_task.cancel()
            try:
                await self._backup_task
            except asyncio.CancelledError:
                pass
        logger.info("🔒 База данных закрыта")


db = Database()