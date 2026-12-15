# BẢN ĐẶC TẢ KỸ THUẬT HỆ THỐNG (SPEC.md)
## Đề tài E1: Hệ thống TMĐT Tích hợp Livestream Bán hàng & Chốt đơn Tự động

- **Học phần:** Thương mại điện tử (`ECOM430984`) — Trường ĐH Sư phạm Kỹ thuật TP.HCM (HCM-UTE)
- **Giảng viên hướng dẫn:** ThS. Đoàn Minh Trí
- **Sinh viên phụ trách kỹ thuật (Full-stack):** Nguyễn Hiếu Kỳ Nhân — MSSV: `24110290`
- **Thương hiệu mẫu (Brand Name):** **TechLive Store** (Điện thoại, Máy tính bảng & Phụ kiện chính hãng)
- **Phiên bản tài liệu:** `v1.1` — Đã cập nhật đồng bộ 100% với mã nguồn hoàn thiện (Sprint 1–5, 78/78 tests pass)

---

## 1. Định nghĩa Hệ thống & Bài toán Nghiệp vụ (Bám sát Mục I.1 Đề cương)

### 1.1. Bảng tóm tắt định nghĩa hệ thống

| Thành phần | Nội dung triển khai |
|---|---|
| **Mô hình TMĐT** | **B2C Social Commerce** (Bán lẻ trực tuyến kết hợp phát sóng trực tiếp Livestream và chốt đơn tự động từ bình luận) |
| **Ngách sản phẩm** | Điện thoại thông minh (`SMARTPHONE`), Máy tính bảng (`TABLET`), Tai nghe (`EARPHONE`), Củ sạc (`CHARGER`), Cáp sạc (`CABLE`) — quy mô 60–80 sản phẩm |
| **Đối tượng người dùng** | 1. Khách hàng mua lẻ (`CUSTOMER`)<br>2. Người dẫn phiên Live / Nhân viên bán hàng (`HOST` / `STAFF`)<br>3. Quản trị viên hệ thống & phân tích kinh doanh (`ADMIN`) |
| **Dịch vụ TMĐT tích hợp (4 dịch vụ)** | 1. **Thời gian thực:** WebSocket cho phòng Livestream, ghim sản phẩm, đồng bộ Flash Voucher và Dashboard.<br>2. **Thanh toán điện tử:** Cổng VNPay Sandbox (HMAC-SHA512) & VietQR động có kiểm tra chữ ký điện tử (HMAC-SHA256).<br>3. **Chứng từ điện tử & QR:** Xuất hóa đơn điện tử PDF nhúng mã QR xác thực toàn vẹn (SHA-256).<br>4. **Bản đồ & Định vị:** Leaflet.js + OSRM API tính khoảng cách và phí vận chuyển tự động từ kho cửa hàng đến địa chỉ nhận. |
| **Kênh Tiếp thị số & SEO** | Technical SEO & On-page SEO (Slug, Meta/OG tags, `robots.txt`, `sitemap.xml`, JSON-LD `Product`/`Review`/`BreadcrumbList`), Landing Page thông báo lịch Live gắn UTM + Email nhắc lịch tự động, Flash Voucher 5 phút trong phiên Live, Link chia sẻ phòng Live nhận quà (Referral), Hệ thống Event Tracking tự xây dựng. |
| **Bài toán Trực quan hóa (BI Dashboard)** | 1. Real-time Dual-axis Timeline (CCV + tốc độ bình luận vs doanh thu theo phút).<br>2. Biểu đồ Phễu chuyển đổi (Funnel).<br>3. Tỷ lệ chốt đơn thành công vs hủy đơn sau Live.<br>4. Nguồn Traffic & Doanh thu theo UTM kết hợp Bản đồ đơn hàng theo tỉnh/thành (Geo-map).<br>5. Giám sát An toàn Vận hành (lỗi thanh toán, đăng nhập bất thường, hủy đơn bất thường, spam/click ảo). |

### 1.2. Chuỗi giá trị & Quy trình giao dịch cốt lõi (6 bước)
1. **Thu hút (Acquisition):** Khách tiếp cận qua tìm kiếm tự nhiên (SEO), Landing Page lịch Live gắn tham số `utm_source`/`utm_campaign`, Email nhắc lịch hoặc link chia sẻ Referral của bạn bè.
2. **Tương tác & Khám phá (Engagement):** Khách xem danh mục sản phẩm trên web hoặc tham gia phòng Livestream xem Host giới thiệu sản phẩm đang ghim và săn Flash Voucher 5 phút.
3. **Đặt hàng & Giữ tồn kho (Order & Inventory Locking):**
   - *Luồng Web:* Thêm sản phẩm vào giỏ $\rightarrow$ Checkout $\rightarrow$ Áp mã giảm giá $\rightarrow$ Tính phí ship theo bản đồ.
   - *Luồng Live (đặc thù E1):* Comment cú pháp `#MUA <mã_live> <số_lượng>` (VD: `#MUA DT01 1`) $\rightarrow$ Hệ thống tự bắt cú pháp, khóa tồn kho tạm thời trong 15 phút bằng giao dịch CSDL, tạo đơn nháp và bật hộp thoại thanh toán ngay trong phòng Live.
4. **Thanh toán & Xác thực (Payment):** Thanh toán qua VNPay Sandbox, VietQR động hoặc COD; hệ thống xác minh chữ ký toàn vẹn (`HMAC`) trước khi chuyển trạng thái đơn sang `CONFIRMED`.
5. **Xuất chứng từ & Giao nhận (Fulfillment):** Sinh mã băm xác thực hóa đơn (`invoice_hash`), xuất hóa đơn PDF kèm mã QR cho khách quét kiểm tra trạng thái thật của đơn hàng; cập nhật trạng thái `PROCESSING` $\rightarrow$ `SHIPPING` $\rightarrow$ `DELIVERED`.
6. **Hậu mãi & Đo lường (Retention & Analytics):** Khách viết đánh giá sản phẩm (`ProductReview`); toàn bộ dữ liệu giao dịch và hành vi đổ trực tiếp vào trang Admin BI Dashboard để phân tích và ra quyết định.

---

## 2. Công nghệ & Kiến trúc Hệ thống

