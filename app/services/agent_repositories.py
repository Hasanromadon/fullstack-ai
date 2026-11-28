"""Repository layer dan model domain untuk data eksternal Agen (Order & Inventory)."""

import sqlite3
import logging
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, Optional
from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class OrderRecord:
    order_id: str
    status: str
    courier: Optional[str] = None
    estimated_arrival: Optional[str] = None
    details: Optional[str] = None


@dataclass
class InventoryItem:
    sku: str
    name: str
    stock: int
    warehouse: str
    unit_price: float


class BaseOrderRepository:
    def find_by_id(self, order_id: str) -> Optional[OrderRecord]:
        raise NotImplementedError


class InMemoryOrderRepository(BaseOrderRepository):
    """Repositori pesanan in-memory (thread-safe) untuk data simulasi."""
    def __init__(self, initial_data: Optional[Dict[str, OrderRecord]] = None):
        self._data: Dict[str, OrderRecord] = initial_data or {
            "ORD-101": OrderRecord(
                order_id="ORD-101",
                status="Sedang Dikirim kurir JNE",
                courier="JNE",
                estimated_arrival="Besok sore"
            ),
            "ORD-102": OrderRecord(
                order_id="ORD-102",
                status="Selesai",
                courier="Internal",
                details="Diterima oleh Satpam pada 18 Nov 2026"
            ),
            "ORD-103": OrderRecord(
                order_id="ORD-103",
                status="Pembayaran Sedang Diverifikasi oleh Bank"
            )
        }

    def find_by_id(self, order_id: str) -> Optional[OrderRecord]:
        return self._data.get(order_id.strip().upper())


class BaseInventoryRepository:
    def find_by_sku(self, sku: str) -> Optional[InventoryItem]:
        raise NotImplementedError


class InMemoryInventoryRepository(BaseInventoryRepository):
    """Repositori stok in-memory (thread-safe) untuk data simulasi."""
    def __init__(self, initial_data: Optional[Dict[str, InventoryItem]] = None):
        self._data: Dict[str, InventoryItem] = initial_data or {
            "LAPTOP-M5": InventoryItem(
                sku="LAPTOP-M5",
                name="Laptop M5 Workstation",
                stock=14,
                warehouse="Gudang Jakarta",
                unit_price=21999000.0
            ),
            "MOUSE-BT": InventoryItem(
                sku="MOUSE-BT",
                name="Wireless Bluetooth Mouse",
                stock=120,
                warehouse="Gudang Surabaya",
                unit_price=350000.0
            ),
            "KB-MECH": InventoryItem(
                sku="KB-MECH",
                name="Mechanical Keyboard RGB",
                stock=0,
                warehouse="Gudang Jakarta",
                unit_price=1250000.0
            )
        }

    def find_by_sku(self, sku: str) -> Optional[InventoryItem]:
        return self._data.get(sku.strip().upper())


class SqliteOrderRepository(BaseOrderRepository):
    """Production SQLite Persistent Order Repository."""
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.SQLITE_DB_PATH
        self._shared_conn: Optional[sqlite3.Connection] = None
        if self.db_path == ":memory:":
            self._shared_conn = sqlite3.connect(":memory:")
            self._shared_conn.row_factory = sqlite3.Row
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self._shared_conn is not None:
            return self._shared_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = self._get_connection()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                courier TEXT,
                estimated_arrival TEXT,
                details TEXT
            )
        """)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM orders")
        if cur.fetchone()[0] == 0:
            conn.executemany("""
                INSERT INTO orders (order_id, status, courier, estimated_arrival, details)
                VALUES (?, ?, ?, ?, ?)
            """, [
                ("ORD-101", "Sedang Dikirim kurir JNE", "JNE", "Besok sore", None),
                ("ORD-102", "Selesai", "Internal", None, "Diterima oleh Satpam pada 18 Nov 2026"),
                ("ORD-103", "Pembayaran Sedang Diverifikasi oleh Bank", None, None, None)
            ])
            conn.commit()
        if self._shared_conn is None:
            conn.close()

    def find_by_id(self, order_id: str) -> Optional[OrderRecord]:
        clean_id = order_id.strip().upper()
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT order_id, status, courier, estimated_arrival, details FROM orders WHERE order_id = ?", (clean_id,))
            row = cur.fetchone()
            if row:
                return OrderRecord(
                    order_id=row["order_id"],
                    status=row["status"],
                    courier=row["courier"],
                    estimated_arrival=row["estimated_arrival"],
                    details=row["details"]
                )
            return None
        finally:
            if self._shared_conn is None:
                conn.close()


class SqliteInventoryRepository(BaseInventoryRepository):
    """Production SQLite Persistent Inventory Repository."""
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.SQLITE_DB_PATH
        self._shared_conn: Optional[sqlite3.Connection] = None
        if self.db_path == ":memory:":
            self._shared_conn = sqlite3.connect(":memory:")
            self._shared_conn.row_factory = sqlite3.Row
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        if self._shared_conn is not None:
            return self._shared_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = self._get_connection()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                sku TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                stock INTEGER NOT NULL,
                warehouse TEXT NOT NULL,
                unit_price REAL NOT NULL
            )
        """)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM inventory")
        if cur.fetchone()[0] == 0:
            conn.executemany("""
                INSERT INTO inventory (sku, name, stock, warehouse, unit_price)
                VALUES (?, ?, ?, ?, ?)
            """, [
                ("LAPTOP-M5", "Laptop M5 Workstation", 14, "Gudang Jakarta", 21999000.0),
                ("MOUSE-BT", "Wireless Bluetooth Mouse", 120, "Gudang Surabaya", 350000.0),
                ("KB-MECH", "Mechanical Keyboard RGB", 0, "Gudang Jakarta", 1250000.0)
            ])
            conn.commit()
        if self._shared_conn is None:
            conn.close()

    def find_by_sku(self, sku: str) -> Optional[InventoryItem]:
        clean_sku = sku.strip().upper()
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT sku, name, stock, warehouse, unit_price FROM inventory WHERE sku = ?", (clean_sku,))
            row = cur.fetchone()
            if row:
                return InventoryItem(
                    sku=row["sku"],
                    name=row["name"],
                    stock=row["stock"],
                    warehouse=row["warehouse"],
                    unit_price=row["unit_price"]
                )
            return None
        finally:
            if self._shared_conn is None:
                conn.close()


def create_order_repository() -> BaseOrderRepository:
    if settings.USE_SQLITE_REPOSITORIES:
        try:
            return SqliteOrderRepository()
        except Exception as e:
            logger.warning(f"Fallback to InMemoryOrderRepository: {e}")
    return InMemoryOrderRepository()


def create_inventory_repository() -> BaseInventoryRepository:
    if settings.USE_SQLITE_REPOSITORIES:
        try:
            return SqliteInventoryRepository()
        except Exception as e:
            logger.warning(f"Fallback to InMemoryInventoryRepository: {e}")
    return InMemoryInventoryRepository()


# Inisialisasi Repository Layer default
order_repo: BaseOrderRepository = create_order_repository()
inventory_repo: BaseInventoryRepository = create_inventory_repository()
