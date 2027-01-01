from django.db import migrations, models


def blank_codes_to_null(apps, schema_editor):
    EmployeeProfile = apps.get_model("employees", "EmployeeProfile")
    EmployeeProfile.objects.filter(employee_code="").update(employee_code=None)


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0002_profile_settings"),
    ]

    operations = [
        migrations.AlterField(
            model_name="employeeprofile",
            name="employee_code",
            field=models.CharField(blank=True, max_length=30, null=True, unique=True),
        ),
        migrations.RunPython(blank_codes_to_null, migrations.RunPython.noop),
    ]