### 2.1. Tech Stack chốt sử dụng
- **Ngôn ngữ & Backend:** Python 3.14, **FastAPI**, Uvicorn (ASGI), WebSocket (`async/await`).
- **ORM & Migration:** SQLAlchemy 2.0 (đồng bộ với `psycopg` v3: `create_engine`, `SessionLocal`, `Session` cho HTTP endpoints; kết hợp `async/await` cho WebSocket phòng Live và tác vụ nền `reservation_sweeper_loop`), Alembic.
- **Cơ sở dữ liệu:** **PostgreSQL 17** (hỗ trợ `SELECT ... FOR UPDATE` chống bán âm kho, `JSONB` cho thông số sản phẩm đa hình, hàm cửa sổ SQL cho BI Dashboard).
- **Frontend & SEO:** Server-Side Rendering (**Jinja2** + HTML5 semantic + **Tailwind CSS** + **Vanilla JS** gọn nhẹ cho WebSocket, đếm ngược Flash Voucher, Event Tracking và ECharts).
- **Trực quan hóa:** **Apache ECharts 5** (hỗ trợ lọc động, Tooltip đa chiều, Cross-filtering, GeoJSON bản đồ Việt Nam).
- **Dịch vụ tích hợp miễn phí:**
  - Thanh toán: **VNPay Sandbox** (HMAC-SHA512) + **VietQR động** (chuẩn URL `img.vietqr.io` + webhook xác nhận ký HMAC nội bộ cho môi trường demo).
  - Bản đồ & định tuyến: **Leaflet.js** + OpenStreetMap + **OSRM public API** (có công thức Haversine dự phòng nếu OSRM chậm/mất mạng khi bảo vệ).
  - PDF & QR: **ReportLab** + thư viện `qrcode` (Pillow) sinh hóa đơn PDF sắc nét trên Windows không phụ thuộc GTK.
  - Email: **Gmail SMTP** (`aiosmtplib` / `smtplib`) kèm chế độ ghi log hộp thư ra file/DB nếu chạy offline.

### 2.2. Kiến trúc Phân tầng (Layered Architecture)
Thư mục mã nguồn đặt tại: `C:\Users\Admin\IdeaProjects\tmdt-e1-livestream\`

```text
tmdt-e1-livestream/
├── app/
│   ├── main.py                  # Entry point FastAPI, middleware bảo mật, mount static/routers
│   ├── core/
│   │   ├── config.py            # Đọc biến môi trường (.env), cấu hình DB, JWT, VNPay, VietQR, SMTP
│   │   ├── database.py          # SQLAlchemy 2.0 Engine (psycopg v3), SessionLocal, get_db
│   │   ├── security.py          # Bcrypt hash, JWT HttpOnly cookie, phân quyền RBAC
│   │   ├── security_hardening.py# CSRF helpers, API Rate Limiter, phát hiện hủy đơn Live bất thường
│   │   └── websocket_manager.py # Quản lý kết nối phòng Live (CCV theo viewer duy nhất, broadcast chat/pin/voucher)
│   ├── models/                  # SQLAlchemy ORM models (21 bảng PostgreSQL)
│   │   ├── user.py              # User, Address
│   │   ├── product.py           # Brand, WarrantyPolicy, Product, ProductImage, ProductReview
│   │   ├── order.py             # Cart, CartItem, Coupon, Order, OrderItem, Payment
│   │   ├── livestream.py        # LiveSession, LiveSessionProduct, LiveComment, LiveMetricPerMinute
│   │   ├── marketing.py         # LiveReminder, ReferralClick, EventLog
│   │   └── security_log.py      # SecurityAuditLog
│   ├── schemas/                 # Pydantic v2 DTO (validation input/output)
│   ├── repositories/            # Tầng truy vấn CSDL (SQLAlchemy queries, Row-locking, BI SQL)
│   ├── services/                # Tầng nghiệp vụ lõi (AuthService, ProductService, OrderService, LiveService,
│   │                            # LiveOrderParser, PaymentService, InvoicePdfService, ShippingService,
│   │                            # MarketingService, AnalyticsService, EmailService, ReservationSweeper)
│   ├── routers/
│   │   ├── pages.py             # Các route SSR Jinja2 (Trang chủ, Sản phẩm, Live, Checkout, Xác thực QR, Admin)
│   │   ├── auth.py              # API Đăng ký, Đăng nhập, Đăng xuất, Hồ sơ, Sổ địa chỉ
│   │   ├── catalog.py           # API Sản phẩm, Tìm kiếm/Lọc JSONB, Đánh giá
│   │   ├── orders.py            # API Giỏ hàng, Checkout, Mã giảm giá, Áp Flash Voucher, Quản trị đơn hàng
│   │   ├── payments.py          # API VNPay Sandbox, VietQR HMAC, Callback xác thực & Xuất hóa đơn PDF
│   │   ├── shipping.py          # API Tính khoảng cách & phí vận chuyển (Leaflet + OSRM/Haversine)
│   │   ├── livestream.py        # API & WebSocket phòng Live, Host control, Flash Voucher 5 phút
│   │   ├── marketing.py         # API Event Tracking, Referral redirect (/r/{code}), Đăng ký nhắc lịch Live
│   │   ├── seo.py               # robots.txt, sitemap.xml động
│   │   └── dashboard.py         # 7 API dữ liệu tổng hợp, Cross-filtering & Drill-down cho Admin ECharts BI
│   ├── templates/               # Giao diện Jinja2 (base.html, partials/, shop/, live/, admin/)
│   └── static/                  # js/ (tracker.js, live.js, dashboard.js), images/ (SVG), geo/vietnam_provinces.geojson
├── alembic/                     # Quản lý phiên bản schema CSDL
├── scripts/
│   ├── seed_data.py             # Sinh 60–80 sản phẩm, 350+ đơn hàng 6 tháng, 5.000+ event logs
│   └── simulate_live_traffic.py # Giả lập CCV, comment thật + comment chốt đơn khi demo bảo vệ
├── tests/                       # Pytest (unit test parser, row-locking, HMAC, security test)
├── .env.example
├── requirements.txt
└── SPEC.md
```

---

## 3. Thiết kế Cơ sở Dữ liệu (ERD Mở rộng trên PostgreSQL)

### 3.1. Nguyên tắc ánh xạ từ sơ đồ cũ (`ClassDiagram_ShopDienThoai_Cu.jpg`)
- **Giữ nguyên toàn bộ miền nghiệp vụ đã thẩm định:** `User`, `Address`, `Brand`, `WarrantyPolicy`, `Product` (cùng 5 lớp con `SmartPhone`, `Tablet`, `Earphone`, `Charger`, `Cable`), `ProductImage`, `ProductReview`, `Cart`, `Order`, `LineItem`, `Payment`, `Coupon`.
- **Ánh xạ kế thừa `Product` $\rightarrow$ Single Table + `JSONB`:** Toàn bộ 5 lớp con dùng chung bảng `products` (có cột `category` làm discriminator) kết hợp cột `specifications JSONB` lưu trọn bộ thuộc tính đặc thù của từng lớp con. Cách này vừa đảm bảo 1 bảng sản phẩm duy nhất cho cả Web và Live (tránh JOIN phức tạp khi khóa tồn kho), vừa hỗ trợ lọc sâu theo thông số kỹ thuật trên PostgreSQL.
- **Hợp nhất `Coupon` và `Voucher`:** Mở rộng trực tiếp bảng `coupons` bằng cột `voucher_type` (`STANDARD`, `FLASH_LIVE`, `REFERRAL`) và `live_session_id` để dùng chung 1 hàm tính giảm giá cho cả đơn Web và đơn Live.

### 3.2. Chi tiết 21 bảng PostgreSQL

#### Nhóm A — Nghiệp vụ Cốt lõi (13 bảng, kế thừa và tinh chỉnh từ sơ đồ cũ)

1. **`users`**
   - `id` BIGSERIAL PK
   - `full_name` VARCHAR(120) NOT NULL
   - `email` VARCHAR(150) UNIQUE NOT NULL
   - `password_hash` VARCHAR(255) NOT NULL *(bcrypt)*
   - `phone` VARCHAR(20)
   - `avatar_url` VARCHAR(500)
   - `role` VARCHAR(20) NOT NULL DEFAULT `'CUSTOMER'` — `CHECK (role IN ('CUSTOMER', 'STAFF', 'HOST', 'ADMIN'))`
   - `status` VARCHAR(20) NOT NULL DEFAULT `'ACTIVE'` — `CHECK (status IN ('ACTIVE', 'LOCKED'))`
   - *(E1)* `referral_code` VARCHAR(32) UNIQUE NOT NULL
   - *(E1)* `failed_login_count` INT NOT NULL DEFAULT 0
   - *(E1)* `locked_until` TIMESTAMPTZ NULL
   - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW(), `updated_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

