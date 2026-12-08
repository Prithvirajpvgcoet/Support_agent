"""Start the database-backed website from the repository root."""
import argparse
import logging
import os
import signal
from getpass import getpass
from http.server import ThreadingHTTPServer

from backend.database import Database, ROOT
from backend.http import PlatformHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--host', default=os.environ.get('BASKET_HOST', '127.0.0.1'))
    parser.add_argument('--db', default=os.environ.get('BASKET_DB', str(ROOT / 'basket.sqlite3')))
    parser.add_argument('--seed', action='store_true', help='Install synthetic catalog and local demo accounts')
    parser.add_argument('--demo', action='store_true', help='Populate rich sample orders, conversations, escalations, and refund alerts')
    parser.add_argument('--engine', choices=['auto', 'native', 'langgraph'], default='auto')
    args = parser.parse_args()
    if args.engine == 'langgraph':
        from langgraph.graph import StateGraph

    database = Database(args.db)
    database.initialize()
    if args.seed or args.demo:
        password = os.environ.get('BASKET_DEMO_PASSWORD') or getpass('Choose demo account password (12+ characters): ')
        if len(password) < 12:
            parser.error('Use at least 12 characters')
        database.seed(password)
        if args.demo:
            database.seed_demo_activity(password)

    logging.basicConfig(level=logging.INFO, format='%(message)s')
    server = ThreadingHTTPServer((args.host, args.port), PlatformHandler)
    server.database, server.engine = database, args.engine
    print(f'Basket Lane: http://127.0.0.1:{server.server_port}', flush=True)
    print('Database-backed local support desk. Ctrl+C stops the server.', flush=True)
    def stop(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        database.close()


if __name__ == '__main__':
    main()
