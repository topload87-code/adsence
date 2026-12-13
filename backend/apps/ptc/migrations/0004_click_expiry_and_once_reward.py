from datetime import timedelta

from django.db import migrations, models
from django.db.models import Count, Q


def backfill_started_click_expiry(apps, schema_editor):
    PTCClick = apps.get_model('ptc', 'PTCClick')
    for click in PTCClick.objects.filter(
        status='started',
        expires_at__isnull=True,
    ).select_related('advertisement').iterator():
        click.expires_at = click.started_at + timedelta(
            seconds=click.advertisement.duration_seconds + 60,
        )
        click.save(update_fields=['expires_at'])


def ensure_no_duplicate_completed_views(apps, schema_editor):
    PTCClick = apps.get_model('ptc', 'PTCClick')
    duplicates = (
        PTCClick.objects.filter(status='completed')
        .values('user_id', 'advertisement_id')
        .annotate(total=Count('id'))
        .filter(total__gt=1)
    )
    if duplicates.exists():
        raise RuntimeError(
            'PTC migration blocked: duplicate completed views exist for a user/ad pair. '
            'Reconcile the affected ledger history before applying this constraint.'
        )


class Migration(migrations.Migration):

    dependencies = [
        ('ptc', '0003_alter_advertisement_options_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='ptcclick',
            name='expires_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(backfill_started_click_expiry, migrations.RunPython.noop),
        migrations.RunPython(ensure_no_duplicate_completed_views, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name='ptcclick',
            index=models.Index(fields=['status', 'expires_at'], name='ptc_click_status_expiry_idx'),
        ),
        migrations.AddConstraint(
            model_name='ptcclick',
            constraint=models.UniqueConstraint(
                condition=Q(status='completed'),
                fields=('user', 'advertisement'),
                name='ptc_completed_user_ad_uniq',
            ),
        ),
    ]