2. **`addresses`**
   - `id` BIGSERIAL PK
   - `user_id` BIGINT NOT NULL FK $\rightarrow$ `users(id)` ON DELETE CASCADE
   - `receiver_name` VARCHAR(120) NOT NULL
   - `receiver_phone` VARCHAR(20) NOT NULL
   - `country` VARCHAR(60) NOT NULL DEFAULT `'Vietnam'`
   - `province` VARCHAR(100) NOT NULL *(chuẩn hóa tên 63 tỉnh/thành khớp GeoJSON)*
   - `district` VARCHAR(100) NOT NULL
   - `ward` VARCHAR(100) NOT NULL
   - `street_detail` VARCHAR(255) NOT NULL
   - `is_default` BOOLEAN NOT NULL DEFAULT FALSE
   - *(E1)* `latitude` DOUBLE PRECISION NULL, `longitude` DOUBLE PRECISION NULL

3. **`brands`**
   - `id` SERIAL PK
   - `name` VARCHAR(100) UNIQUE NOT NULL
   - `slug` VARCHAR(120) UNIQUE NOT NULL
   - `logo_url` VARCHAR(500)
   - `description` TEXT

4. **`warranty_policies`**
   - `id` SERIAL PK
   - `name` VARCHAR(150) NOT NULL
   - `duration_months` INT NOT NULL CHECK (`duration_months` >= 0)
   - `coverage` TEXT NOT NULL
   - `exclusions` TEXT
   - `contact_info` VARCHAR(255)

5. **`products`**
   - `id` BIGSERIAL PK
   - `sku` VARCHAR(60) UNIQUE NOT NULL
   - *(E1)* `live_code` VARCHAR(20) UNIQUE NOT NULL *(VD: `DT01`, `TB01`, `TN01`, `SC01`, `CP01`)*
   - `name` VARCHAR(220) NOT NULL
   - *(E1 SEO)* `slug` VARCHAR(240) UNIQUE NOT NULL
   - `description` TEXT
   - `price` NUMERIC(12, 0) NOT NULL CHECK (`price` >= 0)
   - `stock_quantity` INT NOT NULL DEFAULT 0 CHECK (`stock_quantity` >= 0)
   - `category` VARCHAR(20) NOT NULL — `CHECK (category IN ('SMARTPHONE', 'TABLET', 'EARPHONE', 'CHARGER', 'CABLE'))`
   - `status` VARCHAR(20) NOT NULL DEFAULT `'ACTIVE'` — `CHECK (status IN ('ACTIVE', 'HIDDEN', 'OUT_OF_STOCK', 'DISCONTINUED'))`
   - `brand_id` INT NOT NULL FK $\rightarrow$ `brands(id)`
   - `warranty_policy_id` INT NOT NULL FK $\rightarrow$ `warranty_policies(id)`
   - *(Kế thừa 5 lớp con)* `specifications` JSONB NOT NULL DEFAULT `'{}'::jsonb`
     - `SMARTPHONE`: `chipset`, `storage_gb`, `screen_size`, `screen_tech`, `battery_mah`, `main_camera_mp`, `os`, `color`, `supports_5g`
     - `TABLET`: `chipset`, `storage_gb`, `screen_size`, `battery_mah`, `os`, `color`, `has_cellular`
     - `EARPHONE`: `connection_type`, `has_anc`, `battery_life_hours`, `is_wireless`
     - `CHARGER`: `wattage_w`, `number_of_ports`, `connection_type`, `is_fast_charge`
     - `CABLE`: `length_meters`, `connection_type`, `material`
   - *(E1 SEO)* `meta_title` VARCHAR(160), `meta_description` VARCHAR(320)
   - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW(), `updated_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

6. **`product_images`**
   - `id` BIGSERIAL PK
   - `product_id` BIGINT NOT NULL FK $\rightarrow$ `products(id)` ON DELETE CASCADE
   - `image_url` VARCHAR(500) NOT NULL
   - `is_primary` BOOLEAN NOT NULL DEFAULT FALSE
   - `sort_order` INT NOT NULL DEFAULT 0

7. **`product_reviews`**
   - `id` BIGSERIAL PK
   - `reviewer_id` BIGINT NOT NULL FK $\rightarrow$ `users(id)`
   - `product_id` BIGINT NOT NULL FK $\rightarrow$ `products(id)` ON DELETE CASCADE
   - `rating` SMALLINT NOT NULL CHECK (`rating` BETWEEN 1 AND 5)
   - `content` TEXT NOT NULL
   - `is_hidden` BOOLEAN NOT NULL DEFAULT FALSE
   - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

8. **`carts`**
   - `id` BIGSERIAL PK, `user_id` BIGINT UNIQUE NOT NULL FK $\rightarrow$ `users(id)` ON DELETE CASCADE, `updated_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

9. **`cart_items`**
   - `id` BIGSERIAL PK, `cart_id` BIGINT NOT NULL FK $\rightarrow$ `carts(id)` ON DELETE CASCADE, `product_id` BIGINT NOT NULL FK $\rightarrow$ `products(id)`, `quantity` INT NOT NULL CHECK (`quantity` > 0), `live_session_id` BIGINT NULL FK $\rightarrow$ `live_sessions(id)`, `unit_price_override` NUMERIC(12,0) NULL, UNIQUE(`cart_id`, `product_id`)

10. **`coupons`** *(Hợp nhất Coupon cũ + Flash Voucher & Referral Voucher của E1)*
    - `id` BIGSERIAL PK
    - `code` VARCHAR(40) UNIQUE NOT NULL
    - `discount_type` VARCHAR(20) NOT NULL — `CHECK (discount_type IN ('PERCENT', 'FIXED_AMOUNT'))`
    - `discount_value` NUMERIC(12, 2) NOT NULL CHECK (`discount_value` > 0)
    - `min_order_amount` NUMERIC(12, 0) NOT NULL DEFAULT 0
    - `max_discount_amount` NUMERIC(12, 0) NULL
    - `start_at` TIMESTAMPTZ NOT NULL
    - `end_at` TIMESTAMPTZ NOT NULL
    - `usage_limit` INT NOT NULL DEFAULT 100
    - `used_count` INT NOT NULL DEFAULT 0
    - `is_active` BOOLEAN NOT NULL DEFAULT TRUE
    - *(E1)* `voucher_type` VARCHAR(20) NOT NULL DEFAULT `'STANDARD'` — `CHECK (voucher_type IN ('STANDARD', 'FLASH_LIVE', 'REFERRAL'))`
    - *(E1)* `live_session_id` BIGINT NULL FK $\rightarrow$ `live_sessions(id)`

