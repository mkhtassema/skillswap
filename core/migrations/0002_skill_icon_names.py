from django.db import migrations, models

EMOJI = {"🐍": "code-xml", "🌐": "globe", "🗄️": "database", "🗄": "database", "🇬🇧": "languages", "🇰🇿": "languages",
         "🇷🇺": "languages", "🎸": "guitar", "🪕": "music", "🎨": "palette", "📷": "camera", "📐": "ruler",
         "🎤": "mic", "📊": "sheet", "🎓": "graduation-cap"}


def to_names(apps, schema_editor):
    Skill = apps.get_model("core", "Skill")
    for s in Skill.objects.all():
        new = EMOJI.get(s.icon, s.icon if s.icon.replace("-", "").isalnum() and s.icon.isascii() else "graduation-cap")
        if new != s.icon:
            s.icon = new
            s.save(update_fields=["icon"])


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [
        migrations.AlterField("skill", "icon", models.CharField(blank=True, default="graduation-cap", max_length=40,
                                                               help_text="Lucide icon name, e.g. code-xml")),
        migrations.RunPython(to_names, migrations.RunPython.noop),
    ]
