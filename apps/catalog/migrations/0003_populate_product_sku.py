from django.db import migrations


def populate_product_sku(apps, schema_editor):
    Product = apps.get_model("catalog", "Product")
    db_alias = schema_editor.connection.alias

    for product in Product.objects.using(db_alias).filter(sku__isnull=True):
        product.sku = f"QC-{product.pk:06d}"
        product.save(using=db_alias, update_fields=["sku"])


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0002_product_sku"),
    ]

    operations = [
        migrations.RunPython(populate_product_sku),
    ]