11. **`orders`**
    - `id` BIGSERIAL PK, `order_code` VARCHAR(32) UNIQUE NOT NULL
    - `user_id` BIGINT NOT NULL FK $\rightarrow$ `users(id)`
    - `shipping_address_id` BIGINT NULL FK $\rightarrow$ `addresses(id)`
    - `receiver_name` VARCHAR(120) NOT NULL, `receiver_phone` VARCHAR(20) NOT NULL, `shipping_address_text` VARCHAR(400) NOT NULL
    - *(E1 Geo)* `shipping_province` VARCHAR(100) NOT NULL, `shipping_lat` DOUBLE PRECISION NULL, `shipping_lng` DOUBLE PRECISION NULL
    - `coupon_id` BIGINT NULL FK $\rightarrow$ `coupons(id)`
    - `subtotal_amount` NUMERIC(12, 0) NOT NULL, `discount_amount` NUMERIC(12, 0) NOT NULL DEFAULT 0, `shipping_fee` NUMERIC(12, 0) NOT NULL DEFAULT 0, `total_amount` NUMERIC(12, 0) NOT NULL
    - `status` VARCHAR(20) NOT NULL DEFAULT `'PENDING'` — `CHECK (status IN ('PENDING', 'CONFIRMED', 'PROCESSING', 'SHIPPING', 'DELIVERED', 'CANCELLED'))`
    - *(E1)* `order_source` VARCHAR(10) NOT NULL DEFAULT `'WEB'` — `CHECK (order_source IN ('WEB', 'LIVE'))`
    - *(E1)* `live_session_id` BIGINT NULL FK $\rightarrow$ `live_sessions(id)`
    - *(E1)* `utm_source` VARCHAR(80) NULL, `utm_campaign` VARCHAR(120) NULL
    - *(E1)* `referrer_user_id` BIGINT NULL FK $\rightarrow$ `users(id)`
    - *(E1)* `cancel_reason` VARCHAR(255) NULL
    - *(E1)* `invoice_hash` VARCHAR(64) UNIQUE NULL *(SHA-256 chữ ký chứng từ PDF)*
    - *(E1)* `reserved_until` TIMESTAMPTZ NULL *(thời hạn giữ tồn kho 15 phút cho đơn chốt từ Live chưa thanh toán)*
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW(), `updated_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

12. **`order_items`**
    - `id` BIGSERIAL PK, `order_id` BIGINT NOT NULL FK $\rightarrow$ `orders(id)` ON DELETE CASCADE, `product_id` BIGINT NOT NULL FK $\rightarrow$ `products(id)`
    - `product_name_snapshot` VARCHAR(220) NOT NULL, `unit_price` NUMERIC(12, 0) NOT NULL, `quantity` INT NOT NULL CHECK (`quantity` > 0), `subtotal` NUMERIC(12, 0) NOT NULL

13. **`payments`**
    - `id` BIGSERIAL PK, `order_id` BIGINT UNIQUE NOT NULL FK $\rightarrow$ `orders(id)` ON DELETE CASCADE
    - `method` VARCHAR(20) NOT NULL — `CHECK (method IN ('COD', 'BANK_TRANSFER', 'E_WALLET'))`
    - *(E1)* `gateway` VARCHAR(20) NOT NULL — `CHECK (gateway IN ('VNPAY', 'VIETQR', 'COD'))`
    - `amount` NUMERIC(12, 0) NOT NULL
    - *(E1)* `transaction_ref` VARCHAR(80) UNIQUE NULL
    - *(E1)* `status` VARCHAR(20) NOT NULL DEFAULT `'PENDING'` — `CHECK (status IN ('PENDING', 'SUCCESS', 'FAILED'))`
    - *(E1)* `checksum_valid` BOOLEAN NOT NULL DEFAULT TRUE
    - *(E1)* `error_code` VARCHAR(40) NULL
    - `paid_at` TIMESTAMPTZ NULL
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

#### Nhóm B — Cụm Livestream (4 bảng mới)

14. **`live_sessions`**
    - `id` BIGSERIAL PK, `host_id` BIGINT NOT NULL FK $\rightarrow$ `users(id)`
    - `title` VARCHAR(220) NOT NULL, `slug` VARCHAR(240) UNIQUE NOT NULL, `description` TEXT
    - `video_url` VARCHAR(500) NOT NULL *(HLS `.m3u8` hoặc MP4 phát đồng bộ theo `started_at`)*
    - `thumbnail_url` VARCHAR(500)
    - `status` VARCHAR(20) NOT NULL DEFAULT `'SCHEDULED'` — `CHECK (status IN ('SCHEDULED', 'LIVE', 'ENDED'))`
    - `scheduled_at` TIMESTAMPTZ NOT NULL, `started_at` TIMESTAMPTZ NULL, `ended_at` TIMESTAMPTZ NULL
    - `pinned_product_id` BIGINT NULL FK $\rightarrow$ `products(id)`

15. **`live_session_products`**
    - `id` BIGSERIAL PK
    - `live_session_id` BIGINT NOT NULL FK $\rightarrow$ `live_sessions(id)` ON DELETE CASCADE
    - `product_id` BIGINT NOT NULL FK $\rightarrow$ `products(id)`
    - `live_price` NUMERIC(12, 0) NOT NULL
    - `live_quota` INT NOT NULL CHECK (`live_quota` >= 0)
    - `sold_in_live` INT NOT NULL DEFAULT 0
    - `sort_order` INT NOT NULL DEFAULT 0
    - UNIQUE(`live_session_id`, `product_id`)

16. **`live_comments`**
    - `id` BIGSERIAL PK
    - `live_session_id` BIGINT NOT NULL FK $\rightarrow$ `live_sessions(id)` ON DELETE CASCADE
    - `user_id` BIGINT NOT NULL FK $\rightarrow$ `users(id)`
    - `content` VARCHAR(500) NOT NULL *(được làm sạch/escape chống XSS)*
    - `is_order_syntax` BOOLEAN NOT NULL DEFAULT FALSE
    - `parsed_live_code` VARCHAR(20) NULL, `parsed_qty` INT NULL
    - `parsed_order_id` BIGINT NULL FK $\rightarrow$ `orders(id)`
    - `is_flagged_spam` BOOLEAN NOT NULL DEFAULT FALSE
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

17. **`live_metrics_per_minute`**
    - `id` BIGSERIAL PK
    - `live_session_id` BIGINT NOT NULL FK $\rightarrow$ `live_sessions(id)` ON DELETE CASCADE
    - `recorded_minute` TIMESTAMPTZ NOT NULL *(làm tròn theo phút)*
    - `ccv_count` INT NOT NULL DEFAULT 0
    - `comment_count` INT NOT NULL DEFAULT 0
    - `order_count` INT NOT NULL DEFAULT 0
    - `revenue_amount` NUMERIC(14, 0) NOT NULL DEFAULT 0
    - UNIQUE(`live_session_id`, `recorded_minute`)

#### Nhóm C — Cụm Tiếp thị số & Đo lường hành vi (3 bảng mới)

18. **`live_reminders`**
    - `id` BIGSERIAL PK
    - `live_session_id` BIGINT NOT NULL FK $\rightarrow$ `live_sessions(id)` ON DELETE CASCADE
    - `email` VARCHAR(150) NOT NULL
    - `user_id` BIGINT NULL FK $\rightarrow$ `users(id)`
    - `utm_source` VARCHAR(80) NULL, `utm_campaign` VARCHAR(120) NULL
    - `is_notified` BOOLEAN NOT NULL DEFAULT FALSE, `notified_at` TIMESTAMPTZ NULL
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()
    - UNIQUE(`live_session_id`, `email`)

19. **`referral_clicks`**
    - `id` BIGSERIAL PK
    - `referrer_user_id` BIGINT NOT NULL FK $\rightarrow$ `users(id)`
    - `live_session_id` BIGINT NULL FK $\rightarrow$ `live_sessions(id)`
    - `visitor_ip` VARCHAR(45) NOT NULL
    - `user_agent` VARCHAR(300)
    - `is_valid` BOOLEAN NOT NULL DEFAULT TRUE *(FALSE nếu trùng IP trong 24h hoặc tự click link của mình)*
    - `invalid_reason` VARCHAR(100) NULL
    - `converted_order_id` BIGINT NULL FK $\rightarrow$ `orders(id)`
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

20. **`event_logs`**
    - `id` BIGSERIAL PK
    - `session_id` VARCHAR(64) NOT NULL *(cookie ẩn danh để nối hành trình trước & sau đăng nhập)*
    - `user_id` BIGINT NULL FK $\rightarrow$ `users(id)`
    - `event_type` VARCHAR(40) NOT NULL — `page_view`, `product_view`, `join_live`, `comment_order`, `add_to_cart`, `begin_checkout`, `purchase`, `share_live`
    - `target_id` VARCHAR(80) NULL *(ID sản phẩm, ID phiên Live hoặc mã đơn)*
    - `utm_source` VARCHAR(80) NULL, `utm_medium` VARCHAR(80) NULL, `utm_campaign` VARCHAR(120) NULL
    - `device_type` VARCHAR(20) NOT NULL DEFAULT `'desktop'` — `desktop`, `mobile`, `tablet`
    - `ip_address` VARCHAR(45) NULL
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

#### Nhóm D — Cụm Giám sát An toàn & Bảo mật (1 bảng mới)

21. **`security_audit_logs`**
    - `id` BIGSERIAL PK
    - `user_id` BIGINT NULL FK $\rightarrow$ `users(id)`
    - `ip_address` VARCHAR(45) NOT NULL
    - `event_category` VARCHAR(50) NOT NULL — `LOGIN_FAILED`, `ACCOUNT_LOCKED`, `RATE_LIMIT_HIT`, `PAYMENT_CHECKSUM_FAIL`, `SUSPICIOUS_CANCEL`, `INVALID_REFERRAL_CLICK`, `ADMIN_ACTION`
    - `severity` VARCHAR(15) NOT NULL DEFAULT `'LOW'` — `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`
    - `details` JSONB NOT NULL DEFAULT `'{}'::jsonb`
    - `created_at` TIMESTAMPTZ NOT NULL DEFAULT NOW()

> **Chỉ mục tối ưu (Indexes):** Tạo index trên `products(category, status)`, `orders(created_at, order_source, status)`, `orders(shipping_province)`, `orders(utm_source)`, `event_logs(event_type, created_at)`, `event_logs(utm_source)`, `live_metrics_per_minute(live_session_id, recorded_minute)`, `security_audit_logs(event_category, created_at)`.

---

## 4. Danh sách Màn hình, API & Giao thức WebSocket (API Contract)

### 4.1. Các trang SSR chuẩn SEO (`routers/pages.py`)
| Đường dẫn | Mục đích | Vai trò |
|---|---|---|
| `GET /` | Trang chủ: Banner phiên Live đang phát/sắp phát, danh mục nổi bật, sản phẩm bán chạy | Public |
| `GET /san-pham` | Danh sách sản phẩm + tìm kiếm & lọc đa tiêu chí (danh mục, hãng, khoảng giá, hỗ trợ 5G/ANC/sạc nhanh) | Public |
| `GET /san-pham/{slug}` | Chi tiết sản phẩm chuẩn SEO (Schema `Product` + `Review` + `BreadcrumbList`, thông số, bảo hành, đánh giá) | Public |
| `GET /live` | Landing Page lịch phát sóng Livestream (đếm ngược, đăng ký nhận Email nhắc Live, gắn UTM) | Public |
| `GET /live/{slug}` | Phòng Livestream trực tiếp (Video đồng bộ + Khung chat WebSocket + Sản phẩm đang ghim + Flash Voucher 5 phút + Nút chia sẻ Referral + Modal thanh toán nhanh) | Public (chat/chốt đơn cần login) |
| `GET /gio-hang`, `GET /thanh-toan` | Giỏ hàng & Checkout (chọn địa chỉ trên bản đồ Leaflet, tính phí ship OSRM, áp mã giảm giá, chọn VNPay/VietQR/COD) | Customer |
| `GET /don-hang/{order_code}` | Theo dõi trạng thái đơn, tải hóa đơn PDF | Owner / Admin |
| `GET /xac-thuc-hoa-don/{order_code}?hash=...` | Trang công khai khi quét mã QR trên hóa đơn PDF để xác nhận chứng từ hợp lệ | Public |
| `GET /host/live/{id}` | Bảng điều khiển Host: bắt đầu/kết thúc phiên, ghim sản phẩm, kích hoạt Flash Voucher 5 phút, xem danh sách đơn vừa chốt | Host / Admin |
| `GET /admin/dashboard` | **Admin Interactive BI Dashboard (Apache ECharts)** + Khu vực Giám sát An toàn Vận hành | Admin |
| `GET /admin/products`, `/admin/orders` | Quản trị kho sản phẩm & cập nhật trạng thái đơn hàng | Staff / Admin |

### 4.2. Các nhóm REST API chính
- **Auth (`/api/auth`):** `POST /register`, `POST /login`, `POST /logout`, `GET /me`, `GET /addresses`, `POST /addresses`, `DELETE /addresses/{id}`.
- **Catalog (`/api/products`):** `GET /`, `GET /{id}`, `POST /` (Admin/Staff), `PUT /{id}` (Admin/Staff), `POST /{id}/reviews`.
- **Cart & Order (`/api/cart`, `/api/orders`, `/api/admin/orders`):** `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{id}`, `DELETE /api/cart/items/{id}`, `POST /api/coupons/validate`, `POST /api/orders/checkout`, `GET /api/orders/{code}`, `POST /api/orders/{code}/apply-coupon` *(áp Flash Voucher 5 phút / Referral Voucher lên đơn `PENDING`)*, `POST /api/orders/{code}/cancel`, `GET /api/admin/orders` (Admin/Staff), `PATCH /api/orders/{code}/status` (Admin/Staff).
- **Shipping (`/api/shipping`):** `POST /estimate` *(tính khoảng cách & phí ship bằng OSRM, tự dự phòng Haversine × 1.25)*.
- **Payment & Invoice (`/api/payments`, `/api/orders` trong `payments.py`):** `POST /api/payments/vnpay/create-url`, `GET /api/payments/vnpay/return` *(kiểm tra HMAC-SHA512)*, `POST /api/payments/vietqr/create`, `POST /api/payments/vietqr/confirm-sandbox` *(kiểm tra HMAC-SHA256)*, `GET /api/orders/{code}/invoice.pdf` *(xuất PDF A4 nhúng QR xác thực)*.
- **Livestream (`/api/live`):** `GET /`, `GET /{id}`, `GET /{id}/orders` (Host/Admin/Staff), `POST /{id}/start` *(kèm gửi Email nhắc lịch)*, `POST /{id}/end`, `POST /{id}/pin-product`, `POST /{id}/flash-voucher` *(tạo mã giảm giá hiệu lực đúng 5 phút và broadcast)*, `POST /{id}/reminders` *(đăng ký nhận email nhắc Live)*.
- **Marketing & Tracking (`/api/marketing`, `/r`):** `POST /api/marketing/events` *(ghi `event_logs`)*, `GET /api/marketing/referral/me` *(xem link chia sẻ, tiến độ 3 click hợp lệ và mã thưởng `REF100K-*`)*, `GET /r/{referral_code}` & `GET /api/marketing/r/{referral_code}` *(kiểm tra chống click ảo, ghi `referral_clicks`, gắn cookie giới thiệu và redirect vào phòng Live)*.
- **Technical SEO:** `GET /robots.txt`, `GET /sitemap.xml`.
- **BI Dashboard (`/api/dashboard` — chỉ `ADMIN`):**
  - `GET /overview` *(KPIs + bộ lọc `date_from`, `date_to`, `category`, `utm_source`, `order_source`, `province`)*
  - `GET /live-timeline?session_id=...` *(Dual-axis CCV + comment vs revenue từng phút)*
  - `GET /funnel` *(Phễu chuyển đổi 4 bước hỗ trợ Cross-filtering)*
  - `GET /live-conversion` *(Chốt đơn thành công vs Hủy đơn sau Live)*
  - `GET /traffic-geo` *(Doanh thu theo UTM + đơn hàng theo 63 tỉnh/thành)*
  - `GET /security-monitor` *(Lỗi thanh toán, đăng nhập bất thường theo IP, hủy đơn bất thường, spam/click ảo)*
  - `GET /drilldown` *(Bảng chi tiết đơn hàng theo bộ lọc toàn cục & Cross-filter)*

### 4.3. Giao thức WebSocket Phòng Livestream (`WS /ws/live/{session_id}`)
- **Client $\rightarrow$ Server:**
  ```json
  { "type": "chat_comment", "content": "#MUA DT01 1" }
  ```
- **Server $\rightarrow$ All Clients trong phòng (Broadcast):**
  - `ccv_update`: `{ "type": "ccv_update", "ccv": 142, "minute_revenue": 25990000 }`
  - `new_comment`: `{ "type": "new_comment", "user_name": "Nguyễn A", "content": "#MUA DT01 1", "is_order_syntax": true, "created_at": "..." }`
  - `product_pinned`: `{ "type": "product_pinned", "product": { "id": 1, "live_code": "DT01", "name": "...", "live_price": 18990000, "stock_quantity": 12 } }`
  - `flash_voucher`: `{ "type": "flash_voucher", "code": "LIVE5P-8F2A", "discount_value": 15, "discount_type": "PERCENT", "expires_at": "2026-12-06T19:05:00Z" }`
  - `stock_updated`: `{ "type": "stock_updated", "product_id": 1, "stock_quantity": 11 }`
- **Server $\rightarrow$ Riêng Client vừa chốt đơn (Unicast):**
  - `order_draft_created`: `{ "type": "order_draft_created", "order_code": "ORD-20261206-0102", "amount": 18990000, "reserved_until": "...", "vietqr_url": "...", "checkout_url": "/don-hang/ORD-20261206-0102" }` *(route `/thanh-toan?order=...` cũng tự động redirect về `/don-hang/{order_code}`)*
  - `order_error`: `{ "type": "order_error", "message": "Sản phẩm DT01 đã hết hàng hoặc vượt hạn mức Live." }`

---

## 5. Mô tả Các Luồng Xử lý & Thuật toán Lõi (Dùng trực tiếp cho Chương 4 Báo cáo)

### 5.1. Thuật toán Bắt cú pháp Chốt đơn & Khóa Tồn kho Chống bán âm kho
1. **Kiểm tra chống spam (Rate Limiting):** Mỗi tài khoản/IP tối đa 5 comment trong 10 giây; vi phạm $\rightarrow$ từ chối, đánh dấu `is_flagged_spam=TRUE` và ghi `SecurityAuditLogs(RATE_LIMIT_HIT)`.
2. **Phân tích cú pháp (Regex Parser):** Chuẩn hóa chữ hoa và khớp biểu thức chính quy:
   `^#MUA\s+([A-Z0-9]{3,12})(?:\s+(\d{1,2}))?$`
   *(Mặc định `quantity = 1` nếu khách chỉ gõ `#MUA DT01`; giới hạn tối đa 5 sản phẩm/lần chốt trên Live để tránh gom hàng ảo).*
