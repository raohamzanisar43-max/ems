from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0010_operation_manager"),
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
                    ("BUSINESS_HEAD", "Business Head"),
                    ("FINANCE", "Finance"),
                    ("TEAM_LEAD", "Team Lead"),
                    ("EMPLOYEE", "Employee"),
                ],
                default="EMPLOYEE",
                max_length=20,
            ),
        ),
    ]
