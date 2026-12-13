from django.db import migrations, models
import django.utils.timezone


DEFAULT_RULES = [
    ('commission.plan_referral.level_1.percentage', '5'),
    ('commission.plan_referral.level_2.percentage', '3'),
    ('commission.plan_referral.level_3.percentage', '2'),
    ('currency.rounding_mode', 'ROUND_HALF_UP'),
]


def seed_plan_referral_rules(apps, schema_editor):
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
            change_reason='System default plan referral commission rule',
        )


def remove_plan_referral_rules(apps, schema_editor):
    RuleVersion = apps.get_model('business_rules', 'RuleVersion')
    for key, _ in DEFAULT_RULES:
        RuleVersion.objects.filter(
            key=key,
            scope='global',
            currency='USD',
            changed_by__isnull=True,
            change_reason='System default plan referral commission rule',
        ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('business_rules', '0003_seed_default_ptc_rules'),
    ]

    operations = [
        migrations.RunPython(seed_plan_referral_rules, remove_plan_referral_rules),
    ]
