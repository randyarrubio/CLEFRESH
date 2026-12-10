import hashlib
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password, check_password
from utils.email_notifications import send_login_verification
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from .models import LoginChallenge
from .audit import record

@login_required
@never_cache
def verify(request):
    error = ''
    if request.session.get('security_mfa_user') == str(request.user.pk):
        return redirect('/')
    if not request.session.session_key:
        request.session.save()
    digest = hashlib.sha256(request.session.session_key.encode()).hexdigest()
    if request.method == 'POST' and request.POST.get('action') == 'send':
        # Serialize per-user sends across workers, preventing resend rate-limit races.
        from django.contrib.auth import get_user_model
        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=request.user.pk)
            recent = LoginChallenge.objects.filter(user=request.user, expires_at__gt=timezone.now()-timedelta(minutes=5)).count()
            if recent >= 3:
                error = 'Too many code requests. Wait 10 minutes before trying again.'
            else:
                code = f'{secrets.randbelow(1000000):06d}'
                LoginChallenge.objects.filter(user=request.user, session_digest=digest).update(consumed=True)
                challenge = LoginChallenge.objects.create(user=request.user, session_digest=digest,
                    code_digest=make_password(code), expires_at=timezone.now()+timedelta(minutes=5))
                try:
                    send_login_verification(request.user, code)
                except Exception:
                    challenge.consumed = True
                    challenge.save(update_fields=['consumed'])
                    error = 'The verification email could not be sent. Contact the administrator.'
                    record('mfa_send', request.user, result='failed')
                else:
                    record('mfa_send', request.user)
    elif request.method == 'POST':
        with transaction.atomic():
            c = LoginChallenge.objects.select_for_update().filter(user=request.user,
                session_digest=digest, consumed=False).order_by('-id').first()
            valid = c and c.expires_at > timezone.now() and c.attempts < 5
            if valid:
                c.attempts += 1
                valid = check_password(request.POST.get('code', '')[:20], c.code_digest)
                c.consumed = bool(valid or c.attempts >= 5)
                c.save(update_fields=['attempts', 'consumed'])
            if valid:
                request.session.cycle_key()
                request.session['security_mfa_user'] = str(request.user.pk)
                record('mfa_verify', request.user)
                return redirect('/')
            error = 'Invalid or expired code. Request a new code if needed.'
            record('mfa_verify', request.user, result='failed')
    return render(request, 'accounts/security_verify.html', {'error': error})


from accounts.decorators import role_required
from django.core.paginator import Paginator
from .models import AuditEvent

@role_required('admin')
@never_cache
def audit_log(request):
    page = Paginator(AuditEvent.objects.all(), 50).get_page(request.GET.get('page'))
    return render(request, 'admin_panel/security_log.html', {'events': page})
