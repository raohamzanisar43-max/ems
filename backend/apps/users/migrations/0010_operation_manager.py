from django.db import migrations, models


def seed_department(apps, schema_editor):
    Department = apps.get_model("users", "Department")
    # Skip if an operations department was already added by hand.
    if Department.objects.filter(
        models.Q(name__icontains="operation") | models.Q(code="OPERATIONS")
    ).exists():
        return
    Department.objects.create(name="Operation Manager", code="OPERATIONS")


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0009_profile_settings"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("ADMIN", "Admin"),
                    ("CEO", "CEO"),
                    ("CTO", "CTO"),
                    ("HR", "HR"),
                    ("OPERATION_MANAGER", "Operation Manager"),
                    ("FINANCE", "Finance"),
                    ("TEAM_LEAD", "Team Lead"),
                    ("EMPLOYEE", "Employee"),
                ],
                default="EMPLOYEE",
                max_length=20,
            ),
        ),
        # Reversing keeps the department: employees may already belong to it.
        migrations.RunPython(seed_department, migrations.RunPython.noop),
    ]
