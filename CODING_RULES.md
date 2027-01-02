# CODING_RULES.md — Quy tắc Viết Code & Quy trình Đóng góp (TechLive Store)

> **Dành cho thành viên nhóm & AI Coding Assistant (Cursor, Copilot, Antigravity, Claude Code, Windsurf, v.v.).**  
> Bắt buộc đọc kỹ file này **trước khi sửa bất kỳ dòng code nào**. Mọi Pull Request vi phạm các quy tắc dưới đây sẽ bị yêu cầu sửa lại trước khi duyệt merge.

---

## 1. Phạm vi & Nguồn sự thật (Scope & Single Source of Truth)

- Đặc tả kỹ thuật, 21 bảng CSDL PostgreSQL, danh sách API và luồng nghiệp vụ nằm trong [`SPEC.md`](./SPEC.md).
- **Chỉ sửa đúng phạm vi công việc được giao (Surgical Changes):**
  - Không tự ý refactor, đổi format, sắp xếp lại import hoặc "dọn dẹp" các file không liên quan đến task của bạn.
  - Không tự ý thêm tính năng, thư viện mới (`requirements.txt`), hoặc đổi cấu trúc thư mục khi chưa trao đổi với trưởng nhóm.
  - Không xóa hoặc sửa các đoạn code/logic của thành viên khác nếu không thuộc phạm vi lỗi cần sửa.

---

## 2. Quy trình Git & Duyệt Code (BẮT BUỘC)

### 2.1. Quy tắc nhánh (Branching)
- **TUYỆT ĐỐI CẤM** `commit` hoặc `push` trực tiếp lên nhánh `main` hoặc `dev`.
- Luôn cập nhật nhánh `dev` mới nhất, sau đó tạo nhánh riêng của bạn từ `dev`:
  ```bash
  git checkout dev
  git pull origin dev
  git checkout -b feat/<ten-ban>-<ten-chuc-nang>
  # Hoặc nếu sửa lỗi:
  git checkout -b fix/<ten-ban>-<mo-ta-ngan>
  ```
  *Ví dụ:* `feat/an-product-filter`, `fix/minh-checkout-layout`, `feat/linh-voucher-ui`.

### 2.2. Quy tắc Commit & Pull Request
- **AI không được tự ý chạy `git commit` hay `git push`** khi thành viên chưa kiểm tra lại `git diff` và `git status`.
- Đặt tên commit rõ ràng theo chuẩn Conventional Commits (tiếng Anh, ngắn gọn):
  - `feat(ui): ...`, `fix(catalog): ...`, `refactor(orders): ...`, `test(live): ...`
- Sau khi test pass 100%, push lên **nhánh riêng của bạn**:
  ```bash
  git push -u origin <ten-nhanh-cua-ban>
  ```
- Mở **Pull Request (PR) từ nhánh của bạn → `dev`** trên GitHub và **chờ trưởng nhóm review & duyệt merge**. Không tự bấm Merge.

### 2.3. Chống file rác & bảo mật Git
- Tuyệt đối không commit: `.env`, file log, file ảnh chụp màn hình nháp, script test tạm, `__pycache__/`, `.pytest_cache/`, file `.db`/`.sqlite`, hoặc các file ghi chú AI nội bộ.
- Luôn chạy `git status` trước khi `git add` để chắc chắn chỉ stage đúng các file cần thiết.

---

## 3. Kiến trúc Phân tầng Kín (Strict Closed Layered Architecture) — BẮT BUỘC

Dự án áp dụng nghiêm ngặt kiến trúc phân tầng kín một chiều từ trên xuống:

```text
Router (app/routers/)
  ↓
Service (app/services/)
  ↓
Repository (app/repositories/)
  ↓
Model / Database (app/models/, PostgreSQL)
```

### Quy tắc bắt buộc cho từng tầng:
1. **Tầng Router (`app/routers/`):**
   - **CHỈ** nhận HTTP/WebSocket request, kiểm tra auth/RBAC, gọi hàm ở `app/services/` và trả response / render template.
   - **CẤM** import từ `app/repositories/`.
   - **CẤM** gọi truy vấn DB trực tiếp (`select()`, `db.scalar()`, `db.execute()`, `db.add()`, `db.commit()`, `db.delete()`).
