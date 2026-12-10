import os

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Send one test email only to an SMTP_TEST_ALLOWLIST recipient.'

    def add_arguments(self, parser):
        parser.add_argument('recipient', nargs='?', help='Recipient; must be in SMTP_TEST_ALLOWLIST.')

    def handle(self, *args, **options):
        recipient = (options.get('recipient') or '').strip().lower()
        allowlist = {
            value.strip().lower()
            for value in os.getenv('SMTP_TEST_ALLOWLIST', '').split(',')
            if value.strip()
        }
        if not recipient or recipient not in allowlist:
            raise CommandError('Recipient must be provided and explicitly present in SMTP_TEST_ALLOWLIST.')
        connection = get_connection(
            backend=settings.EMAIL_BACKEND,
            timeout=getattr(settings, 'EMAIL_TIMEOUT', 10),
        )
        sent = send_mail(
            subject='Adsenze SMTP test',
            message='This is a controlled Adsenze SMTP delivery test. No user data was sent.',
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
            fail_silently=False,
            connection=connection,
        )
        if sent != 1:
            raise CommandError('SMTP server did not confirm delivery of the test message.')
        self.stdout.write(self.style.SUCCESS('SMTP test message accepted by the configured mail server.'))
