import io
import tempfile
from pathlib import Path
from unittest.mock import patch
from datetime import timedelta
from cryptography.fernet import Fernet
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from shops.models import Shop, ShopAttendant
from orders.models import Order, PhotoProof
from .models import AuditEvent, LoginChallenge
import hashlib

@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SecurityTests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.customer=U.objects.create_user(username='customer', email='customer@example.com', password='Test123!',role='customer')
        self.owner=U.objects.create_user(username='owner', email='owner@example.com',password='Test123!',role='shop_owner',email_verified=True)
        self.shop=Shop.objects.create(owner=self.owner,name='Demo',address='Demo',status='approved',latitude=9.3,longitude=125.9)
        self.order=Order.objects.create(customer=self.customer,shop=self.shop,total_amount=100,pickup_datetime=timezone.now())

    def test_proof_access_and_public_block(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            p=Path(tmp)/'proof_photos/test.jpg';p.parent.mkdir();p.write_bytes(b'image')
            proof=PhotoProof.objects.create(order=self.order,photo='proof_photos/test.jpg',proof_type='pickup',uploaded_by=self.owner)
            url=reverse('serve_proof_photo',args=[proof.pk])
            self.assertEqual(self.client.get(url).status_code,302)
            self.assertEqual(self.client.get('/media/proof_photos/test.jpg').status_code,404)
            for user in [self.customer,self.owner]:
                self.client.force_login(user);response=self.client.get(url)
                self.assertEqual(response.status_code,200);self.assertIn('no-store',response['Cache-Control']);response.close()
            outsider=get_user_model().objects.create_user(username='other',role='customer')
            self.client.force_login(outsider);self.assertEqual(self.client.get(url).status_code,404)

    def test_idle_timeout_and_polling(self):
        self.client.force_login(self.customer)
        session=self.client.session;session['security_last_activity']=int(timezone.now().timestamp())-901;session.save()
        response=self.client.get('/api/notifications/')
        self.assertEqual(response.status_code,401)
        self.assertNotIn('_auth_user_id',self.client.session)
        self.assertTrue(AuditEvent.objects.filter(action='session_expired').exists())

    @override_settings(PRIVILEGED_MFA_REQUIRED=True)
    def test_mfa_required_single_use_and_no_code_in_audit(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get('/shop-dashboard/'),reverse('security_verify'),fetch_redirect_response=False)
        with patch('security.views.secrets.randbelow',return_value=123456):
            self.client.post(reverse('security_verify'),{'action':'send'})
        self.assertEqual(len(mail.outbox),1)
        challenge=LoginChallenge.objects.get()
        self.assertNotEqual(challenge.code_digest,'123456')
        response=self.client.post(reverse('security_verify'),{'code':'123456'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.client.session['security_mfa_user'],str(self.owner.pk))
        challenge.refresh_from_db();self.assertTrue(challenge.consumed)
        self.assertFalse(AuditEvent.objects.filter(target__contains='123456').exists())

    @override_settings(PRIVILEGED_MFA_REQUIRED=True)
    def test_mfa_attempt_limit_and_expired(self):
        self.client.force_login(self.owner)
        digest=hashlib.sha256(self.client.session.session_key.encode()).hexdigest()
        c=LoginChallenge.objects.create(user=self.owner,session_digest=digest,code_digest=make_password('123456'),expires_at=timezone.now()+timedelta(minutes=5))
        for _ in range(5):self.client.post(reverse('security_verify'),{'code':'000000'})
        self.client.post(reverse('security_verify'),{'code':'123456'})
        self.assertNotIn('security_mfa_user',self.client.session)
        c.refresh_from_db();self.assertTrue(c.consumed)

    def test_audit_signatures_and_orm_protection(self):
        event=AuditEvent.objects.first()
        self.assertEqual(event.signature,event.digest())
        with self.assertRaises(ValueError):event.delete()
        with self.assertRaises(ValueError):AuditEvent.objects.filter(pk=event.pk).update(result='tampered')
        with self.assertRaises(ValueError):AuditEvent.objects.all().delete()
        call_command('verify_audit',stdout=io.StringIO())

    def test_encrypted_backup_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=Path(tmp)/'media'):
            media=Path(tmp)/'media';media.mkdir();(media/'sample.txt').write_text('private fixture')
            backup=Path(tmp)/'backup.enc';dest=Path(tmp)/'restore'
            with patch.dict('os.environ',{'BACKUP_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
                call_command('security_backup',str(backup),stdout=io.StringIO())
                self.assertNotIn(b'private fixture',backup.read_bytes())
                call_command('verify_backup',str(backup),extract_to=str(dest),stdout=io.StringIO())
                self.assertEqual((dest/'media/sample.txt').read_text(),'private fixture')
                self.assertIn('accounts.user',(dest/'database.json').read_text())
                call_command('loaddata',str(dest/'database.json'),verbosity=0)
                call_command('verify_audit',stdout=io.StringIO())

    @override_settings(PRIVILEGED_MFA_REQUIRED=True)
    def test_expired_code_and_failed_delivery_deny_access(self):
        self.client.force_login(self.owner)
        digest=hashlib.sha256(self.client.session.session_key.encode()).hexdigest()
        LoginChallenge.objects.create(user=self.owner,session_digest=digest,code_digest=make_password('123456'),expires_at=timezone.now()-timedelta(seconds=1))
        self.client.post(reverse('security_verify'),{'code':'123456'})
        self.assertNotIn('security_mfa_user',self.client.session)
        with patch('security.views.send_login_verification',side_effect=RuntimeError('offline')):
            response=self.client.post(reverse('security_verify'),{'action':'send'})
        self.assertContains(response,'could not be sent')
        self.assertFalse(LoginChallenge.objects.filter(consumed=False,expires_at__gt=timezone.now()).exists())

    def test_security_log_is_admin_only(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('security_log')).status_code,302)
        admin=get_user_model().objects.create_user(username='audit-admin',role='admin')
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse('security_log')),'Security log')

    def test_backup_tampering_and_wrong_key_rejected(self):
        from django.core.management.base import CommandError
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=Path(tmp)/'media'):
            backup=Path(tmp)/'backup.enc'
            with patch.dict('os.environ',{'BACKUP_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
                call_command('security_backup',str(backup),stdout=io.StringIO())
            with patch.dict('os.environ',{'BACKUP_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
                with self.assertRaises(CommandError):call_command('verify_backup',str(backup),stdout=io.StringIO())

    def test_code_cannot_be_used_from_another_session(self):
        from django.test import Client
        self.client.force_login(self.owner)
        digest=hashlib.sha256(self.client.session.session_key.encode()).hexdigest()
        LoginChallenge.objects.create(user=self.owner,session_digest=digest,code_digest=make_password('123456'),expires_at=timezone.now()+timedelta(minutes=5))
        other=Client();other.force_login(self.owner)
        other.post(reverse('security_verify'),{'code':'123456'})
        self.assertNotIn('security_mfa_user',other.session)
