from django.contrib import admin
from .models import AuditEvent

@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor_id_snapshot', 'role', 'action', 'target', 'result')
    list_filter = ('role', 'action', 'result')
    readonly_fields = ('created_at', 'actor_id_snapshot', 'role', 'action', 'target', 'result', 'signature')
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
