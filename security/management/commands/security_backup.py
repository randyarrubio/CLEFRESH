import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

class Command(BaseCommand):
    help = 'Create an encrypted database/media backup. Quiesce writes for a consistent media snapshot.'
    def add_arguments(self, parser):
        parser.add_argument('destination')
    def handle(self, *args, **options):
        key = os.environ.get('BACKUP_ENCRYPTION_KEY', '')
        try:
            cipher = Fernet(key.encode())
        except (ValueError, TypeError):
            raise CommandError('Set BACKUP_ENCRYPTION_KEY to a valid Fernet key kept separately from backups.')
        target = Path(options['destination']).resolve()
        media = Path(settings.MEDIA_ROOT).resolve()
        if target == media or media in target.parents:
            raise CommandError('Backup destination must be outside publicly served media.')
        if target.exists():
            raise CommandError('Destination already exists; refusing to overwrite.')
        fixture = io.StringIO()
        with transaction.atomic():
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            call_command('dumpdata', exclude=['sessions', 'contenttypes', 'auth.permission', 'security.loginchallenge'],
                         natural_foreign=True, stdout=fixture)
        payload = io.BytesIO()
        hashes = {}
        with zipfile.ZipFile(payload, 'w', zipfile.ZIP_DEFLATED) as archive:
            data = fixture.getvalue().encode()
            archive.writestr('database.json', data)
            hashes['database.json'] = hashlib.sha256(data).hexdigest()
            if media.exists():
                for path in sorted(media.rglob('*')):
                    if path.is_file() and not path.is_symlink():
                        resolved = path.resolve()
                        if media not in resolved.parents:
                            continue
                        name = 'media/' + path.relative_to(media).as_posix()
                        data = path.read_bytes()
                        archive.writestr(name, data)
                        hashes[name] = hashlib.sha256(data).hexdigest()
            archive.writestr('manifest.json', json.dumps(hashes))
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(cipher.encrypt(payload.getvalue()))
        self.stdout.write(f'Encrypted backup created: {len(hashes)} entries. Store its key separately.')
