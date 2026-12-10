import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from django.core.management.base import BaseCommand, CommandError

class Command(BaseCommand):
    help = 'Decrypt and validate a backup; optionally extract into a NEW private directory for restore.'
    def add_arguments(self, parser):
        parser.add_argument('backup')
        parser.add_argument('--extract-to')
    def handle(self, *args, **options):
        try:
            raw = Fernet(os.environ.get('BACKUP_ENCRYPTION_KEY', '').encode()).decrypt(Path(options['backup']).read_bytes())
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                manifest = json.loads(archive.read('manifest.json'))
                if set(archive.namelist()) != set(manifest) | {'manifest.json'}:
                    raise ValueError('Unexpected archive entries')
                for name, digest in manifest.items():
                    if name.startswith(('/', '\\')) or '\\' in name or ':' in name or '..' in Path(name).parts:
                        raise ValueError('Unsafe archive path')
                    if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                        raise ValueError('Hash mismatch')
                json.loads(archive.read('database.json'))
                if options['extract_to']:
                    dest = Path(options['extract_to']).resolve()
                    if dest.exists():
                        raise ValueError('Extraction directory must not exist')
                    dest.mkdir(parents=True)
                    archive.extractall(dest)
        except (InvalidToken, ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
            raise CommandError('Backup verification failed; check key, archive and destination.') from exc
        self.stdout.write(f'Verified encrypted backup: {len(manifest)} entries.')
