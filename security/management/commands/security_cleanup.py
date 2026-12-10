from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone
from security.models import LoginChallenge

class Command(BaseCommand):
    help = 'Delete expired verification challenges and expired sessions, never audit/customer records.'
    def handle(self, *args, **options):
        count, _ = LoginChallenge.objects.filter(expires_at__lt=timezone.now()).delete()
        call_command('clearsessions')
        self.stdout.write(f'Removed {count} expired verification challenges.')
