"""Create a recoverable SQLite copy or PostgreSQL dump."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

source = os.environ.get('BASKET_DB', 'basket.sqlite3')
target_dir = Path(os.environ.get('BASKET_BACKUP_DIR', 'backups'))
target_dir.mkdir(parents=True, exist_ok=True)
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
if source.startswith(('postgresql://', 'postgres://')):
    target = target_dir / f'basket-lane-{stamp}.sql'
    subprocess.run(['pg_dump', '--no-owner', '--no-privileges', source, '-f', str(target)], check=True)
else:
    target = target_dir / f'basket-lane-{stamp}.sqlite3'
    shutil.copy2(source, target)
print(target)
