# TechLive Store — Hệ thống TMĐT Tích hợp Livestream Bán hàng & Chốt đơn Tự động (Đề tài E1)

Đồ án cuối kỳ học phần **Thương mại điện tử (`ECOM430984`)** — Trường Đại học Sư phạm Kỹ thuật TP.HCM (HCM-UTE).

## 1. Tổng quan
- **Mô hình:** B2C Social Commerce (Bán lẻ điện thoại, máy tính bảng & phụ kiện tích hợp Livestream chốt đơn tự động qua bình luận `#MUA <mã> <SL>`).
- **Công nghệ chính:** FastAPI + WebSocket, Jinja2 + Tailwind CSS + Vanilla JS, PostgreSQL 17, SQLAlchemy 2.0, Alembic, Apache ECharts 5, VNPay Sandbox / VietQR, Leaflet + OSRM, ReportLab PDF + QR.
- **Tài liệu thiết kế & Quy trình:**
  - Bản đặc tả kỹ thuật đầy đủ: [`SPEC.md`](./SPEC.md)
  - Quy trình phát triển 7 bước (`superpowers`): [`AGENTS.md`](./AGENTS.md)

## 2. Cấu trúc thư mục (Layered Architecture)
```text
tmdt-e1-livestream/
├── alembic/            # Database schema migrations
├── app/
│   ├── core/           # Config, DB session, Security, WebSocket manager
│   ├── models/         # SQLAlchemy ORM models (21 PostgreSQL tables)
│   ├── schemas/        # Pydantic v2 request/response DTOs
│   ├── repositories/   # Data access layer (explicit SQLAlchemy queries)
│   ├── services/       # Business logic (Order, Live parser, Payment, Shipping, BI)
│   ├── routers/        # SSR pages, REST APIs, and WebSocket routes
│   ├── templates/      # Jinja2 HTML templates (SEO-friendly SSR)
│   └── static/         # CSS, JS, images, Vietnam GeoJSON
├── docs/plans/         # Sprint implementation plans
├── scripts/            # Seed data & live traffic simulator
└── tests/              # Automated unit & integration tests (pytest)
```

## 3. Cài đặt nhanh ở máy cục bộ (Local Setup)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```
Truy cập `http://127.0.0.1:8000/health` hoặc `http://127.0.0.1:8000/docs`.
