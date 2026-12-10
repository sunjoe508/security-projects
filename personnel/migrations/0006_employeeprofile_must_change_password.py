from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("personnel", "0005_remove_legacy_administrator_groups")]

    operations = [
        migrations.AddField(
            model_name="employeeprofile",
            name="must_change_password",
            field=models.BooleanField(default=False),
        ),
    ]