2. **Tầng Service (`app/services/`):**
   - Chứa toàn bộ business logic, kiểm tra điều kiện nghiệp vụ, điều phối transaction và gọi xuống `app/repositories/`.
   - **CẤM** import ngược lên `app/routers/`.
   - **CẤM** viết raw SQL hoặc `select()`/`delete()` trực tiếp — mọi truy vấn phải đi qua `app/repositories/`.
3. **Tầng Repository (`app/repositories/`):**
   - Sở hữu toàn bộ câu truy vấn SQLAlchemy/PostgreSQL, row-locking (`with_for_update()`), lọc/phân trang và truy vấn BI.
   - **CẤM** import ngược lên `app/services/` hoặc `app/routers/`.
4. **Tầng Model & Schema (`app/models/`, `app/schemas/`):**
   - Giữ độc lập hoàn toàn, không import từ `repositories/`, `services/` hay `routers/`.
   - Không tạo vòng lặp import (circular imports).

> **Cơ chế kiểm tra tự động:** Bộ test [`tests/test_closed_layered_architecture.py`](./tests/test_closed_layered_architecture.py) sẽ quét AST toàn bộ mã nguồn Python. Nếu bạn hoặc AI gọi tắt tầng (ví dụ Router gọi thẳng Repository hoặc chạy `select()`), **`pytest` sẽ báo FAIL ngay lập tức**.

---

## 4. Quy tắc Backend, CSDL & API Contract

- **Không tự ý phá vỡ API Contract:** Không đổi URL endpoint, HTTP method, tên field JSON input/output đã định nghĩa trong `SPEC.md` và `app/schemas/` vì Frontend và bộ 81 test đang phụ thuộc trực tiếp vào chúng.
- **Thay đổi CSDL (Database Models):**
  - Không sửa trực tiếp cột/bảng trên PostgreSQL bằng tay mà không có migration.
  - Nếu buộc phải sửa `app/models/`, phải trao đổi trước với trưởng nhóm và tạo file migration chuẩn bằng Alembic (`alembic revision --autogenerate -m "..."`).
- **Đồng bộ vs Bất đồng bộ:**
  - HTTP endpoints & DB sessions dùng SQLAlchemy 2.0 đồng bộ (`Session` từ `get_db()`).
  - WebSocket phòng Live (`app/core/websocket_manager.py`, `app/routers/livestream.py`) và tác vụ nền (`reservation_sweeper.py`) dùng `async/await`.
- **Bảo mật bắt buộc:**
  - Không hardcode mật khẩu, JWT secret, HMAC key, SMTP password trong code (phải đọc qua `app/core/config.py` từ `.env`).
  - Không nối chuỗi SQL (tránh SQL Injection) — luôn dùng ORM hoặc tham số bind.
  - Không tắt hoặc nới lỏng kiểm tra RBAC (`require_roles`), khóa đăng nhập sai, kiểm tra chữ ký HMAC thanh toán, hoặc XSS auto-escape của Jinja2 (`| safe` chỉ dùng khi dữ liệu đã sanitize/JSON-LD).

---

## 5. Quy tắc Frontend & Giao diện (Daylight Liquid Glass × Kaggle Minimal)

Giao diện dự án sử dụng **Jinja2 + Tailwind CSS + Design System tập trung tại [`app/static/css/liquid-glass.css`](./app/static/css/liquid-glass.css)**.

- **Giữ đồng bộ ngôn ngữ thiết kế:**
  - Phong cách chủ đạo: **Daylight Liquid Glass** (nền sáng ánh xanh trời – ngọc lam dịu, thẻ kính trong suốt có viền sáng specular, bố cục tối giản thoáng sạch kiểu Kaggle, nút chính màu đen carbon `#0f172a` hoặc xanh dương `#0284c7`, giá tiền xanh `#0369a1`).
  - Riêng phòng Livestream (`app/templates/live/room.html`) dùng **Cinema Dark Liquid Glass** (`.lg-cinema-stage`, `.lg-dark-glass`, `.lg-dark-glass-refract`).
  - **KHÔNG** đưa lại tông màu tím-indigo (`indigo-600`, `violet-700`) hoặc dùng emoji rải rác làm mất tính đồng nhất.
  - Tái sử dụng các class có sẵn trong `liquid-glass.css`: `.liquidGlass-wrapper`, `.kg-surface`, `.kg-surface-solid`, `.kg-product-card`, `.lg-dock-item`, `.kg-btn-primary`, `.kg-btn-glass`, `.kg-btn-accent`, `.kg-input`.
