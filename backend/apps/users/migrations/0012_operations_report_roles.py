from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0011_business_head"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("ADMIN", "Admin"),
                    ("CEO", "CEO"),
                    ("COO", "COO"),
                    ("CTO", "CTO"),
                    ("HR", "HR"),
                    ("OPERATION_MANAGER", "Operation Manager"),
                    ("BUSINESS_HEAD", "Business Head"),
                    ("INFORMATION_SECURITY", "Information Security"),
                    ("PROJECT_MANAGER", "Project Manager"),
                    ("FINANCE", "Finance"),
                    ("TEAM_LEAD", "Team Lead"),
                    ("EMPLOYEE", "Employee"),
                ],
                default="EMPLOYEE",
                max_length=20,
            ),
        ),
    ]