3. **Giao dịch CSDL có khóa mức dòng (Pessimistic Locking):**
   - Mở transaction PostgreSQL.
   - Thực thi `SELECT * FROM products WHERE live_code = :code FOR UPDATE` và `SELECT * FROM live_session_products WHERE live_session_id = :sid AND product_id = :pid FOR UPDATE`.
   - Kiểm tra đồng thời `products.stock_quantity >= qty` và `(live_quota - sold_in_live) >= qty`. Nếu không đủ $\rightarrow$ rollback và gửi `order_error` về riêng khách hàng.
   - Trừ ngay `products.stock_quantity -= qty` và cộng `sold_in_live += qty`.
   - Tạo bản ghi `orders` ở trạng thái `PENDING` với `order_source = 'LIVE'`, `reserved_until = NOW() + INTERVAL '15 minutes'`, gắn sẵn `utm_source`/`utm_campaign` và `referrer_user_id` đọc từ cookie phiên khách.
   - Commit transaction $\rightarrow$ gửi `order_draft_created` (kèm QR thanh toán nhanh) cho khách và broadcast `stock_updated` cho toàn phòng Live.
4. **Cơ chế hoàn kho tự động (Background Sweeper):** Tác vụ chạy định kỳ mỗi 60 giây tìm các đơn `LIVE` quá hạn `reserved_until` mà vẫn ở trạng thái `PENDING` $\rightarrow$ tự chuyển `CANCELLED` (`cancel_reason = 'Quá thời gian giữ hàng 15 phút sau Live'`) và hoàn lại `stock_quantity`.

