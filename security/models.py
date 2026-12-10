import hashlib
import hmac
import json
from django.conf import settings
from django.db import models
from django.utils import timezone

class AuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError('Audit events cannot be edited.')
    def delete(self):
        raise ValueError('Audit events cannot be deleted.')
    def bulk_update(self, *args, **kwargs):
        raise ValueError('Audit events cannot be edited.')

class AuditEvent(models.Model):
    objects = AuditQuerySet.as_manager()

    created_at = models.DateTimeField(default=timezone.now, editable=False)
    actor_id_snapshot = models.CharField(max_length=32, blank=True)
    role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=100)
    target = models.CharField(max_length=160, blank=True)
    result = models.CharField(max_length=30)
    signature = models.CharField(max_length=64, editable=False)

    class Meta:
        ordering = ['-id']

    def digest(self):
        data = [self.created_at.isoformat(timespec="milliseconds"), self.actor_id_snapshot, self.role,
                self.action, self.target, self.result]
        return hmac.new(settings.SECURITY_AUDIT_KEY.encode(),
                        json.dumps(data, separators=(',', ':')).encode(), hashlib.sha256).hexdigest()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError('Audit events cannot be edited.')
        self.signature = self.digest()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('Audit events cannot be deleted.')

class LoginChallenge(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    session_digest = models.CharField(max_length=64)
    code_digest = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed = models.BooleanField(default=False)
