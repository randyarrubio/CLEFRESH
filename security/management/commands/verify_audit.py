import hmac
from django.core.management.base import BaseCommand, CommandError
from security.models import AuditEvent

class Command(BaseCommand):
    help = 'Verify signed audit content (does not prove absence of deleted rows).'
    def handle(self, *args, **options):
        count = 0
        for event in AuditEvent.objects.iterator():
            if not hmac.compare_digest(event.signature, event.digest()):
                raise CommandError(f'Audit signature mismatch at event {event.pk}')
            count += 1
        self.stdout.write(f'Verified {count} audit event signatures.')