### 5.2. Thuật toán Tính phí Vận chuyển theo Khoảng cách (Leaflet + OSRM)
- Tọa độ kho cửa hàng cố định tại TP.HCM (`10.8506, 106.7719` — khu vực Thủ Đức / HCM-UTE).
- Khi khách chọn/chấm địa chỉ trên bản đồ Leaflet, backend gọi OSRM Routing API lấy quãng đường thực tế $d$ (km). Nếu OSRM timeout (> 3 giây), hệ thống tự động rơi về công thức Haversine (nhân hệ số đường bộ 1.25) để đảm bảo không lỗi khi demo.
- **Biểu phí bậc thang minh bạch:**
  - $d \le 5\text{ km}$: **15.000đ** (nội thành gần)
  - $5 < d \le 20\text{ km}$: **25.000đ**
  - $20 < d \le 100\text{ km}$: **35.000đ**
  - $d > 100\text{ km}$: **45.000đ** (liên tỉnh)
  - Miễn phí vận chuyển (**0đ**) cho đơn hàng từ **5.000.000đ** trở lên.

### 5.3. Quy trình Xác thực Toàn vẹn Thanh toán (HMAC) & Chứng từ Hóa đơn PDF + QR
- **VNPay Sandbox (`HMAC-SHA512`) & VietQR Sandbox Callback (`HMAC-SHA256`):**
  - Với **VNPay Sandbox**: sắp xếp tham số theo thứ tự từ điển, tính chuỗi băm `HMAC-SHA512` bằng `VNPAY_HASH_SECRET`.
  - Với **VietQR Sandbox Callback**: tính chữ ký `HMAC-SHA256` trên chuỗi `order_code|amount|transaction_ref` bằng `SECRET_KEY`.
  - Cả hai đều so sánh hằng thời gian (`hmac.compare_digest`). Nếu chữ ký hoặc số tiền bị giả mạo $\rightarrow$ từ chối xác nhận đơn (HTTP `400`), cập nhật `payments.checksum_valid = FALSE`, `status = 'FAILED'`, và ghi cảnh báo mức `CRITICAL` vào `security_audit_logs(PAYMENT_CHECKSUM_FAIL)`.
