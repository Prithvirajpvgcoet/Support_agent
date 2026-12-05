"""SQLite repository for the local platform. Each operation owns its connection."""
import hashlib
import copy
import hmac
import json
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from data.generate import make

ROOT = Path(__file__).resolve().parents[1]


def uid():
    return uuid.uuid4().hex


def credential(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return salt + ':' + digest.hex()


def matches(password, stored):
    return ':' in stored and hmac.compare_digest(credential(password, stored.split(':')[0]), stored)


class Database:
    def __init__(self, path):
        self.path = str(path)
        self._backend = None
        if self.path.startswith(('postgresql://', 'postgres://')):
            from backend.infrastructure.database.postgres import PostgresDatabase
            self._backend = PostgresDatabase(self.path)

    @contextmanager
    def connect(self, write=False):
        if self._backend:
            with self._backend.connect(write) as connection:
                yield connection
            return
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        finally:
            db.close()

    def initialize(self):
        if self._backend:
            self._backend.initialize()
            return
        with self.connect(True) as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == 0:
                db.executescript((ROOT/'backend/migrations/001_store.sql').read_text())
                version = 1
            if version == 1:
                db.executescript((ROOT/'backend/migrations/002_staff_assistant.sql').read_text())
                version = 2
            if version == 2:
                db.executescript((ROOT/'backend/migrations/003_refund_alerts.sql').read_text())
                version = 3
            if version == 3:
                db.executescript((ROOT/'backend/migrations/004_rbac.sql').read_text())
                version = 4
            if version == 4:
                db.executescript((ROOT/'backend/migrations/005_phase1_indexes.sql').read_text())
                version = 5
            if version == 5:
                db.executescript((ROOT/'backend/migrations/006_alert_reliability.sql').read_text())
                version = 6
            if version == 6:
                db.executescript((ROOT/'backend/migrations/007_staff_operations.sql').read_text())
                version = 7
            if version == 7:
                db.executescript((ROOT/'backend/migrations/008_assistant_governance.sql').read_text())

    def seed(self, password):
        with self.connect(True) as db:
            demo = json.loads((ROOT/'tests/my_conversations.json').read_text())
            for order_id,changes in [('BL-10004',{'delivered_date':'2026-08-01'}),
                                     ('BL-10005',{'amount_paid':2500})]:
                order=copy.deepcopy(demo['orders'][0])
                order.update(order_id=order_id,**changes)
                order['items'][0]['price']=order['amount_paid']
                order['order_date']=order['delivered_date']
                order['tracking']=[{'date':order['delivered_date'],'event':'Delivered'}]
                demo['orders'].append(order)
            cache = (Path(self.path).resolve().parent/'basket-seed'
                     if not self._backend else ROOT/'basket-seed')
            orders, policy = cache/'orders.json', cache/'policy.json'
            if not orders.exists() or not policy.exists():
                make('basket-demo@example.com', cache)
            catalogs = [(demo['orders'], demo['policy']), (json.loads(orders.read_text(encoding='utf8')), json.loads(policy.read_text()))]
            for records, rules in catalogs:
                for order in records:
                    email = order['customer_email']
                    db.execute('INSERT INTO customers(id,name,email,city,credential) VALUES(?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET credential=excluded.credential',
                               (email, order.get('customer_name',email), email, order.get('city'), credential(password) if email=='test.one@example.com' else '!'))
                    inserted = db.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                                          (order['order_id'],email,order['amount_paid'],'paid',order['status'],json.dumps(order),json.dumps(rules)))
                    if inserted.rowcount:
                        db.executemany('INSERT INTO order_items VALUES(?,?,?,?)', [(order['order_id'],i['item'],i['qty'],i['price']) for i in order['items']])
            db.execute("INSERT INTO customers(id,name,email,credential,role) VALUES(?,?,?,?,'staff') ON CONFLICT(id) DO UPDATE SET credential=excluded.credential,role='staff'",
                       ('staff','Support','staff@example.com',credential(password)))
            db.execute("INSERT INTO staff_roles(staff_id,role) VALUES(?,?) ON CONFLICT DO NOTHING",
                       ('staff', 'support_agent'))

    def close(self):
        if self._backend:
            self._backend.close()
