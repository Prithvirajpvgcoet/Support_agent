"""Seed the local database with rich dummy orders, conversations, escalations, alerts, and notifications."""
import argparse
import os
import sys
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.database import Database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default=os.environ.get('BASKET_DB', str(ROOT / 'basket.sqlite3')))
    parser.add_argument('--password', default=os.environ.get('BASKET_DEMO_PASSWORD', ''))
    args = parser.parse_args()

    password = args.password or getpass('Demo password (12+ characters): ')
    if len(password) < 12:
        parser.error('Use at least 12 characters')

    database = Database(args.db)
    database.initialize()
    database.seed(password)
    database.seed_demo_activity(password)
    with database.connect() as db:
        counts = {
            'customers': db.execute('SELECT count(*) FROM customers').fetchone()[0],
            'orders': db.execute('SELECT count(*) FROM orders').fetchone()[0],
            'conversations': db.execute('SELECT count(*) FROM conversations').fetchone()[0],
            'messages': db.execute('SELECT count(*) FROM messages').fetchone()[0],
            'refund_requests': db.execute('SELECT count(*) FROM refund_requests').fetchone()[0],
            'refund_alerts': db.execute('SELECT count(*) FROM refund_alerts').fetchone()[0],
            'escalations': db.execute('SELECT count(*) FROM escalations').fetchone()[0],
            'notifications': db.execute('SELECT count(*) FROM notifications').fetchone()[0],
        }
    database.close()
    print('Seeded demo database:', args.db)
    for key, total in counts.items():
        print(f'  {key}: {total}')


if __name__ == '__main__':
    main()
