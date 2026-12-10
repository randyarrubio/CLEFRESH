from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver
from .audit import record

@receiver(user_logged_in)
def login(sender, request, user, **kwargs):
    if request is not None:
        request.session.pop('security_mfa_user', None)
        request.session['security_last_activity'] = int(__import__('time').time())
    record('login', user)

@receiver(user_logged_out)
def logout(sender, request, user, **kwargs):
    record('logout', user)

@receiver(user_login_failed)
def failed(sender, credentials, request, **kwargs):
    # Never persist credentials, emails, reset tokens or raw URLs.
    record('login', result='failed')


from django.db.models.signals import post_save, post_delete

_AUDITED = {'accounts.user', 'shops.shop', 'shops.shopattendant', 'shops.service',
            'shops.deliveryslot', 'orders.order', 'orders.orderstatuslog',
            'payments.refund', 'payments.platformsettings'}

@receiver(post_save)
def changed(sender, instance, created, raw=False, **kwargs):
    if not raw and sender._meta.label_lower in _AUDITED:
        record('record_created' if created else 'record_updated',
               target=f'{sender._meta.label_lower}:{instance.pk}')

@receiver(post_delete)
def deleted(sender, instance, **kwargs):
    if sender._meta.label_lower in _AUDITED:
        record('record_deleted', target=f'{sender._meta.label_lower}:{instance.pk}')
