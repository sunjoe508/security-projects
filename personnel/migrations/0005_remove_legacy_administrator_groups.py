from django.db import migrations


def remove_legacy_administrator_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.using(schema_editor.connection.alias).filter(
        name__in=["Super Administrator", "Administrator", "HR Officer", "Employee"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("personnel", "0004_attendancerecord_attendance_status_matches_clock_in"),
    ]

    operations = [
        migrations.RunPython(remove_legacy_administrator_groups, migrations.RunPython.noop),
    ]