- **Hóa đơn điện tử PDF + QR:** Khi đơn đạt `CONFIRMED`, hệ thống sinh `invoice_hash = SHA256(order_code | total_amount | paid_at | SECRET_KEY)`. File PDF xuất bằng ReportLab chứa thông tin người mua, bảng sản phẩm, chính sách bảo hành và mã QR trỏ đến `/xac-thuc-hoa-don/{order_code}?hash={invoice_hash}` để bất kỳ ai quét QR cũng đối chiếu được chứng từ gốc từ CSDL.

---

## 6. Thiết kế Bảo mật, Tiếp thị số (SEO) & Admin BI Dashboard

### 6.1. Checklist An toàn & Bảo mật (Cài đặt thực tế & có ca kiểm thử)
1. **Mật khẩu:** Băm bằng `bcrypt` (cost factor 12), không lưu plaintext.
2. **Xác thực phiên:** JWT ký `HS256` lưu trong Cookie với cờ `HttpOnly`, `SameSite=Lax`, `Path=/`; tự động khóa tài khoản 15 phút nếu đăng nhập sai 5 lần liên tiếp (`failed_login_count`, `locked_until`) và ghi `SecurityAuditLogs`.
3. **Phân quyền RBAC:** Dependency kiểm tra vai trò chặt chẽ ở từng API (`CUSTOMER`, `STAFF`, `HOST`, `ADMIN`).
4. **Chống SQL Injection:** 100% truy vấn dùng SQLAlchemy ORM / Parameterized Query.
5. **Chống XSS:** Jinja2 bật auto-escape mặc định; khung chat WebSocket hiển thị bằng `textContent` (tuyệt đối không dùng `innerHTML` cho nội dung người dùng) + strip thẻ HTML ở backend.
6. **Chống CSRF:** Token CSRF cho form POST quan trọng + `SameSite=Lax`.
7. **Rate Limiting & Anti-Fraud:** Giới hạn tốc độ comment chốt đơn, phát hiện trùng IP click Referral trong 24h hoặc tự click link của mình, phát hiện người dùng hủy > 3 đơn Live trong 24h (`SUSPICIOUS_CANCEL`).

### 6.2. Tiếp thị số & Technical SEO
- **Technical & On-page SEO:** SSR Jinja2 để bot đọc HTML ngay không chờ JS; URL slug tiếng Việt không dấu; thẻ `<title>`, `<meta name="description">`, Open Graph (`og:title`, `og:description`, `og:image`), Canonical URL; file động `/robots.txt` và `/sitemap.xml`; JSON-LD Schema Markup (`Product`, `AggregateRating`/`Review`, `BreadcrumbList`).
- **3 cơ chế Tiếp thị số đặc thù E1 (vượt mức tối thiểu 2 cơ chế):**
  1. **Landing Page lịch Live gắn UTM + Email nhắc lịch tự động** (gửi email mời khi Host bấm "Bắt đầu Live").
  2. **Flash Voucher 5 phút trong phòng Live** (đồng hồ đếm ngược thời gian thực, tự khóa khi hết 5 phút hoặc hết lượt).
  3. **Chia sẻ link phòng Live nhận quà (Referral)** (mỗi người dùng có mã `REF-xxxx`, đếm click hợp lệ chống click ảo; đạt mốc 3 lượt click hợp lệ tự động cấp Voucher `REFERRAL` giảm 100.000đ).
- **Event Tracking tự xây dựng:** Script `tracker.js` tự động đọc `utm_source`, `utm_medium`, `utm_campaign` từ URL lưu vào Cookie 7 ngày và gửi các sự kiện (`page_view`, `product_view`, `join_live`, `comment_order`, `add_to_cart`, `begin_checkout`, `purchase`) về `POST /api/marketing/events`.

