from io import BytesIO
from uuid import UUID

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import reverse
from PIL import Image

from apps.catalog import images
from apps.catalog.models import Category, Product
from apps.catalog.serializers import ProductSerializer


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def upload(fmt="PNG", size=(80, 60)):
    buffer = BytesIO()
    Image.new("RGB", size, "green").save(buffer, format=fmt)
    return SimpleUploadedFile(f"rice.{fmt.lower()}", buffer.getvalue())


@pytest.fixture
def rice(db):
    return Product.objects.create(
        category=Category.objects.create(name="Grocery"),
        sku="IMG-001",
        name="Rice",
        price="150.00",
        image=images.prepare_product_image(upload()),
    )


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_convert(fmt):
    result = images.prepare_product_image(upload(fmt))

    assert result.name.endswith(".webp")
    assert UUID(result.name[:-5]).version == 4
    assert result.size <= 200_000

    with Image.open(result) as photo:
        assert photo.format == "WEBP"
        assert photo.size == (80, 60)


def test_corrupt_image():
    with pytest.raises(ValidationError, match="valid JPEG"):
        images.prepare_product_image(SimpleUploadedFile("rice.jpg", b"broken"))


def test_upload_limit():
    data = upload().read().ljust(500_000, b"\0")

    images.prepare_product_image(SimpleUploadedFile("rice.png", data))

    with pytest.raises(ValidationError, match="500 KB"):
        images.prepare_product_image(SimpleUploadedFile("rice.png", data + b"x"))


def test_output_limit(monkeypatch):
    monkeypatch.setattr(images, "MAX_OUTPUT_BYTES", 1)

    with pytest.raises(ValidationError, match="200 KB"):
        images.prepare_product_image(upload())


def test_admin_upload(admin_client, rice):
    url = reverse("admin:catalog_product_change", args=[rice.pk])

    data = {
        "name": rice.name,
        "sku": rice.sku,
        "category": rice.category_id,
        "price": "150.00",
        "is_active": "on",
        "_save": "Save",
    }

    response = admin_client.post(
        url,
        {**data, "image": upload("JPEG", (1600, 800))},
    )

    assert response.status_code == 302

    rice.refresh_from_db()
    name = rice.image.name

    with Image.open(rice.image.path) as photo:
        assert (photo.format, photo.size) == ("WEBP", (1200, 600))

    assert admin_client.post(url, {**data, "price": "160.00"}).status_code == 302

    rice.refresh_from_db()

    assert rice.image.name == name
    assert rice.image.storage.exists(name)


@pytest.mark.parametrize("with_image", [True, False])
def test_image_api(client, rice, with_image):
    if not with_image:
        rice.image = ""
        rice.save(update_fields=["image"])

    expected = f"http://testserver{rice.image.url}" if with_image else None

    detail = client.get(reverse("product-detail", args=[rice.pk]))
    listing = client.get(reverse("product-list"))

    assert detail.status_code == listing.status_code == 200
    assert detail.json()["image"] == expected
    assert listing.json()["results"][0]["image"] == expected


def test_api_image_is_read_only(client, admin_user, rice):
    client.force_authenticate(user=admin_user)

    old = rice.image.name
    url = reverse("product-detail", args=[rice.pk])

    response = client.patch(url, {"image": None}, format="json")

    assert response.status_code == 200

    rice.refresh_from_db()

    assert rice.image.name == old


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("action", ["replace", "clear", "delete"])
def test_cleanup_after_commit(rice, action):
    storage = rice.image.storage
    old = rice.image.name

    with transaction.atomic():
        if action == "delete":
            rice.delete()
        else:
            rice.image = images.prepare_product_image(upload()) if action == "replace" else ""
            rice.save()

        assert storage.exists(old)

    assert not storage.exists(old)

    if action == "replace":
        assert storage.exists(rice.image.name)


@pytest.mark.django_db(transaction=True)
def test_rollback_keeps_image(rice):
    old = rice.image.name

    with transaction.atomic():
        rice.image = ""
        rice.save()
        transaction.set_rollback(True)

    rice.refresh_from_db()

    assert rice.image.name == old
    assert rice.image.storage.exists(old)


@pytest.mark.django_db(transaction=True)
def test_shared_image(rice):
    storage = rice.image.storage
    name = rice.image.name

    other = Product.objects.create(
        category=rice.category,
        sku="IMG-002",
        name="Rice 2",
        price="200",
        image=name,
    )

    rice.delete()

    assert storage.exists(name)

    Product.objects.filter(pk=other.pk).delete()

    assert not storage.exists(name)


@pytest.mark.django_db(transaction=True)
def test_price_patch_preserves_new_image(rice):
    serializer = ProductSerializer(
        rice,
        data={"price": "160.00"},
        partial=True,
    )
    serializer.is_valid(raise_exception=True)

    # Simulate another admin replacing the image.
    other = Product.objects.get(pk=rice.pk)
    other.image = images.prepare_product_image(upload())
    other.save()

    new_name = other.image.name

    serializer.save()

    assert serializer.data["image"] == other.image.url

    rice.refresh_from_db()

    assert str(rice.price) == "160.00"
    assert rice.image.name == new_name
    assert rice.image.storage.exists(new_name)
