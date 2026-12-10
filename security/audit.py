from contextvars import ContextVar
actor = ContextVar("audit_actor", default=None)
from .models import AuditEvent

def record(action, user=None, target='', result='success'):
    user = user or actor.get()
    return AuditEvent.objects.create(
        actor_id_snapshot=str(user.pk) if user and user.is_authenticated else '',
        role=user.role if user and user.is_authenticated else '',
        action=action[:100], target=str(target)[:160], result=result[:30])
