import os
from decimal import Decimal
from getpass import getpass

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.models import Inventory, Warehouse
from apps.inventory.services import add_stock


class Command(BaseCommand):
    help = "Create demo data for QuickCart"

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data can only be created in development mode.")

        password = os.environ.get("QUICKCART_DEMO_PASSWORD")

        if not password:
            password = getpass("Enter password for demo users: ")

        if len(password) < 8:
            raise CommandError("Demo password must contain at least 8 characters.")

        self.stdout.write("Seeding QuickCart demo data...")

        # ==================== CATEGORIES ====================

        category_names = [
            "Grocery",
            "Dairy",
            "Fruits",
            "Vegetables",
            "Beverages",
        ]

        categories = {}

        for name in category_names:
            category, _ = Category.objects.get_or_create(
                name=name,
            )
            categories[name] = category

        self.stdout.write(self.style.SUCCESS("Categories ready."))

        # ==================== PRODUCTS ====================

        product_data = [
            ("DEMO-RICE", "Rice", "Grocery", "150.00"),
            ("DEMO-SUGAR", "Sugar", "Grocery", "110.00"),
            ("DEMO-SALT", "Salt", "Grocery", "25.00"),
            ("DEMO-OIL", "Cooking Oil", "Grocery", "250.00"),
            ("DEMO-MILK", "Milk", "Dairy", "100.00"),
            ("DEMO-BUTTER", "Butter", "Dairy", "220.00"),
            ("DEMO-CHEESE", "Cheese", "Dairy", "350.00"),
            ("DEMO-YOGURT", "Yogurt", "Dairy", "80.00"),
            ("DEMO-APPLE", "Apple", "Fruits", "200.00"),
            ("DEMO-BANANA", "Banana", "Fruits", "120.00"),
            ("DEMO-ORANGE", "Orange", "Fruits", "180.00"),
            ("DEMO-MANGO", "Mango", "Fruits", "250.00"),
            ("DEMO-POTATO", "Potato", "Vegetables", "60.00"),
            ("DEMO-TOMATO", "Tomato", "Vegetables", "90.00"),
            ("DEMO-ONION", "Onion", "Vegetables", "100.00"),
            ("DEMO-CARROT", "Carrot", "Vegetables", "80.00"),
            ("DEMO-WATER", "Mineral Water", "Beverages", "25.00"),
            ("DEMO-COLA", "Cola", "Beverages", "70.00"),
            ("DEMO-JUICE", "Fruit Juice", "Beverages", "120.00"),
            ("DEMO-TEA", "Tea", "Beverages", "200.00"),
        ]

        products = []

        for sku, name, category_name, price in product_data:
            product, _ = Product.objects.get_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "category": categories[category_name],
                    "price": Decimal(price),
                },
            )

            products.append(product)

        self.stdout.write(self.style.SUCCESS("Products ready."))

        # ==================== WAREHOUSES ====================

        warehouse_data = [
            ("Demo Thimi Warehouse", "Thimi"),
            ("Demo Baneshwor Warehouse", "Baneshwor"),
            ("Demo Patan Warehouse", "Patan"),
        ]

        warehouses = []

        for name, area in warehouse_data:
            warehouse, _ = Warehouse.objects.get_or_create(
                name=name,
                defaults={"area": area},
            )

            warehouses.append(warehouse)

        self.stdout.write(self.style.SUCCESS("Warehouses ready."))

        # ==================== ADMIN ====================

        admin_user, _ = User.objects.get_or_create(
            email="admin@quickcart.test",
            defaults={
                "role": User.Role.ADMIN,
                "password": lambda: make_password(password),
            },
        )

        if admin_user.role != User.Role.ADMIN:
            raise CommandError("Demo admin has an incorrect role.")

        # ==================== CUSTOMERS ====================

        for number in range(1, 3):
            User.objects.get_or_create(
                email=f"customer{number}@quickcart.test",
                defaults={
                    "role": User.Role.CUSTOMER,
                    "password": lambda: make_password(password),
                },
            )

        # ==================== PACKERS AND RIDERS ====================

        for number, warehouse in enumerate(warehouses, start=1):
            User.objects.get_or_create(
                email=f"packer{number}@quickcart.test",
                defaults={
                    "role": User.Role.PACKER,
                    "warehouse": warehouse,
                    "password": lambda: make_password(password),
                },
            )

            User.objects.get_or_create(
                email=f"rider{number}@quickcart.test",
                defaults={
                    "role": User.Role.RIDER,
                    "warehouse": warehouse,
                    "password": lambda: make_password(password),
                },
            )

        self.stdout.write(self.style.SUCCESS("Demo users ready."))

        # ==================== INVENTORY ====================

        for warehouse in warehouses:
            for product in products:
                _, created = Inventory.objects.get_or_create(
                    warehouse=warehouse,
                    product=product,
                )

                if created:
                    add_stock(
                        warehouse=warehouse,
                        product=product,
                        quantity=100,
                        user=admin_user,
                    )

        self.stdout.write(self.style.SUCCESS("Inventory ready."))

        # ==================== SUCCESS ====================

        self.stdout.write(self.style.SUCCESS("QuickCart demo data seeded successfully!"))
