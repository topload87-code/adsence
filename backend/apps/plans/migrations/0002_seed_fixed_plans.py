import uuid

from django.db import migrations


PLANS = [
    {
        'id': uuid.UUID('c7ee41e4-7e66-4a2d-9c4a-0c1ab2559101'),
        'code': 'google-pro',
        'name': 'Google Pro',
        'description': 'Pro',
        'price': '99.00000000',
        'features': {
            'billing_mode': 'one_time',
            'duration_days': 30,
            'daily_limit': 42,
            'referral_levels': 3,
        },
    },
    {
        'id': uuid.UUID('c7ee41e4-7e66-4a2d-9c4a-0c1ab2559102'),
        'code': 'google-master',
        'name': 'Google Master',
        'description': 'Master',
        'price': '149.00000000',
        'features': {
            'billing_mode': 'one_time',
            'duration_days': 30,
            'daily_limit': 84,
            'referral_levels': 3,
        },
    },
    {
        'id': uuid.UUID('c7ee41e4-7e66-4a2d-9c4a-0c1ab2559103'),
        'code': 'google-partner',
        'name': 'Google Partner',
        'description': 'Partnership',
        'price': '499.00000000',
        'features': {
            'billing_mode': 'one_time',
            'duration_days': 30,
            'daily_limit': 168,
            'referral_levels': 3,
        },
    },
]


def seed_plans(apps, schema_editor):
    Plan = apps.get_model('plans', 'Plan')
    for plan in PLANS:
        Plan.objects.get_or_create(
            code=plan['code'],
            version=1,
            defaults={
                'id': plan['id'],
                'name': plan['name'],
                'description': plan['description'],
                'price': plan['price'],
                'currency': 'USD',
                'features': plan['features'],
                'status': 'published',
            },
        )


def remove_seeded_plans(apps, schema_editor):
    Plan = apps.get_model('plans', 'Plan')
    seeded = Plan.objects.filter(id__in=[plan['id'] for plan in PLANS])
    for plan in seeded:
        if not plan.subscriptions.exists():
            plan.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('plans', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_plans, remove_seeded_plans),
    ]