- **Lưu ý kỹ thuật Liquid Glass trên Chromium/Windows:**
  - `backdrop-filter` phải đặt trên thẻ cha bo góc (`.liquidGlass-wrapper`), **KHÔNG** đặt `backdrop-filter` lên thẻ con `position: absolute; inset: 0` vì Chromium sẽ bị lỗi tràn 4 góc vuông.
  - **KHÔNG** thêm `background-attachment: fixed` lên `body` (gây lỗi nháy trắng khi cuộn cùng `sticky` + `backdrop-filter`).
- **Bảo vệ DOM Hooks & JS:**
  - Tuyệt đối **KHÔNG xóa hoặc đổi tên** các `id`, `name`, `data-*` đang được dùng bởi `live.js`, `dashboard.js`, `tracker.js`, các script inline và test SSR (ví dụ: `#live-room-root`, `#live-chat-form`, `#checkout-form`, `#btn-add-cart`, `data-track-product-id`, các thẻ `#chart-*`, chữ `"HÓA ĐƠN HỢP LỆ"` / `"CHỨNG TỪ KHÔNG HỢP LỆ"` trong `verify_invoice.html`).

---

## 6. Quy ước Viết Code (Code Style & Simplicity)

- **Ngôn ngữ:**
  - **Tiếng Anh** cho 100% tên biến, tên hàm, class, comment, docstring, log hệ thống và thông báo lỗi nội bộ.
  - **Tiếng Việt** chỉ dành cho nội dung giao diện hiển thị cho khách hàng trên HTML/UI.
- **Đơn giản & vừa đủ (YAGNI):**
  - Viết đoạn code tối thiểu giải quyết đúng yêu cầu; không tạo abstraction, class wrapper hay config thừa cho logic chỉ dùng 1 lần.
  - Sử dụng type hints đầy đủ trong Python (`def foo(db: Session, user_id: int) -> Order:`).
  - Xóa sạch `print()`, `console.log()` debug và import thừa do chính chỉnh sửa của bạn sinh ra.

---

## 7. Kiểm thử Bắt buộc Trước Khi Push (Verification Gate)

Trước khi báo xong và tạo Pull Request, **BẮT BUỘC** chạy thành công các kiểm tra sau trên máy local:

1. **Chạy toàn bộ bộ test tự động (phải pass 100%, hiện tại là 81/81 tests):**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
   - **CẤM** xóa, comment out hoặc sửa assertion của test cũ để ép pass.
   - Nếu bạn thêm logic nghiệp vụ hoặc sửa bug mới, **bắt buộc viết thêm test** tương ứng trong `tests/`.
2. **Kiểm tra server chạy thật (nếu có sửa giao diện hoặc API):**
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
   - Mở trình duyệt kiểm tra trang vừa sửa, mở DevTools Console đảm bảo **0 lỗi JS** và **0 lỗi HTTP 4xx/5xx** bất thường.
3. **Kiểm tra diff sạch trước khi commit:**
   ```bash
   git status
   git diff --stat
   ```

---

## 8. Prompt mẫu để thành viên dán cho AI của mình trước khi code

Khi dùng AI hỗ trợ code trong dự án này, thành viên hãy gửi kèm câu nhắc sau ở đầu phiên chat:

```text
Hãy đọc kỹ file CODING_RULES.md và SPEC.md trước khi làm việc.
Tuân thủ tuyệt đối:
1. Chỉ sửa đúng phạm vi task tôi giao, không refactor file không liên quan.
2. Giữ nghiêm ngặt Kiến trúc Phân tầng Kín (Router -> Service -> Repository -> Model), không gọi tắt tầng.
3. Nếu sửa giao diện, dùng hệ thống class trong app/static/css/liquid-glass.css và giữ nguyên mọi id/name/data-* hooks.
4. Sau khi sửa xong, chạy `pytest -v` phải pass 100%.
5. KHÔNG tự ý chạy git commit, git merge hay git push khi tôi chưa duyệt.
```