### 6.3. Interactive Admin BI Dashboard (Apache ECharts)
- **Thanh bộ lọc động toàn cục:** Khoảng thời gian (7 ngày / 30 ngày / 3 tháng / 6 tháng / Tùy chọn), Danh mục sản phẩm, Kênh UTM, Nguồn đơn (`ALL` / `WEB` / `LIVE`).
- **Tương tác bắt buộc:** Tooltip đa chiều, **Cross-filtering** (bấm vào 1 kênh UTM hoặc 1 tỉnh trên bản đồ hoặc 1 danh mục $\rightarrow$ toàn bộ KPI và các biểu đồ còn lại lọc lại ngay lập tức) và **Drill-down** (bấm vào mốc trên biểu đồ mở bảng danh sách đơn hàng/sản phẩm chi tiết bên dưới).
- **5 nhóm biểu đồ & khu vực trực quan:**
  1. **Real-time Dual-axis Timeline (Đường + Cột):** Trục trái = Lượng người xem đồng thời (CCV) & Tốc độ bình luận/phút; Trục phải = Đỉnh doanh thu theo từng phút phiên Live (cập nhật trực tiếp qua WebSocket khi phiên đang chạy).
  2. **Biểu đồ Phễu chuyển đổi (Funnel Chart):** `Vào Web / Vào Live` $\rightarrow$ `Xem SP / Comment chốt` $\rightarrow$ `Vào Checkout` $\rightarrow$ `Thanh toán thành công`.
  3. **Biểu đồ So sánh hiệu quả chốt đơn Live (Stacked Bar / Donut + Trend):** Tỷ lệ chốt đơn thành công vs hủy đơn sau Live kèm phân bổ lý do hủy.
  4. **Hiệu quả kênh UTM (Grouped Bar) kết hợp Bản đồ đơn hàng Việt Nam (Choropleth Geo-map):** Phân bổ doanh thu & đơn hàng theo 63 tỉnh/thành phố (dùng `app/static/geo/vietnam_provinces.geojson` dạng tile-cartogram hình chữ S chạy 100% offline, hỗ trợ click Cross-filtering) và nguồn UTM.
  5. **Khu vực Giám sát An toàn Vận hành:** Thẻ cảnh báo + biểu đồ xu hướng tỷ lệ lỗi thanh toán / sai checksum, đăng nhập bất thường theo IP, hủy đơn bất thường và spam comment / click Referral ảo.

---

## 7. Kế hoạch Dữ liệu Mô phỏng, 5 Sprint & Kịch bản Demo End-to-End

### 7.1. Quy mô dữ liệu khởi tạo (`scripts/seed_data.py`)
- **Sản phẩm:** 65 sản phẩm thuộc 5 nhóm (`SMARTPHONE`: 22, `TABLET`: 10, `EARPHONE`: 12, `CHARGER`: 11, `CABLE`: 10) của 6 thương hiệu (Apple, Samsung, Xiaomi, OPPO, Anker, Baseus) kèm ảnh, chính sách bảo hành và 120+ đánh giá.
- **Người dùng:** 60 tài khoản (1 Admin, 2 Host, 2 Staff, 55 Customer có địa chỉ phân bố rộng trên 25+ tỉnh/thành Việt Nam).
- **Phiên Livestream & Giao dịch 6 tháng:** 12 phiên Live lịch sử (kèm dữ liệu `live_metrics_per_minute` 45–60 phút/phiên) + 1 phiên Live sẵn sàng demo trực tiếp; **360 đơn hàng** trải đều 6 tháng gần nhất (gồm đơn Web, đơn Live, đơn giao thành công, đơn hủy có lý do rõ ràng) và **5.000+ bản ghi `event_logs`**, **150+ bản ghi `referral_clicks`** (có cả click hợp lệ lẫn click ảo) và **80+ bản ghi `security_audit_logs`** để mọi biểu đồ trên Dashboard đều có xu hướng rõ nét.

### 7.2. Lộ trình 5 Sprints
- **Sprint 1 — Nền tảng & TMĐT lõi:** Khởi tạo cấu trúc project, Alembic migration 21 bảng PostgreSQL, Auth/RBAC (`bcrypt` + JWT HttpOnly), CRUD Sản phẩm & Giỏ hàng/Checkout cơ bản, chạy `seed_data.py`.
- **Sprint 2 — Lõi E1 Livestream & Chốt đơn tự động:** Phòng Live WebSocket, bảng điều khiển Host (ghim sản phẩm, kích hoạt Flash Voucher 5 phút), Engine bắt cú pháp `#MUA` có `SELECT ... FOR UPDATE` chống bán âm kho, background task hoàn kho sau 15 phút.
- **Sprint 3 — 4 Dịch vụ Hỗ trợ & Bảo mật:** Thanh toán VNPay Sandbox + VietQR kiểm tra HMAC, xuất hóa đơn PDF nhúng QR + trang quét xác thực QR, bản đồ Leaflet + OSRM tính phí ship, Email nhắc lịch Live, hoàn thiện Rate Limiting + `SecurityAuditLogs`.
- **Sprint 4 — Technical SEO & Tiếp thị số:** Hoàn thiện Meta/OG tags, `robots.txt`, `sitemap.xml`, JSON-LD Schema Markup, Landing Page lịch Live + UTM, cơ chế Referral chống click ảo, `tracker.js` ghi nhận hành vi thời gian thực.
- **Sprint 5 — Interactive ECharts Dashboard, Giả lập Live & Kiểm thử QA:** Xây dựng 5 biểu đồ tương tác (lọc động + Cross-filtering + Drill-down + Geo-map Việt Nam), viết `simulate_live_traffic.py`, chấm điểm Google Lighthouse, chạy bộ test bảo mật & diễn tập Demo End-to-End.

### 7.3. Kịch bản Demo End-to-End (Khớp 100% Mục I.7 Đề cương)
1. Mở link chiến dịch Landing Page lịch Live gắn UTM: `/live?utm_source=tiktok&utm_campaign=flash_sale_thang12`.
2. Đăng ký nhận thông báo Email $\rightarrow$ Host bấm **Bắt đầu phiên Live** (hệ thống bắn Email nhắc lịch).
3. Khách vào phòng Live (chạy kèm `simulate_live_traffic.py` để CCV và bình luận nhảy sống động), chia sẻ link Referral sang tab ẩn danh để chứng minh đếm click hợp lệ (và thử F5 spam để chứng minh bộ lọc chặn click ảo).
4. Host **ghim sản phẩm `DT01`** và tung **Flash Voucher 5 phút** (đồng hồ đếm ngược hiện tức thì cho mọi người xem).
5. Khách gõ bình luận **`#MUA DT01 1`** $\rightarrow$ Hệ thống tự bắt cú pháp, trừ tồn kho tức thì, bật modal thanh toán nhanh kèm áp Flash Voucher và tính phí ship trên bản đồ Leaflet.
6. Thanh toán qua **VNPay Sandbox / VietQR** (có kiểm tra chữ ký HMAC) $\rightarrow$ Tải **Hóa đơn PDF có mã QR** và mở link xác thực QR.
7. Chuyển sang **Admin Interactive Dashboard**: thấy doanh thu, CCV, phễu chuyển đổi và nguồn `tiktok` vừa tăng trực tiếp $\rightarrow$ Thao tác **bộ lọc động**, **Cross-filtering** (click vào kênh `tiktok` hoặc tỉnh TP.HCM) và mở khu vực **Giám sát An toàn Vận hành** xem log sự kiện bảo mật vừa phát sinh.
