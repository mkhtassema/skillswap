from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0004_staff_accounts")]
    operations = [migrations.AddField("lesson", "meeting_link", models.URLField(blank=True, max_length=300))]
