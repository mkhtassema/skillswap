from django.db import migrations, models
from django.utils import timezone


class Migration(migrations.Migration):
    dependencies = [("core", "0005_lesson_meeting_link")]
    operations = [
        migrations.AddField("lesson", "accepted_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("lesson", "updated_at", models.DateTimeField(auto_now=True, default=timezone.now),
                            preserve_default=False),
    ]
