from django.db import migrations, models


def translate_demo_places(apps, schema_editor):
    """Fill RU / KK texts for the demo places that are already in the database."""
    from core.places import DEMO_PLACES

    Location = apps.get_model("core", "Location")
    for p in DEMO_PLACES:
        name_en = p["text"]["name"][0]
        for loc in Location.objects.filter(name_en=name_en):
            for field, (en, ru, kk) in p["text"].items():
                if getattr(loc, f"{field}_en") == en:  # untouched by an admin -> safe to translate
                    setattr(loc, f"{field}_ru", ru)
                    setattr(loc, f"{field}_kk", kk)
            loc.save()


class Migration(migrations.Migration):
    dependencies = [("core", "0002_skill_icon_names")]

    operations = [
        migrations.RenameField("location", "name", "name_en"),
        migrations.RenameField("location", "address", "address_en"),
        migrations.RenameField("location", "description", "description_en"),
        migrations.AddField("location", "name_ru", models.CharField(blank=True, max_length=120)),
        migrations.AddField("location", "name_kk", models.CharField(blank=True, max_length=120)),
        migrations.AddField("location", "address_ru", models.CharField(blank=True, max_length=200)),
        migrations.AddField("location", "address_kk", models.CharField(blank=True, max_length=200)),
        migrations.AddField("location", "description_ru", models.CharField(blank=True, max_length=240)),
        migrations.AddField("location", "description_kk", models.CharField(blank=True, max_length=240)),
        migrations.AlterModelOptions("location", {"ordering": ["name_en"]}),
        migrations.RunPython(translate_demo_places, migrations.RunPython.noop),
    ]
