"""Deterministic, idempotent database seeder matching SPEC.md Section 7.1."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from pathlib import Path
import random
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.models import (
    Address,
    Brand,
    Coupon,
    EventLog,
    LiveComment,
    LiveMetricPerMinute,
    LiveReminder,
    LiveSession,
    LiveSessionProduct,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductImage,
    ProductReview,
    ReferralClick,
    SecurityAuditLog,
    User,
    WarrantyPolicy,
)

PROVINCES = [
    ("TP. Hồ Chí Minh", 10.8231, 106.6297),
    ("Hà Nội", 21.0278, 105.8342),
    ("Đà Nẵng", 16.0544, 108.2022),
    ("Cần Thơ", 10.0452, 105.7469),
    ("Hải Phòng", 20.8449, 106.6881),
    ("Bình Dương", 11.1731, 106.6520),
    ("Đồng Nai", 10.9574, 106.8427),
    ("Bà Rịa - Vũng Tàu", 10.4114, 107.1362),
    ("Khánh Hòa", 12.2388, 109.1967),
    ("Lâm Đồng", 11.9404, 108.4583),
    ("Thừa Thiên Huế", 16.4637, 107.5909),
    ("Quảng Ninh", 21.0064, 107.2925),
    ("Nghệ An", 18.6796, 105.6813),
    ("Thanh Hóa", 19.8067, 105.7852),
    ("Long An", 10.5359, 106.4137),
    ("Tiền Giang", 10.3600, 106.3600),
    ("An Giang", 10.5216, 105.1259),
    ("Kiên Giang", 10.0125, 105.0809),
    ("Đắk Lắk", 12.6667, 108.0500),
    ("Gia Lai", 13.9833, 108.0000),
    ("Quảng Nam", 15.5394, 108.0191),
    ("Bình Định", 13.7820, 109.2197),
    ("Bắc Ninh", 21.1861, 106.0763),
    ("Thái Nguyên", 21.5672, 105.8252),
    ("Vĩnh Phúc", 21.3089, 105.6049),
    ("Hưng Yên", 20.6464, 106.0511),
]

CATEGORY_IMAGES = {
    "SMARTPHONE": "/static/images/smartphone.svg",
    "TABLET": "/static/images/tablet.svg",
    "EARPHONE": "/static/images/earphone.svg",
    "CHARGER": "/static/images/charger.svg",
    "CABLE": "/static/images/cable.svg",
}

PRODUCT_SKU_IMAGES = {
    # Smartphones (22)
    "SKU-DT-001": "/static/images/products/iphone-16-pro-max-desert.webp",
    "SKU-DT-002": "/static/images/products/iphone-16-pro-max-desert.webp",
    "SKU-DT-003": "/static/images/products/iphone-16-ultramarine.webp",
    "SKU-DT-004": "/static/images/products/iphone-16-ultramarine.webp",
    "SKU-DT-005": "/static/images/products/iphone-15-pro-blue.webp",
    "SKU-DT-006": "/static/images/products/iphone-15-pink.webp",
    "SKU-DT-007": "/static/images/products/galaxy-s25-ultra-silver.webp",
    "SKU-DT-008": "/static/images/products/galaxy-s25-plus-navy.webp",
    "SKU-DT-009": "/static/images/products/galaxy-s25-ultra-silver.webp",
    "SKU-DT-010": "/static/images/products/galaxy-z-fold6-gray.webp",
    "SKU-DT-011": "/static/images/products/galaxy-z-flip6-mint.webp",
    "SKU-DT-012": "/static/images/products/galaxy-s25-plus-navy.webp",
    "SKU-DT-013": "/static/images/products/galaxy-s25-plus-navy.webp",
    "SKU-DT-014": "/static/images/products/xiaomi-14-ultra-black.webp",
    "SKU-DT-015": "/static/images/products/xiaomi-14-ultra-black.webp",
    "SKU-DT-016": "/static/images/products/xiaomi-14-ultra-black.webp",
    "SKU-DT-017": "/static/images/products/xiaomi-14-ultra-black.webp",
    "SKU-DT-018": "/static/images/products/galaxy-s25-plus-navy.webp",
    "SKU-DT-019": "/static/images/products/oppo-find-x8-white.webp",
    "SKU-DT-020": "/static/images/products/oppo-find-x8-white.webp",
    "SKU-DT-021": "/static/images/products/oppo-find-x8-white.webp",
    "SKU-DT-022": "/static/images/products/oppo-find-x8-white.webp",
    # Tablets (10)
    "SKU-TB-001": "/static/images/products/ipad-pro-m4-black.webp",
    "SKU-TB-002": "/static/images/products/ipad-air-blue.webp",
    "SKU-TB-003": "/static/images/products/ipad-air-blue.webp",
    "SKU-TB-004": "/static/images/products/ipad-pro-m4-black.webp",
    "SKU-TB-005": "/static/images/products/galaxy-tab-s10-ultra.webp",
    "SKU-TB-006": "/static/images/products/galaxy-tab-s10-ultra.webp",
    "SKU-TB-007": "/static/images/products/galaxy-tab-s10-ultra.webp",
    "SKU-TB-008": "/static/images/products/xiaomi-pad-gray.webp",
    "SKU-TB-009": "/static/images/products/redmi-pad-pro.webp",
    "SKU-TB-010": "/static/images/products/xiaomi-pad-gray.webp",
    # Earphones (12)
    "SKU-TN-001": "/static/images/products/airpods-pro-2-white.webp",
    "SKU-TN-002": "/static/images/products/airpods-4-white.webp",
    "SKU-TN-003": "/static/images/products/airpods-4-white.webp",
    "SKU-TN-004": "/static/images/products/galaxy-buds3-pro-silver.webp",
    "SKU-TN-005": "/static/images/products/galaxy-buds3-pro-silver.webp",
    "SKU-TN-006": "/static/images/products/earbuds-anc-black.webp",
    "SKU-TN-007": "/static/images/products/airpods-4-white.webp",
    "SKU-TN-008": "/static/images/products/earbuds-anc-black.webp",
    "SKU-TN-009": "/static/images/products/airpods-pro-2-white.webp",
    "SKU-TN-010": "/static/images/products/earbuds-anc-black.webp",
    "SKU-TN-011": "/static/images/products/earbuds-anc-black.webp",
    "SKU-TN-012": "/static/images/products/earbuds-anc-black.webp",
    # Chargers (11)
    "SKU-SC-001": "/static/images/products/charger-apple-white.webp",
    "SKU-SC-002": "/static/images/products/charger-apple-white.webp",
    "SKU-SC-003": "/static/images/products/charger-samsung-black.webp",
    "SKU-SC-004": "/static/images/products/charger-samsung-black.webp",
    "SKU-SC-005": "/static/images/products/charger-gan-100w.webp",
    "SKU-SC-006": "/static/images/products/charger-gan-65w.webp",
    "SKU-SC-007": "/static/images/products/charger-gan-65w.webp",
    "SKU-SC-008": "/static/images/products/charger-apple-white.webp",
    "SKU-SC-009": "/static/images/products/charger-gan-100w.webp",
    "SKU-SC-010": "/static/images/products/charger-gan-65w.webp",
    "SKU-SC-011": "/static/images/products/charger-samsung-black.webp",
    # Cables (10)
    "SKU-CP-001": "/static/images/products/cable-apple-white-braided.webp",
    "SKU-CP-002": "/static/images/products/cable-apple-white-braided.webp",
    "SKU-CP-003": "/static/images/products/cable-apple-white-braided.webp",
    "SKU-CP-004": "/static/images/products/cable-anker-black-braided.webp",
    "SKU-CP-005": "/static/images/products/cable-silicone-pastel.webp",
    "SKU-CP-006": "/static/images/products/cable-anker-black-braided.webp",
    "SKU-CP-007": "/static/images/products/cable-baseus-gold-braided.webp",
    "SKU-CP-008": "/static/images/products/cable-baseus-gold-braided.webp",
    "SKU-CP-009": "/static/images/products/cable-silicone-pastel.webp",
    "SKU-CP-010": "/static/images/products/cable-anker-black-braided.webp",
}

LIVE_SESSION_THUMBNAILS = [
    "/static/images/products/iphone-16-pro-max-desert.webp",
    "/static/images/products/galaxy-s25-ultra-silver.webp",
    "/static/images/products/galaxy-z-fold6-gray.webp",
    "/static/images/products/ipad-pro-m4-black.webp",
    "/static/images/products/xiaomi-14-ultra-black.webp",
    "/static/images/products/airpods-pro-2-white.webp",
]


def _slugify(name: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in name)
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-")


def _reset_all_tables() -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE "
                "security_audit_logs, event_logs, referral_clicks, live_reminders, "
                "live_metrics_per_minute, live_comments, live_session_products, live_sessions, "
                "payments, order_items, orders, coupons, cart_items, carts, "
                "product_reviews, product_images, products, warranty_policies, brands, "
                "addresses, users RESTART IDENTITY CASCADE"
            )
        )


def _build_product_catalog(
    brand_map: dict[str, int], warranty_map: dict[str, int], rng: random.Random
) -> list[dict]:
    smartphones = [
        ("Apple", "iPhone 16 Pro Max 256GB", 32990000, "A18 Pro", 256, 6.9, "OLED 120Hz", 4685, 48, "iOS 18", "Titan Sa Mạc", True),
        ("Apple", "iPhone 16 Pro 128GB", 27990000, "A18 Pro", 128, 6.3, "OLED 120Hz", 3582, 48, "iOS 18", "Titan Tự Nhiên", True),
        ("Apple", "iPhone 16 Plus 256GB", 25490000, "A18", 256, 6.7, "OLED", 4674, 48, "iOS 18", "Xanh Lưu Ly", True),
        ("Apple", "iPhone 16 128GB", 21990000, "A18", 128, 6.1, "OLED", 3561, 48, "iOS 18", "Đen", True),
        ("Apple", "iPhone 15 Pro Max 256GB", 28990000, "A17 Pro", 256, 6.7, "OLED 120Hz", 4422, 48, "iOS 18", "Titan Xanh", True),
        ("Apple", "iPhone 15 128GB", 18990000, "A16 Bionic", 128, 6.1, "OLED", 3349, 48, "iOS 18", "Hồng", True),
        ("Samsung", "Galaxy S25 Ultra 256GB", 31990000, "Snapdragon 8 Elite", 256, 6.9, "AMOLED 2X", 5000, 200, "Android 15", "Titan Bạc", True),
        ("Samsung", "Galaxy S25 Plus 256GB", 24990000, "Snapdragon 8 Elite", 256, 6.7, "AMOLED 2X", 4900, 50, "Android 15", "Xanh Navy", True),
        ("Samsung", "Galaxy S24 Ultra 256GB", 25990000, "Snapdragon 8 Gen 3", 256, 6.8, "AMOLED 2X", 5000, 200, "Android 14", "Titan Xám", True),
        ("Samsung", "Galaxy Z Fold6 256GB", 38990000, "Snapdragon 8 Gen 3", 256, 7.6, "Foldable AMOLED", 4400, 50, "Android 14", "Xám", True),
        ("Samsung", "Galaxy Z Flip6 256GB", 23990000, "Snapdragon 8 Gen 3", 256, 6.7, "Foldable AMOLED", 4000, 50, "Android 14", "Xanh Mint", True),
        ("Samsung", "Galaxy A55 5G 128GB", 9490000, "Exynos 1480", 128, 6.6, "Super AMOLED", 5000, 50, "Android 14", "Xanh Băng", True),
        ("Samsung", "Galaxy A35 5G 128GB", 7490000, "Exynos 1380", 128, 6.6, "Super AMOLED", 5000, 50, "Android 14", "Đen", True),
        ("Xiaomi", "Xiaomi 14 Ultra 512GB", 27990000, "Snapdragon 8 Gen 3", 512, 6.73, "LTPO AMOLED", 5000, 50, "HyperOS", "Đen Da", True),
        ("Xiaomi", "Xiaomi 14T Pro 256GB", 15990000, "Dimensity 9300+", 256, 6.67, "AMOLED 144Hz", 5000, 50, "HyperOS", "Xám Titan", True),
        ("Xiaomi", "Redmi Note 13 Pro 5G 256GB", 8490000, "Snapdragon 7s Gen 2", 256, 6.67, "AMOLED 120Hz", 5100, 200, "HyperOS", "Tím", True),
        ("Xiaomi", "POCO X6 Pro 5G 256GB", 8990000, "Dimensity 8300 Ultra", 256, 6.67, "AMOLED 120Hz", 5000, 64, "HyperOS", "Vàng", True),
        ("Xiaomi", "Redmi 13C 128GB", 3290000, "Helio G85", 128, 6.74, "IPS LCD 90Hz", 5000, 50, "MIUI 14", "Xanh", False),
        ("OPPO", "OPPO Find X8 Pro 512GB", 27990000, "Dimensity 9400", 512, 6.78, "LTPO AMOLED", 5910, 50, "ColorOS 15", "Trắng Ngọc", True),
        ("OPPO", "OPPO Reno12 Pro 5G 512GB", 16490000, "Dimensity 7300", 512, 6.7, "AMOLED 120Hz", 5000, 50, "ColorOS 14", "Bạc", True),
        ("OPPO", "OPPO Reno12 5G 256GB", 11990000, "Dimensity 7300", 256, 6.7, "AMOLED 120Hz", 5000, 50, "ColorOS 14", "Nâu", True),
        ("OPPO", "OPPO A60 128GB", 5490000, "Snapdragon 680", 128, 6.67, "IPS LCD 90Hz", 5000, 50, "ColorOS 14", "Xanh Sóng", False),
    ]

    tablets = [
        ("Apple", "iPad Pro M4 11 inch 256GB", 28490000, "Apple M4", 256, 11.0, 8160, "iPadOS 18", "Đen Không Gian", True),
        ("Apple", "iPad Air M2 11 inch 128GB", 16490000, "Apple M2", 128, 11.0, 7606, "iPadOS 18", "Xanh Dương", False),
        ("Apple", "iPad Gen 10 64GB WiFi", 9490000, "A14 Bionic", 64, 10.9, 7606, "iPadOS 18", "Bạc", False),
        ("Apple", "iPad mini 7 A17 Pro 128GB", 13990000, "A17 Pro", 128, 8.3, 5078, "iPadOS 18", "Tím", True),
        ("Samsung", "Galaxy Tab S10 Ultra 256GB", 31990000, "Dimensity 9300+", 256, 14.6, 11200, "Android 14", "Xám", True),
        ("Samsung", "Galaxy Tab S9 FE 128GB", 9990000, "Exynos 1380", 128, 10.9, 8000, "Android 14", "Xanh Mint", True),
        ("Samsung", "Galaxy Tab A9 Plus 64GB", 5490000, "Snapdragon 695", 64, 11.0, 7040, "Android 14", "Đen", False),
        ("Xiaomi", "Xiaomi Pad 6S Pro 256GB", 14990000, "Snapdragon 8 Gen 2", 256, 12.4, 10000, "HyperOS", "Xám", False),
        ("Xiaomi", "Redmi Pad Pro 128GB", 7290000, "Snapdragon 7s Gen 2", 128, 12.1, 10000, "HyperOS", "Xanh", False),
        ("OPPO", "OPPO Pad Neo 128GB", 6490000, "Helio G99", 128, 11.4, 8000, "ColorOS", "Xám", True),
    ]

    earphones = [
        ("Apple", "AirPods Pro 2 USB-C", 5990000, "Bluetooth 5.3", True, 30, True),
        ("Apple", "AirPods 4 ANC", 4490000, "Bluetooth 5.3", True, 30, True),
        ("Apple", "AirPods 4 Standard", 3290000, "Bluetooth 5.3", False, 30, True),
        ("Samsung", "Galaxy Buds3 Pro", 4990000, "Bluetooth 5.4", True, 30, True),
        ("Samsung", "Galaxy Buds3", 3490000, "Bluetooth 5.4", True, 24, True),
        ("Samsung", "Galaxy Buds FE", 1690000, "Bluetooth 5.2", True, 21, True),
        ("Xiaomi", "Xiaomi Buds 5", 2490000, "Bluetooth 5.4", True, 39, True),
        ("Xiaomi", "Redmi Buds 5 Pro", 1590000, "Bluetooth 5.3", True, 38, True),
        ("OPPO", "OPPO Enco Air4 Pro", 1890000, "Bluetooth 5.4", True, 44, True),
        ("Anker", "Soundcore Liberty 4 NC", 2190000, "Bluetooth 5.3", True, 50, True),
        ("Anker", "Soundcore R50i NC", 690000, "Bluetooth 5.4", True, 45, True),
        ("Baseus", "Baseus Bowie M2s Pro ANC", 890000, "Bluetooth 5.4", True, 35, True),
    ]

    chargers = [
        ("Apple", "Apple USB-C 20W Chính hãng", 490000, 20, 1, "USB-C", True),
        ("Apple", "Apple Dual USB-C 35W", 1390000, 35, 2, "USB-C", True),
        ("Samsung", "Samsung Super Fast 45W", 890000, 45, 1, "USB-C", True),
        ("Samsung", "Samsung Trio Adapter 65W", 1190000, 65, 3, "USB-C + USB-A", True),
        ("Anker", "Anker Prime GaN 100W 3 Cổng", 1790000, 100, 3, "USB-C + USB-A", True),
        ("Anker", "Anker Nano II 65W GaN", 950000, 65, 3, "USB-C + USB-A", True),
        ("Anker", "Anker Nano 3 30W GaN", 420000, 30, 1, "USB-C", True),
        ("Anker", "Anker PowerPort III 20W", 290000, 20, 1, "USB-C", True),
        ("Baseus", "Baseus GaN5 Pro 140W", 1590000, 140, 3, "USB-C + USB-A", True),
        ("Baseus", "Baseus GaN5 Pro 65W", 690000, 65, 3, "USB-C + USB-A", True),
        ("Xiaomi", "Xiaomi GaN Charger 67W", 750000, 67, 3, "USB-C + USB-A", True),
    ]

    cables = [
        ("Apple", "Cáp Apple USB-C to USB-C 1m 60W", 490000, 1.0, "USB-C to USB-C", "Dây dù"),
        ("Apple", "Cáp Apple USB-C to USB-C 2m 240W", 790000, 2.0, "USB-C to USB-C", "Dây dù"),
        ("Apple", "Cáp Apple USB-C to Lightning 1m", 490000, 1.0, "USB-C to Lightning", "TPE"),
        ("Anker", "Cáp Anker 333 USB-C 100W 1.8m", 290000, 1.8, "USB-C to USB-C", "Nylon bện"),
        ("Anker", "Cáp Anker PowerLine III Flow 1.8m", 390000, 1.8, "USB-C to USB-C", "Silicone mềm"),
        ("Anker", "Cáp Anker 543 Bio-Braided 240W 1.8m", 450000, 1.8, "USB-C to USB-C", "Sợi sinh học"),
        ("Baseus", "Cáp Baseus Crystal Shine 100W 2m", 190000, 2.0, "USB-C to USB-C", "Dây dù"),
        ("Baseus", "Cáp Baseus Tungsten Gold 240W 2m", 250000, 2.0, "USB-C to USB-C", "Nylon bện"),
        ("Baseus", "Cáp Baseus Glimmer LED 100W 1m", 170000, 1.0, "USB-C to USB-C", "Dây dù"),
        ("Samsung", "Cáp Samsung Type-C 5A 100W 1.8m", 290000, 1.8, "USB-C to USB-C", "TPE cao cấp"),
    ]

    rows: list[dict] = []

    for idx, item in enumerate(smartphones, start=1):
        brand, name, price, chip, storage, screen, tech, bat, cam, os_name, color, is_5g = item
        rows.append(
            {
                "sku": f"SKU-DT-{idx:03d}",
                "live_code": f"DT{idx:02d}",
                "name": name,
                "slug": _slugify(name),
                "description": f"{name} chính hãng VN/A bảo hành toàn quốc tại TechLive Store.",
                "price": Decimal(str(price)),
                "stock_quantity": rng.randint(12, 45),
                "category": "SMARTPHONE",
                "status": "ACTIVE",
                "brand_id": brand_map[brand],
                "warranty_policy_id": warranty_map["device_12m"],
                "specifications": {
                    "chipset": chip,
                    "storage_gb": storage,
                    "screen_size": screen,
                    "screen_tech": tech,
                    "battery_mah": bat,
                    "main_camera_mp": cam,
                    "os": os_name,
                    "color": color,
                    "supports_5g": is_5g,
                },
            }
        )

    for idx, item in enumerate(tablets, start=1):
        brand, name, price, chip, storage, screen, bat, os_name, color, cellular = item
        rows.append(
            {
                "sku": f"SKU-TB-{idx:03d}",
                "live_code": f"TB{idx:02d}",
                "name": name,
                "slug": _slugify(name),
                "description": f"{name} chính hãng phục vụ học tập, làm việc và giải trí.",
                "price": Decimal(str(price)),
                "stock_quantity": rng.randint(10, 35),
                "category": "TABLET",
                "status": "ACTIVE",
                "brand_id": brand_map[brand],
                "warranty_policy_id": warranty_map["device_12m"],
                "specifications": {
                    "chipset": chip,
                    "storage_gb": storage,
                    "screen_size": screen,
                    "battery_mah": bat,
                    "os": os_name,
                    "color": color,
                    "has_cellular": cellular,
                },
            }
        )

    for idx, item in enumerate(earphones, start=1):
        brand, name, price, conn, anc, bat_h, wireless = item
        rows.append(
            {
                "sku": f"SKU-TN-{idx:03d}",
                "live_code": f"TN{idx:02d}",
                "name": name,
                "slug": _slugify(name),
                "description": f"{name} âm thanh sống động, bảo hành 1 đổi 1 chính hãng.",
                "price": Decimal(str(price)),
                "stock_quantity": rng.randint(20, 60),
                "category": "EARPHONE",
                "status": "ACTIVE",
                "brand_id": brand_map[brand],
                "warranty_policy_id": warranty_map["acc_12m"],
                "specifications": {
                    "connection_type": conn,
                    "has_anc": anc,
                    "battery_life_hours": bat_h,
                    "is_wireless": wireless,
                },
            }
        )

    for idx, item in enumerate(chargers, start=1):
        brand, name, price, watt, ports, conn, fast = item
        rows.append(
            {
                "sku": f"SKU-SC-{idx:03d}",
                "live_code": f"SC{idx:02d}",
                "name": name,
                "slug": _slugify(name),
                "description": f"{name} công suất {watt}W an toàn chống quá nhiệt.",
                "price": Decimal(str(price)),
                "stock_quantity": rng.randint(25, 80),
                "category": "CHARGER",
                "status": "ACTIVE",
                "brand_id": brand_map[brand],
                "warranty_policy_id": warranty_map["acc_18m"],
                "specifications": {
                    "wattage_w": watt,
                    "number_of_ports": ports,
                    "connection_type": conn,
                    "is_fast_charge": fast,
                },
            }
        )

    for idx, item in enumerate(cables, start=1):
        brand, name, price, length_m, conn, mat = item
        rows.append(
            {
                "sku": f"SKU-CP-{idx:03d}",
                "live_code": f"CP{idx:02d}",
                "name": name,
                "slug": _slugify(name),
                "description": f"{name} bền bỉ chịu uốn gập cao, truyền tải ổn định.",
                "price": Decimal(str(price)),
                "stock_quantity": rng.randint(30, 100),
                "category": "CABLE",
                "status": "ACTIVE",
                "brand_id": brand_map[brand],
                "warranty_policy_id": warranty_map["acc_6m"],
                "specifications": {
                    "length_meters": length_m,
                    "connection_type": conn,
                    "material": mat,
                },
            }
        )

    return rows


def seed_database(*, reset: bool = False) -> dict[str, int]:
    if reset:
        _reset_all_tables()

    rng = random.Random(2026)
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        existing_products = db.scalar(select(func.count(Product.id))) or 0
        if existing_products >= 60 and not reset:
            return {
                "skipped": 1,
                "products": existing_products,
                "users": db.scalar(select(func.count(User.id))) or 0,
                "orders": db.scalar(select(func.count(Order.id))) or 0,
                "event_logs": db.scalar(select(func.count(EventLog.id))) or 0,
            }

        # 1. Brands & Warranty Policies
        brands_data = [
            ("Apple", "apple", "Hệ sinh thái iPhone, iPad, AirPods chính hãng"),
            ("Samsung", "samsung", "Galaxy S/Z Series, Tab và phụ kiện"),
            ("Xiaomi", "xiaomi", "Điện thoại, máy tính bảng cấu hình cao"),
            ("OPPO", "oppo", "Thiết kế trẻ trung, sạc siêu nhanh SuperVOOC"),
            ("Anker", "anker", "Phụ kiện sạc GaN, cáp và âm thanh hàng đầu"),
            ("Baseus", "baseus", "Phụ kiện công nghệ tối ưu chi phí"),
        ]
        brand_objs = [Brand(name=n, slug=s, description=d) for n, s, d in brands_data]
        db.add_all(brand_objs)
        db.flush()
        brand_map = {b.name: b.id for b in brand_objs}

        warranties = {
            "device_12m": WarrantyPolicy(
                name="Bảo hành Chính hãng 12 tháng",
                duration_months=12,
                coverage="Lỗi phần cứng từ nhà sản xuất, hỗ trợ 1 đổi 1 trong 30 ngày đầu.",
                exclusions="Rơi vỡ, vào nước, tự ý tháo mở máy.",
                contact_info="1900-2411",
            ),
            "acc_18m": WarrantyPolicy(
                name="Bảo hành Phụ kiện Sạc 18 tháng",
                duration_months=18,
                coverage="Đổi mới ngay khi lỗi mạch sạc, không nhận nguồn.",
                exclusions="Cháy nổ do nguồn điện không ổn định hoặc biến dạng vật lý.",
                contact_info="1900-2411",
            ),
            "acc_12m": WarrantyPolicy(
                name="Bảo hành Tai nghe 12 tháng",
                duration_months=12,
                coverage="Lỗi kết nối Bluetooth, lỗi pin hoặc loa từ nhà sản xuất.",
                exclusions="Ngấm nước vượt chuẩn IP, móp méo hộp sạc.",
                contact_info="1900-2411",
            ),
            "acc_6m": WarrantyPolicy(
                name="Bảo hành Cáp sạc 6 tháng",
                duration_months=6,
                coverage="Lỗi không nhận sạc hoặc truyền dữ liệu.",
                exclusions="Đứt gãy vật lý do tác động ngoại lực.",
                contact_info="1900-2411",
            ),
        }
        db.add_all(list(warranties.values()))
        db.flush()
        warranty_map = {k: v.id for k, v in warranties.items()}

        # 2. Users (1 Admin, 2 Hosts, 2 Staff, 55 Customers = 60 users)
        demo_pw_hash = hash_password("Password123!")
        users_to_create: list[User] = [
            User(
                full_name="Nguyễn Hiếu Kỳ Nhân (Admin)",
                email="admin@techlive.vn",
                password_hash=demo_pw_hash,
                phone="0901000001",
                role="ADMIN",
                referral_code="REF-ADMIN01",
            ),
            User(
                full_name="Trần Minh Anh (Host Live)",
                email="host1@techlive.vn",
                password_hash=demo_pw_hash,
                phone="0901000002",
                role="HOST",
                referral_code="REF-HOST001",
            ),
            User(
                full_name="Lê Hoàng Phúc (Host Live)",
                email="host2@techlive.vn",
                password_hash=demo_pw_hash,
                phone="0901000003",
                role="HOST",
                referral_code="REF-HOST002",
            ),
            User(
                full_name="Phạm Quỳnh Như (Staff)",
                email="staff1@techlive.vn",
                password_hash=demo_pw_hash,
                phone="0901000004",
                role="STAFF",
                referral_code="REF-STAFF01",
            ),
            User(
                full_name="Võ Quốc Bảo (Staff)",
                email="staff2@techlive.vn",
                password_hash=demo_pw_hash,
                phone="0901000005",
                role="STAFF",
                referral_code="REF-STAFF02",
            ),
        ]

        first_names = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ", "Đặng", "Bùi"]
        mid_names = ["Văn", "Thị", "Minh", "Ngọc", "Hoàng", "Thanh", "Gia", "Hữu", "Quốc", "Khánh"]
        last_names = ["An", "Bình", "Châu", "Dũng", "Hà", "Hùng", "Khoa", "Linh", "Mai", "Nam", "Nhi", "Phong", "Thảo", "Trang", "Vy"]

        for i in range(1, 56):
            full_name = f"{rng.choice(first_names)} {rng.choice(mid_names)} {rng.choice(last_names)}"
            users_to_create.append(
                User(
                    full_name=full_name,
                    email=f"customer{i:02d}@techlive.vn",
                    password_hash=demo_pw_hash,
                    phone=f"09{rng.randint(10000000, 99999999)}",
                    role="CUSTOMER",
                    referral_code=f"REF-CUS{i:03d}",
                )
            )
        db.add_all(users_to_create)
        db.flush()

        hosts = [u for u in users_to_create if u.role == "HOST"]
        customers = [u for u in users_to_create if u.role == "CUSTOMER"]

        # Addresses distributed across 26 provinces
        addresses: list[Address] = []
        for idx, cust in enumerate(customers):
            prov_name, lat, lng = PROVINCES[idx % len(PROVINCES)]
            addresses.append(
                Address(
                    user_id=cust.id,
                    receiver_name=cust.full_name,
                    receiver_phone=cust.phone or "0901234567",
                    province=prov_name,
                    district=f"Quận/Huyện Trung tâm {(idx % 5) + 1}",
                    ward=f"Phường {(idx % 12) + 1}",
                    street_detail=f"{rng.randint(1, 250)} Đường Lê Lợi",
                    is_default=True,
                    latitude=lat + rng.uniform(-0.04, 0.04),
                    longitude=lng + rng.uniform(-0.04, 0.04),
                )
            )
        db.add_all(addresses)
        db.flush()
        addr_by_user = {a.user_id: a for a in addresses}

        # 3. 65 Products + Images + 135 Reviews
        product_rows = _build_product_catalog(brand_map, warranty_map, rng)
        products = [Product(**row) for row in product_rows]
        db.add_all(products)
        db.flush()

        images = [
            ProductImage(
                product_id=p.id,
                image_url=PRODUCT_SKU_IMAGES.get(p.sku, CATEGORY_IMAGES[p.category]),
                is_primary=True,
                sort_order=0,
            )
            for p in products
        ]
        db.add_all(images)

        review_texts = [
            "Sản phẩm chính hãng nguyên seal, giao hàng rất nhanh.",
            "Chốt trên phiên Live giá tốt hơn cửa hàng, đóng gói cẩn thận.",
            "Pin trâu, màn hình sắc nét, nhân viên tư vấn nhiệt tình.",
            "Sạc nhanh ổn định, không bị nóng máy, rất đáng tiền.",
            "Âm thanh chống ồn tốt, kết nối cực nhanh.",
        ]
        reviews: list[ProductReview] = []
        for p in products:
            for _ in range(rng.randint(2, 3)):
                reviewer = rng.choice(customers)
                reviews.append(
                    ProductReview(
                        reviewer_id=reviewer.id,
                        product_id=p.id,
                        rating=rng.choices([5, 4, 3], weights=[70, 22, 8])[0],
                        content=rng.choice(review_texts),
                        created_at=now - timedelta(days=rng.randint(1, 160)),
                    )
                )
        db.add_all(reviews)

        # 4. 12 Historical Live Sessions + 1 Demo Ready Session
        live_sessions: list[LiveSession] = []
        for s_idx in range(1, 13):
            days_ago = 170 - (s_idx - 1) * 14
            start_dt = now - timedelta(days=days_ago, hours=2)
            end_dt = start_dt + timedelta(minutes=55)
            live_sessions.append(
                LiveSession(
                    host_id=hosts[s_idx % len(hosts)].id,
                    title=f"TechLive Mega Deal #{s_idx:02d} — Săn Flash Sale Công Nghệ",
                    slug=f"techlive-mega-deal-{s_idx:02d}",
                    description="Phiên phát sóng giới thiệu điện thoại và phụ kiện giảm sâu độc quyền.",
                    video_url="/static/video/demo-live.webm",
                    thumbnail_url=LIVE_SESSION_THUMBNAILS[(s_idx - 1) % len(LIVE_SESSION_THUMBNAILS)],
                    status="ENDED",
                    scheduled_at=start_dt - timedelta(minutes=10),
                    started_at=start_dt,
                    ended_at=end_dt,
                    pinned_product_id=products[(s_idx * 3) % len(products)].id,
                )
            )

        demo_live = LiveSession(
            host_id=hosts[0].id,
            title="Siêu Sale Công Nghệ Tháng 12 — Chốt #MUA Nhận Voucher 5 Phút",
            slug="sieu-sale-cong-nghe-thang-12",
            description="Phiên Livestream sẵn sàng trình diễn chốt đơn tự động, Flash Voucher và Referral.",
            video_url="/static/video/demo-live.webm",
            thumbnail_url="/static/images/products/iphone-16-pro-max-desert.webp",
            status="SCHEDULED",
            scheduled_at=now + timedelta(hours=1),
            pinned_product_id=products[0].id,
        )
        live_sessions.append(demo_live)
        db.add_all(live_sessions)
        db.flush()

        ended_sessions = live_sessions[:-1]

        # Attach products, metrics, reminders, and sample comments to Live Sessions
        session_products: list[LiveSessionProduct] = []
        metrics: list[LiveMetricPerMinute] = []
        comments: list[LiveComment] = []
        reminders: list[LiveReminder] = []

        for sess in live_sessions:
            picked = rng.sample(products[:30], 8)
            for sort_i, prod in enumerate(picked):
                session_products.append(
                    LiveSessionProduct(
                        live_session_id=sess.id,
                        product_id=prod.id,
                        live_price=(prod.price * Decimal("0.92")).quantize(Decimal("1000")),
                        live_quota=20,
                        sold_in_live=rng.randint(4, 15) if sess.status == "ENDED" else 0,
                        sort_order=sort_i,
                    )
                )

            if sess.status == "ENDED" and sess.started_at is not None:
                base_ccv = rng.randint(65, 130)
                for minute in range(50):
                    wave = int(45 * (1 - abs(minute - 25) / 25))
                    ccv = max(25, base_ccv + wave + rng.randint(-12, 18))
                    cmt_cnt = max(4, int(ccv * rng.uniform(0.12, 0.25)))
                    ord_cnt = rng.choices([0, 1, 2, 3], weights=[40, 35, 18, 7])[0]
                    rev = Decimal(str(ord_cnt * rng.randint(1800, 22000) * 1000))
                    metrics.append(
                        LiveMetricPerMinute(
                            live_session_id=sess.id,
                            recorded_minute=sess.started_at + timedelta(minutes=minute),
                            ccv_count=ccv,
                            comment_count=cmt_cnt,
                            order_count=ord_cnt,
                            revenue_amount=rev,
                        )
                    )
                for _ in range(15):
                    u = rng.choice(customers)
                    p = rng.choice(picked)
                    is_ord = rng.random() < 0.4
                    comments.append(
                        LiveComment(
                            live_session_id=sess.id,
                            user_id=u.id,
                            content=f"#MUA {p.live_code} 1" if is_ord else "Shop ơi sản phẩm này có hỗ trợ trả góp không?",
                            is_order_syntax=is_ord,
                            parsed_live_code=p.live_code if is_ord else None,
                            parsed_qty=1 if is_ord else None,
                            created_at=sess.started_at + timedelta(minutes=rng.randint(1, 48)),
                        )
                    )

        for cust in customers[:18]:
            reminders.append(
                LiveReminder(
                    live_session_id=demo_live.id,
                    email=cust.email,
                    user_id=cust.id,
                    utm_source=rng.choice(["tiktok", "facebook", "google_seo", "referral"]),
                    utm_campaign="flash_sale_thang12",
                    is_notified=False,
                )
            )
        db.add_all(session_products)
        db.add_all(metrics)
        db.add_all(comments)
        db.add_all(reminders)

        # 5. Coupons (Standard, Flash Live, Referral)
        coupons = [
            Coupon(
                code="TECH10",
                discount_type="PERCENT",
                discount_value=Decimal("10"),
                min_order_amount=Decimal("2000000"),
                max_discount_amount=Decimal("1500000"),
                start_at=now - timedelta(days=30),
                end_at=now + timedelta(days=90),
                usage_limit=500,
                used_count=42,
                voucher_type="STANDARD",
            ),
            Coupon(
                code="GIAM200K",
                discount_type="FIXED_AMOUNT",
                discount_value=Decimal("200000"),
                min_order_amount=Decimal("1500000"),
                start_at=now - timedelta(days=30),
                end_at=now + timedelta(days=90),
                usage_limit=300,
                used_count=28,
                voucher_type="STANDARD",
            ),
            Coupon(
                code="LIVE5P-DEMO",
                discount_type="PERCENT",
                discount_value=Decimal("15"),
                min_order_amount=Decimal("1000000"),
                max_discount_amount=Decimal("2000000"),
                start_at=now - timedelta(days=1),
                end_at=now + timedelta(days=30),
                usage_limit=100,
                used_count=12,
                voucher_type="FLASH_LIVE",
                live_session_id=demo_live.id,
            ),
            Coupon(
                code="REF100K",
                discount_type="FIXED_AMOUNT",
                discount_value=Decimal("100000"),
                min_order_amount=Decimal("500000"),
                start_at=now - timedelta(days=30),
                end_at=now + timedelta(days=90),
                usage_limit=500,
                used_count=19,
                voucher_type="REFERRAL",
            ),
        ]
        db.add_all(coupons)
        db.flush()

        # 6. 360 Orders across the last 6 months (WEB + LIVE)
        utm_sources = ["tiktok", "facebook", "google_seo", "email_reminder", "referral", "direct"]
        cancel_reasons = [
            "Quá thời gian giữ hàng 15 phút sau Live",
            "Khách thay đổi địa chỉ nhận hàng",
            "Đặt nhầm phiên bản dung lượng",
            "Hủy để áp thêm Flash Voucher",
        ]
        created_orders: list[Order] = []

        for ord_idx in range(1, 361):
            cust = rng.choice(customers)
            addr = addr_by_user[cust.id]
            is_live = rng.random() < 0.48
            sess = rng.choice(ended_sessions) if is_live else None
            created_at = (
                (sess.started_at + timedelta(minutes=rng.randint(2, 50)))
                if (sess and sess.started_at)
                else (now - timedelta(days=rng.randint(1, 180), hours=rng.randint(0, 23)))
            )

            if is_live:
                status_val = rng.choices(
                    ["DELIVERED", "CONFIRMED", "SHIPPING", "CANCELLED"],
                    weights=[62, 12, 6, 20],
                )[0]
            else:
                status_val = rng.choices(
                    ["DELIVERED", "CONFIRMED", "SHIPPING", "CANCELLED"],
                    weights=[74, 10, 6, 10],
                )[0]

            chosen_prods = rng.sample(products, rng.choices([1, 2], weights=[75, 25])[0])
            subtotal = Decimal("0")
            items_list: list[OrderItem] = []
            for p in chosen_prods:
                qty = rng.choices([1, 2], weights=[85, 15])[0]
                u_price = (p.price * Decimal("0.92")).quantize(Decimal("1000")) if is_live else p.price
                line = u_price * qty
                subtotal += line
                items_list.append(
                    OrderItem(
                        product_id=p.id,
                        product_name_snapshot=p.name,
                        unit_price=u_price,
                        quantity=qty,
                        subtotal=line,
                    )
                )

            discount = Decimal("200000") if (subtotal >= 2000000 and rng.random() < 0.35) else Decimal("0")
            ship_fee = Decimal("0") if subtotal >= 5000000 else Decimal(str(rng.choice([15000, 25000, 35000])))
            total_amt = max(Decimal("0"), subtotal - discount + ship_fee)
            order_code = f"ORD-{created_at.strftime('%Y%m%d')}-{ord_idx:04d}"

            inv_hash = None
            if status_val in ("CONFIRMED", "SHIPPING", "DELIVERED"):
                inv_hash = hashlib.sha256(f"{order_code}|{total_amt}|seed".encode()).hexdigest()

            utm_src = rng.choices(utm_sources, weights=[28, 22, 18, 12, 10, 10])[0]
            ref_user = rng.choice(customers).id if utm_src == "referral" else None

            gateway = rng.choices(["VNPAY", "VIETQR", "COD"], weights=[40, 35, 25])[0]
            method = "COD" if gateway == "COD" else ("BANK_TRANSFER" if gateway == "VIETQR" else "E_WALLET")
            pay_status = "SUCCESS" if status_val in ("CONFIRMED", "SHIPPING", "DELIVERED") else ("FAILED" if rng.random() < 0.4 else "PENDING")

            order = Order(
                order_code=order_code,
                user_id=cust.id,
                shipping_address_id=addr.id,
                receiver_name=addr.receiver_name,
                receiver_phone=addr.receiver_phone,
                shipping_address_text=f"{addr.street_detail}, {addr.ward}, {addr.district}",
                shipping_province=addr.province,
                shipping_lat=addr.latitude,
                shipping_lng=addr.longitude,
                subtotal_amount=subtotal,
                discount_amount=discount,
                shipping_fee=ship_fee,
                total_amount=total_amt,
                status=status_val,
                order_source="LIVE" if is_live else "WEB",
                live_session_id=sess.id if sess else None,
                utm_source=utm_src,
                utm_campaign=f"campaign_{created_at.strftime('%Y%m')}",
                referrer_user_id=ref_user,
                cancel_reason=rng.choice(cancel_reasons) if status_val == "CANCELLED" else None,
                invoice_hash=inv_hash,
                created_at=created_at,
                updated_at=created_at,
                items=items_list,
                payment=Payment(
                    method=method,
                    gateway=gateway,
                    amount=total_amt,
                    transaction_ref=f"TXN-{ord_idx:06d}" if pay_status == "SUCCESS" else None,
                    status=pay_status,
                    checksum_valid=False if (pay_status == "FAILED" and rng.random() < 0.25) else True,
                    error_code="INVALID_CHECKSUM" if pay_status == "FAILED" else None,
                    paid_at=created_at + timedelta(minutes=3) if pay_status == "SUCCESS" else None,
                    created_at=created_at,
                ),
            )
            created_orders.append(order)
        db.add_all(created_orders)
        db.flush()

        # 7. 5,200 Event Logs (realistic funnel ratios)
        event_distribution = [
            ("page_view", 1800),
            ("product_view", 1250),
            ("join_live", 780),
            ("add_to_cart", 520),
            ("comment_order", 260),
            ("begin_checkout", 310),
            ("purchase", 210),
            ("share_live", 70),
        ]
        event_logs: list[EventLog] = []
        for evt_type, count in event_distribution:
            for j in range(count):
                evt_time = now - timedelta(days=rng.randint(0, 180), minutes=rng.randint(0, 1439))
                utm_src = rng.choices(utm_sources, weights=[28, 22, 18, 12, 10, 10])[0]
                event_logs.append(
                    EventLog(
                        session_id=f"sess_{rng.randint(100000, 999999)}",
                        user_id=rng.choice(customers).id if rng.random() < 0.65 else None,
                        event_type=evt_type,
                        target_id=str(rng.choice(products).id),
                        utm_source=utm_src,
                        utm_medium="social" if utm_src in ("tiktok", "facebook") else "organic",
                        utm_campaign=f"campaign_{evt_time.strftime('%Y%m')}",
                        device_type=rng.choices(["mobile", "desktop", "tablet"], weights=[64, 30, 6])[0],
                        ip_address=f"113.161.{rng.randint(1, 250)}.{rng.randint(1, 250)}",
                        created_at=evt_time,
                    )
                )
        db.add_all(event_logs)

        # 8. 160 Referral Clicks (valid + anti-fraud invalid clicks)
        ref_clicks: list[ReferralClick] = []
        for r_idx in range(160):
            referrer = rng.choice(customers)
            is_valid = rng.random() < 0.78
            ref_clicks.append(
                ReferralClick(
                    referrer_user_id=referrer.id,
                    live_session_id=rng.choice(live_sessions).id,
                    visitor_ip=f"14.169.{rng.randint(1, 200)}.{rng.randint(1, 200)}",
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                    is_valid=is_valid,
                    invalid_reason=None if is_valid else rng.choice(["DUPLICATE_IP_24H", "SELF_REFERRAL"]),
                    created_at=now - timedelta(days=rng.randint(0, 90)),
                )
            )
        db.add_all(ref_clicks)

        # 9. 90 Security Audit Logs
        sec_categories = [
            ("LOGIN_FAILED", "LOW"),
            ("ACCOUNT_LOCKED", "HIGH"),
            ("RATE_LIMIT_HIT", "MEDIUM"),
            ("PAYMENT_CHECKSUM_FAIL", "CRITICAL"),
            ("SUSPICIOUS_CANCEL", "HIGH"),
            ("INVALID_REFERRAL_CLICK", "MEDIUM"),
            ("ADMIN_ACTION", "LOW"),
        ]
        sec_logs: list[SecurityAuditLog] = []
        for _ in range(90):
            cat, sev = rng.choices(sec_categories, weights=[28, 12, 16, 8, 12, 14, 10])[0]
            sec_logs.append(
                SecurityAuditLog(
                    user_id=rng.choice(customers).id if rng.random() < 0.7 else None,
                    ip_address=f"171.244.{rng.randint(1, 30)}.{rng.randint(1, 250)}",
                    event_category=cat,
                    severity=sev,
                    details={"source": "seed", "note": f"Simulated {cat} event"},
                    created_at=now - timedelta(days=rng.randint(0, 60)),
                )
            )
        db.add_all(sec_logs)
        db.commit()

        return {
            "skipped": 0,
            "products": len(products),
            "users": len(users_to_create),
            "live_sessions": len(live_sessions),
            "orders": len(created_orders),
            "event_logs": len(event_logs),
            "referral_clicks": len(ref_clicks),
            "security_audit_logs": len(sec_logs),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed TechLive Store PostgreSQL database.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Truncate existing tables before reseeding.",
    )
    args = parser.parse_args()
    summary = seed_database(reset=args.reset)
    if summary.get("skipped"):
        print(f"Database already seeded (products={summary['products']}, users={summary['users']}, orders={summary['orders']}). Skipping.")
    else:
        print(
            "Seed completed: "
            f"products={summary['products']}, users={summary['users']}, "
            f"live_sessions={summary['live_sessions']}, orders={summary['orders']}, "
            f"event_logs={summary['event_logs']}, referral_clicks={summary['referral_clicks']}, "
            f"security_audit_logs={summary['security_audit_logs']}"
        )


if __name__ == "__main__":
    main()
