from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_user_status_reason'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='withdrawal_wait_days_override',
            field=models.PositiveSmallIntegerField(
                blank=True,
                help_text='Custom withdrawal waiting period in days; blank uses the platform default.',
                null=True,
            ),
        ),
        migrations.AddField(
            model_name='user',
            name='withdrawal_restriction_exempt',
            field=models.BooleanField(
                default=False,
                help_text='Allow withdrawals without a plan purchase or waiting period.',
            ),
        ),
    ]
