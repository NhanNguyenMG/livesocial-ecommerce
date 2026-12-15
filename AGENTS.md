# AGENTS.md — Quy trình Làm việc Chuẩn cho Dự án TechLive Store (Đề tài E1)

Tài liệu này quy định quy trình bắt buộc cho mọi phiên làm việc trong dự án `tmdt-e1-livestream` (Đồ án Thương mại điện tử `ECOM430984`), kết hợp **`SPEC.md`** và plugin **`superpowers`** theo hướng **có hệ thống, chống code rác và tiết kiệm token**.

---

## 1. Nguồn Sự Thật Duy Nhất (Single Source of Truth)
- Mọi thiết kế CSDL (21 bảng PostgreSQL), kiến trúc phân tầng, API Contract, WebSocket, SEO, Bảo mật và Dashboard đều bám sát [`SPEC.md`](./SPEC.md).
- Không tự ý thêm tính năng ngoài `SPEC.md` khi chưa hỏi người dùng.

---

## 2. Quy trình 7 Bước Chuẩn `superpowers` (Áp dụng cho từng Sprint)

Trước mọi hành động hoặc phản hồi, agent phải kiểm tra và kích hoạt skill phù hợp theo `using-superpowers`:

1. **`brainstorming` (Chốt thiết kế trước khi lập kế hoạch)**
   - Thiết kế tổng đã chốt trong `SPEC.md`.
   - Trước mỗi Sprint mới, nếu còn điểm mở (giao diện, cấu hình thanh toán, biến môi trường...), phải hỏi ngắn gọn để chốt trước — không đoán mò.

2. **`using-git-worktrees` (Cô lập nhánh phát triển)**
   - Nhánh chuẩn: `main` (ổn định), `dev` (tích hợp), `feat/<ten-chuc-nang>` (phát triển theo từng cụm tính năng lớn: `feat/core-ecommerce`, `feat/livestream-auto-checkout`, `feat/payment-invoice-shipping`, `feat/seo-marketing-tracking`, `feat/admin-bi-dashboard`).
   - Chia commit gọn theo từng module bên trong nhánh (`feat(db): ...`, `feat(auth): ...`, `feat(catalog): ...`) để dễ theo dõi và rollback.
   - Luôn tách nhánh sạch từ `dev` cho từng giai đoạn để không làm hỏng code đã chạy ổn định.

3. **`writing-plans` + CỔNG DUYỆT BẮT BUỘC (Anti-Waste Gate)**
   - Agent tự soạn kế hoạch chi tiết cho Sprint (chia nhỏ thành các task rõ ràng: đường dẫn file, mục tiêu, lệnh kiểm tra) dựa trên `SPEC.md`, lưu vào `docs/plans/sprint-<n>-plan.md`.
   - **BẮT BUỘC DỪNG LẠI CHỜ NGƯỜI DÙNG DUYỆT PLAN** trước khi viết dòng code đầu tiên của Sprint đó (tránh plan lệch gây code rác và tốn token).

4. **`executing-plans` (Chế độ mặc định — Tiết kiệm token & Dễ kiểm soát)**
   - Mặc định dùng **`executing-plans`** (triển khai tuần tự trong phiên hiện tại), **KHÔNG** tự ý bật `/swarm` hay `subagent-driven-development` trừ khi người dùng yêu cầu rõ.
   - Cập nhật tiến độ theo từng nhóm task và báo ngắn gọn những gì vừa hoàn thành.

5. **`test-driven-development` (TDD cho nghiệp vụ lõi)**
   - Bắt buộc áp dụng RED $\rightarrow$ GREEN $\rightarrow$ REFACTOR cho các logic quan trọng và dễ lỗi:
     - Auth/RBAC, khóa tài khoản khi đăng nhập sai, CSRF/XSS sanitization.
     - Parser cú pháp chốt đơn `#MUA <live_code> <qty>` và khóa dòng tồn kho (`SELECT ... FOR UPDATE`).
     - Flash Voucher 5 phút, Referral chống click ảo.
     - Kiểm tra chữ ký HMAC thanh toán, tính phí ship OSRM/Haversine, băm SHA-256 hóa đơn PDF.

6. **`requesting-code-review` (Soát lỗi trước khi đóng Sprint)**
   - Sau khi hoàn thành toàn bộ task trong Sprint, rà soát lại code đối chiếu với `docs/plans/sprint-<n>-plan.md` và `SPEC.md`.
   - Mọi lỗi mức `Critical` / `High` phải được sửa dứt điểm trước khi báo xong.

7. **`verification-before-completion` & `finishing-a-development-branch`**
   - Chạy thực tế bộ `pytest` và kiểm tra server chạy thật (không suy đoán "chắc là chạy được").
   - Chỉ khi mọi kiểm tra đều xanh mới đề xuất merge nhánh về `dev` (hoặc `main`) và dọn worktree.

- **Khi gặp lỗi/bug bất ngờ:** Bắt buộc kích hoạt **`systematic-debugging`** để truy nguyên nhân gốc trước khi sửa.

---

## 3. Quy ước Mã nguồn & Giao tiếp
- **Kiến trúc Phân tầng Kín (Strict Closed Layered Architecture — No Layer Skipping):** Mọi lời gọi giữa các tầng bắt buộc đi tuần tự một chiều từ trên xuống: `Router -> Service -> Repository -> Model/Database`, không vòng lặp import và không gọi tắt:
  - `Router` tuyệt đối không import trực tiếp `Repository` hay chạy truy vấn DB (`select()`, `db.scalar()`, `db.execute()`, `db.commit()`); chỉ nhận/validate request, gọi `Service` và trả response.
  - `Service` xử lý nghiệp vụ và gọi xuống `Repository` (không gọi ngược lên `Router`).
  - `Repository` phụ trách toàn bộ truy vấn/lưu trữ CSDL (không gọi ngược lên `Service` hay `Router`).
  - `Models` và `Schemas` giữ độc lập hoàn toàn với tầng nghiệp vụ và transport.
- **Code:** Mọi comment, log, thông báo hệ thống, tên biến/hàm và tiêu đề cửa sổ trong code viết bằng **tiếng Anh rõ ràng** (trừ nội dung giao diện người dùng hiển thị tiếng Việt của website bán hàng).
- **Giải thích cho người dùng:** Khi giới thiệu hàm hoặc cấu trúc kỹ thuật mới, giải thích ngắn gọn đủ 4 ý: *(1) Cú pháp, (2) Tham số đầu vào & kiểu dữ liệu, (3) Cơ chế hoạt động & giá trị trả về, (4) Mục đích thực tế trong bài toán*.
- **Giữ môi trường sạch:** Không tạo file thừa ngoài cấu trúc thư mục đã chốt trong `SPEC.md`; luôn giữ `.env` trong `.gitignore`.
- **Cấm tự ý commit / push GitHub:** TUYỆT ĐỐI KHÔNG tự chạy `git commit` hoặc `git push` khi chưa có sự đồng ý rõ ràng từ người dùng (để người dùng tự kiểm tra toàn bộ file thay đổi trước khi ghi vào lịch sử GitHub).
