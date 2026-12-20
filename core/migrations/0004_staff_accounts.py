from django.db import migrations

STAFF = ("admin", "moderator")


def clean_staff_accounts(apps, schema_editor):
    """Staff (administrator / moderator) do not trade hours and the demo admin has no personal name.
    Only untouched demo data is changed: the "System Admin" placeholder name and a wallet that holds
    nothing but the welcome bonus."""
    User = apps.get_model("core", "User")
    Wallet = apps.get_model("core", "Wallet")
    Notification = apps.get_model("core", "Notification")

    User.objects.filter(role="admin", first_name="System", last_name="Admin").update(first_name="", last_name="")
    for wallet in Wallet.objects.filter(user__role__in=STAFF):
        txs = list(wallet.transactions.all())
        if wallet.reserved == 0 and len(txs) == 1 and txs[0].kind == "bonus" and wallet.available == txs[0].hours:
            txs[0].delete()
            wallet.available = 0
            wallet.save()
            Notification.objects.filter(user_id=wallet.user_id, kind="welcome").delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0003_location_translations")]
    operations = [migrations.RunPython(clean_staff_accounts, migrations.RunPython.noop)]
