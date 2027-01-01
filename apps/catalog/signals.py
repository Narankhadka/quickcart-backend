from django.db import transaction
from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

from .models import Product


def delete_if_unused(name, using):
    if not name or not name.startswith("products/"):
        return

    def cleanup():
        if not Product.objects.using(using).filter(image=name).exists():
            Product._meta.get_field("image").storage.delete(name)

    transaction.on_commit(cleanup, using=using, robust=True)


@receiver(pre_save, sender=Product)
def remember_old_image(sender, instance, raw, using, update_fields, **kwargs):
    instance._old_image = None

    if raw or instance._state.adding:
        return

    if update_fields is not None and "image" not in update_fields:
        return

    instance._old_image = (
        sender.objects.using(using).filter(pk=instance.pk).values_list("image", flat=True).first()
    )


@receiver(post_save, sender=Product)
def cleanup_changed_image(sender, instance, using, **kwargs):
    old = getattr(instance, "_old_image", None)

    if old and old != instance.image.name:
        delete_if_unused(old, using)


@receiver(pre_delete, sender=Product)
def cleanup_deleted_product(sender, instance, using, **kwargs):
    delete_if_unused(instance.image.name, using)
