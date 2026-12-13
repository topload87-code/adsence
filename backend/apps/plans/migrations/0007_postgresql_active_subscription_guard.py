from django.db import migrations


def preflight_and_install_guard(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return

    connection = schema_editor.connection
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT s.id
            FROM plans_plansubscription s
            WHERE s.status = 'active'
              AND EXISTS (
                  SELECT 1
                  FROM plans_plansubscription other
                  WHERE other.id <> s.id
                    AND other.user_id = s.user_id
                    AND other.status = 'active'
                    AND other.starts_at <
                        COALESCE(s.ends_at, 'infinity'::timestamp with time zone)
                    AND COALESCE(other.ends_at, 'infinity'::timestamp with time zone) >
                        s.starts_at
                    AND (
                        other.grant_id IS NULL
                        OR EXISTS (
                            SELECT 1 FROM plans_plangrant pg
                            WHERE pg.id = other.grant_id AND pg.status = 'active'
                        )
                    )
                    AND (
                        s.grant_id IS NULL
                        OR EXISTS (
                            SELECT 1 FROM plans_plangrant pg
                            WHERE pg.id = s.grant_id AND pg.status = 'active'
                        )
                    )
              )
            LIMIT 1
            """
        )
        conflict = cursor.fetchone()
    if conflict:
        raise RuntimeError(
            'PostgreSQL active-plan guard cannot be installed because existing overlapping '
            'subscriptions are present. Resolve these records through an audited business process first.'
        )

    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE OR REPLACE FUNCTION plans_prevent_overlapping_active_subscription()
            RETURNS trigger AS $$
            BEGIN
                IF NEW.status = 'active' THEN
                    IF NEW.ends_at IS NOT NULL AND NEW.ends_at <= NEW.starts_at THEN
                        RETURN NEW;
                    END IF;
                    IF (
                        NEW.grant_id IS NOT NULL
                        AND NOT EXISTS (
                            SELECT 1 FROM plans_plangrant pg
                            WHERE pg.id = NEW.grant_id AND pg.status = 'active'
                        )
                    ) THEN
                        RETURN NEW;
                    END IF;
                    IF EXISTS (
                        SELECT 1
                        FROM plans_plansubscription existing
                        WHERE existing.id <> NEW.id
                          AND existing.user_id = NEW.user_id
                          AND existing.status = 'active'
                          AND existing.starts_at <
                              COALESCE(NEW.ends_at, 'infinity'::timestamp with time zone)
                          AND COALESCE(existing.ends_at, 'infinity'::timestamp with time zone) >
                              NEW.starts_at
                          AND (
                              existing.grant_id IS NULL
                              OR EXISTS (
                                  SELECT 1 FROM plans_plangrant pg
                                  WHERE pg.id = existing.grant_id AND pg.status = 'active'
                              )
                          )
                    ) THEN
                        RAISE EXCEPTION 'A user cannot have overlapping active or scheduled plan subscriptions';
                    END IF;
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql
            """
        )
        cursor.execute(
            """
            DROP TRIGGER IF EXISTS plans_prevent_overlapping_active_subscription_trigger
            ON plans_plansubscription
            """
        )
        cursor.execute(
            """
            CREATE TRIGGER plans_prevent_overlapping_active_subscription_trigger
            BEFORE INSERT OR UPDATE ON plans_plansubscription
            FOR EACH ROW EXECUTE FUNCTION plans_prevent_overlapping_active_subscription()
            """
        )


def remove_guard(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            'DROP TRIGGER IF EXISTS plans_prevent_overlapping_active_subscription_trigger '
            'ON plans_plansubscription'
        )
        cursor.execute('DROP FUNCTION IF EXISTS plans_prevent_overlapping_active_subscription()')


class Migration(migrations.Migration):
    dependencies = [
        ('plans', '0006_remove_plansubscription_plan_subscription_grant_matches_source_and_more'),
    ]

    operations = [
        migrations.RunPython(preflight_and_install_guard, remove_guard),
    ]
