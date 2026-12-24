from django.db import migrations, models
import django.utils.timezone


DEFAULT_RULES = [
    ('withdrawal.minimum', '100.00'),
    ('withdrawal.maximum', '10000.00'),
    ('withdrawal.fee.fixed', '0.25'),
    ('withdrawal.fee.percentage', '1'),
]


def seed_default_withdrawal_rules(apps, schema_editor):
    RuleVersion = apps.get_model('business_rules', 'RuleVersion')
    now = django.utils.timezone.now()
    for key, value in DEFAULT_RULES:
        versions = RuleVersion.objects.filter(key=key, scope='global', currency='USD')
        current = versions.filter(
            active=True,
            effective_from__lte=now,
        ).filter(
            models.Q(effective_to__isnull=True) | models.Q(effective_to__gt=now),
        ).order_by('-version').first()
        if current:
            continue
        latest = versions.order_by('-version').first()
        RuleVersion.objects.create(
            key=key,
            scope='global',
            currency='USD',
            version=latest.version + 1 if latest else 1,
            value={'value': value},
            effective_from=now,
            active=True,
            changed_by_id=None,
            change_reason='System default USD withdrawal rule',
        )


def remove_default_withdrawal_rules(apps, schema_editor):
    RuleVersion = apps.get_model('business_rules', 'RuleVersion')
    for key, _ in DEFAULT_RULES:
        RuleVersion.objects.filter(
            key=key,
            scope='global',
            currency='USD',
            changed_by__isnull=True,
            change_reason='System default USD withdrawal rule',
        ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('business_rules', '0004_seed_plan_referral_commission_rules'),
    ]

    operations = [
        migrations.RunPython(seed_default_withdrawal_rules, remove_default_withdrawal_rules),
    ]
