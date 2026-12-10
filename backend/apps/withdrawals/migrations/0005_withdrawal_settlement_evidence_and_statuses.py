from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('withdrawals', '0004_withdrawalrequest_payout_amount_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='withdrawalrequest',
            name='status',
            field=models.CharField(
                choices=[
                    ('pending', 'Pending review'),
                    ('approved', 'Approved'),
                    ('processing', 'Processing'),
                    ('rejected', 'Rejected'),
                    ('failed', 'Failed'),
                    ('paid', 'Paid'),
                    ('cancelled', 'Cancelled'),
                ],
                db_index=True,
                default='pending',
                max_length=10,
            ),
        ),
        migrations.CreateModel(
            name='WithdrawalSettlementEvidence',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('payout_reference', models.CharField(max_length=200)),
                ('paid_amount', models.DecimalField(decimal_places=12, max_digits=30)),
                ('currency', models.CharField(max_length=10)),
                ('destination_mask', models.CharField(max_length=500)),
                ('executed_at', models.DateTimeField()),
                ('external_execution_confirmed', models.BooleanField(default=False)),
                ('supporting_reference', models.CharField(blank=True, max_length=500)),
                ('receipt', models.FileField(blank=True, upload_to='withdrawal-settlement-receipts/')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('administrator', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='withdrawal_settlements', to=settings.AUTH_USER_MODEL)),
                ('withdrawal', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='settlement_evidence', to='withdrawals.withdrawalrequest')),
            ],
        ),
    ]
