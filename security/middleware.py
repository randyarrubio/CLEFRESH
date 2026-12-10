import time
from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from .audit import record, actor

class SecurityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated:
            now = int(time.time())
            last = request.session.get('security_last_activity', now)
            if now - last >= settings.SESSION_IDLE_TIMEOUT:
                record('session_expired', user)
                logout(request)
                if request.path.startswith('/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'error': 'Session expired. Please sign in again.'}, status=401)
                return redirect('login')
            # Background polling must not keep an unattended session alive.
            if not request.path.startswith('/api/') and '/api/' not in request.path:
                request.session['security_last_activity'] = now
            privileged = user.is_staff or user.is_superuser or user.role in ('admin', 'shop_owner', 'attendant')
            allowed = request.path in (reverse('security_verify'), reverse('logout'))
            if settings.PRIVILEGED_MFA_REQUIRED and privileged and not allowed:
                if request.session.get('security_mfa_user') != str(user.pk):
                    return redirect('security_verify')
        token = actor.set(user)
        try:
            response = self.get_response(request)
        finally:
            actor.reset(token)
        if user.is_authenticated and request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            match = getattr(request, 'resolver_match', None)
            action = match.view_name if match else 'unresolved'
            # Route name and numeric object identifiers only; no form values or token paths.
            identifiers = ','.join(f'{k}={v}' for k,v in (match.kwargs.items() if match else []) if isinstance(v, int))
            record(action, user, identifiers, str(response.status_code))
        if user.is_authenticated:
            response['Cache-Control'] = 'private, no-store'
        return response
