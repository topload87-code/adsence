from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


DEFAULT_RULES = [
    ('currency.decimal_places', 'global', 'USD', 2),
    ('ptc.advertisement.minimum_budget', 'global', 'USD', '1.00'),
    ('ptc.advertisement.maximum_budget', 'global', 'USD', '1000.00'),
    ('ptc.advertisement.allowed_durations', 'global', '', [15, 30, 60]),
    ('ptc.funding_policy', 'global', '', 'reserve_on_submission'),
    ('ptc.click.reward', 'global', 'USD', '0.25'),
    ('ptc.click.advertiser_charge', 'global', 'USD', '0.50'),
]


def seed_default_ptc_rules(apps, schema_editor):
    RuleVersion = apps.get_model('business_rules', 'RuleVersion')
    now = django.utils.timezone.now()
    for key, scope, currency, value in DEFAULT_RULES:
        versions = RuleVersion.objects.filter(key=key, scope=scope, currency=currency)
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
            scope=scope,
            currency=currency,
            version=latest.version + 1 if latest else 1,
            value={'value': value},
            effective_from=now,
            active=True,
            changed_by_id=None,
            change_reason='System default PTC business rule',
        )


def remove_default_ptc_rules(apps, schema_editor):
    RuleVersion = apps.get_model('business_rules', 'RuleVersion')
    for key, scope, currency, _ in DEFAULT_RULES:
        RuleVersion.objects.filter(
            key=key,
            scope=scope,
            currency=currency,
            changed_by__isnull=True,
            change_reason='System default PTC business rule',
        ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('business_rules', '0002_alter_ruleversion_options'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name='ruleversion',
            name='changed_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='business_rule_changes',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(seed_default_ptc_rules, remove_default_ptc_rules),
    ]
