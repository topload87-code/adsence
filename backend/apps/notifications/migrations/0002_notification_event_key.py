from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('notifications', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='notification',
            name='event_key',
            field=models.CharField(blank=True, max_length=120, null=True),
        ),
        migrations.AddConstraint(
            model_name='notification',
            constraint=models.UniqueConstraint(
                condition=~models.Q(('event_key', ''), _negated=True) & models.Q(('event_key__isnull', False)),
                fields=('user', 'event_key'),
                name='notifications_unique_user_event',
            ),
        ),
    ]
