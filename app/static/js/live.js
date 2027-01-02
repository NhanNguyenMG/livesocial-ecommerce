/* Real-time WebSocket client for TechLive Store Livestream room. */

(() => {
    const root = document.getElementById("live-room-root");
    if (!root) return;

    const sessionId = root.dataset.sessionId;
    const chatList = document.getElementById("live-chat-list");
    const chatForm = document.getElementById("live-chat-form");
    const chatInput = document.getElementById("live-chat-input");
    const chatAlert = document.getElementById("live-chat-alert");
    const ccvBadge = document.getElementById("live-ccv-count");
    const voucherBanner = document.getElementById("flash-voucher-banner");
    const voucherCodeEl = document.getElementById("flash-voucher-code");
    const voucherDescEl = document.getElementById("flash-voucher-desc");
    const voucherTimerEl = document.getElementById("flash-voucher-timer");
    const orderModal = document.getElementById("order-draft-modal");
    const modalTitleEl = document.getElementById("modal-order-title");
    const modalCodeEl = document.getElementById("modal-order-code");
    const modalAmountEl = document.getElementById("modal-order-amount");
    const modalQrImg = document.getElementById("modal-order-qr");
    const modalVietqrRefRow = document.getElementById("modal-vietqr-ref-row");
    const modalVietqrRefEl = document.getElementById("modal-vietqr-ref");
    const modalPaymentStatusEl = document.getElementById("modal-payment-status");
    const modalConfirmBtn = document.getElementById("btn-modal-vietqr-confirm");
    const modalInvoicePdfLink = document.getElementById("modal-invoice-pdf-link");
    const modalLinkEl = document.getElementById("modal-order-link");
    const modalCloseBtn = document.getElementById("btn-close-order-modal");

    let voucherInterval = null;
    let currentModalVietqr = null;

    function formatVnd(amount) {
        return Number(amount || 0).toLocaleString("vi-VN") + "₫";
    }

    function showAlert(message, isError = true) {
        if (!chatAlert) return;
        chatAlert.classList.remove("hidden");
        chatAlert.className = isError
            ? "text-xs px-3 py-2 rounded-xl bg-rose-500/20 text-rose-200 border border-rose-400/30"
            : "text-xs px-3 py-2 rounded-xl bg-emerald-500/20 text-emerald-200 border border-emerald-400/30";
        chatAlert.textContent = message;
    }

    function appendComment(userName, content, isOrderSyntax) {
        if (!chatList) return;
        const row = document.createElement("div");
        row.className = isOrderSyntax
            ? "p-2.5 rounded-xl bg-sky-500/20 border border-sky-400/30 text-sm"
            : "p-2.5 rounded-xl bg-white/[0.06] text-sm";

        const author = document.createElement("span");
        author.className = "font-semibold text-white mr-1.5";
        author.textContent = userName + ":";

        const body = document.createElement("span");
        body.className = isOrderSyntax ? "font-medium text-sky-200" : "text-slate-200";
        body.textContent = content;

        row.appendChild(author);
        row.appendChild(body);
        chatList.appendChild(row);
        chatList.scrollTop = chatList.scrollHeight;
    }

    function startVoucherCountdown(expiresAtIso) {
        if (voucherInterval) clearInterval(voucherInterval);
        const targetMs = new Date(expiresAtIso).getTime();

        const tick = () => {
            const diffSec = Math.max(0, Math.floor((targetMs - Date.now()) / 1000));
            const days = Math.floor(diffSec / 86400);
            const hours = Math.floor((diffSec % 86400) / 3600);
            const mins = String(Math.floor((diffSec % 3600) / 60)).padStart(2, "0");
            const secs = String(diffSec % 60).padStart(2, "0");
            if (voucherTimerEl) {
                if (diffSec <= 0) {
                    voucherTimerEl.textContent = "Hết hạn";
                } else if (days > 0) {
                    voucherTimerEl.textContent = `${days}d ${String(hours).padStart(2, "0")}:${mins}:${secs}`;
                } else if (hours > 0) {
                    voucherTimerEl.textContent = `${String(hours).padStart(2, "0")}:${mins}:${secs}`;
                } else {
                    voucherTimerEl.textContent = `${mins}:${secs}`;
                }
            }
            if (diffSec <= 0 && voucherInterval) {
                clearInterval(voucherInterval);
                voucherInterval = null;
            }
        };
        tick();
        voucherInterval = setInterval(tick, 1000);
    }

    function renderFlashVoucher(code, discountType, discountValue, expiresAt) {
        if (!voucherBanner) return;
        voucherBanner.classList.remove("hidden");
        if (voucherCodeEl) voucherCodeEl.textContent = code;
        if (voucherDescEl) {
            voucherDescEl.textContent =
                discountType === "PERCENT"
                    ? `Giảm ${discountValue}% (chỉ hiệu lực 5 phút)`
                    : `Giảm ${formatVnd(discountValue)} (chỉ hiệu lực 5 phút)`;
        }
        startVoucherCountdown(expiresAt);
    }

    function updatePinnedProduct(prod) {
        const nameEl = document.getElementById("pinned-product-name");
        const codeEl = document.getElementById("pinned-product-code");
        const priceEl = document.getElementById("pinned-product-price");
        const stockEl = document.getElementById("pinned-product-stock");
        const quickBtn = document.getElementById("btn-quick-buy-pinned");

        if (nameEl) nameEl.textContent = prod.name;
        if (codeEl) codeEl.textContent = prod.live_code;
        if (priceEl) priceEl.textContent = formatVnd(prod.live_price);
        if (stockEl) {
            stockEl.textContent = `Tồn kho: ${prod.stock_quantity}`;
            stockEl.dataset.productId = String(prod.id);
        }
        if (quickBtn) quickBtn.dataset.liveCode = prod.live_code;
    }

    function updateStockDisplay(productId, stockQty) {
        document
            .querySelectorAll(`[data-stock-product-id="${productId}"]`)
            .forEach((el) => {
                el.textContent = `Còn ${stockQty}`;
            });
        const pinnedStock = document.getElementById("pinned-product-stock");
        if (pinnedStock && pinnedStock.dataset.productId === String(productId)) {
            pinnedStock.textContent = `Tồn kho: ${stockQty}`;
        }
    }

    function setModalPaymentStatus(message, isSuccess = true) {
        if (!modalPaymentStatusEl) return;
        if (!message) {
            modalPaymentStatusEl.classList.add("hidden");
            modalPaymentStatusEl.textContent = "";
            return;
        }
        modalPaymentStatusEl.classList.remove("hidden");
        modalPaymentStatusEl.className = isSuccess
            ? "text-xs px-3.5 py-2.5 rounded-xl border bg-emerald-50 text-emerald-700 border-emerald-200 font-medium"
            : "text-xs px-3.5 py-2.5 rounded-xl border bg-rose-50 text-rose-700 border-rose-200 font-medium";
        modalPaymentStatusEl.textContent = message;
    }

    async function prepareModalVietqr(orderCode) {
        if (!modalConfirmBtn) return;
        currentModalVietqr = null;
        modalConfirmBtn.disabled = true;
        modalConfirmBtn.textContent = "Đang khởi tạo mã VietQR...";
        try {
            const res = await fetch("/api/payments/vietqr/create", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ order_code: orderCode }),
            });
            if (!res.ok) {
                modalConfirmBtn.textContent = "Thanh toán tại trang chi tiết đơn";
                return;
            }
            const data = await res.json();
            currentModalVietqr = data;
            if (modalQrImg && data.qr_url) modalQrImg.src = data.qr_url;
            if (modalVietqrRefRow && modalVietqrRefEl && data.transaction_ref) {
                modalVietqrRefEl.textContent = data.transaction_ref;
                modalVietqrRefRow.classList.remove("hidden");
            }
            modalConfirmBtn.disabled = false;
            modalConfirmBtn.textContent = "Xác nhận thanh toán VietQR ngay (HMAC-SHA256)";
        } catch (_) {
            modalConfirmBtn.textContent = "Thanh toán tại trang chi tiết đơn";
        }
    }

    function openOrderModal(evt) {
        if (!orderModal) return;
        if (modalTitleEl) modalTitleEl.textContent = "Chốt đơn Livestream Thành công!";
        if (modalCodeEl) modalCodeEl.textContent = evt.order_code;
        if (modalAmountEl) modalAmountEl.textContent = formatVnd(evt.amount);
        if (modalQrImg && evt.vietqr_url) modalQrImg.src = evt.vietqr_url;
        if (modalLinkEl && evt.checkout_url) {
            modalLinkEl.href = evt.checkout_url;
            modalLinkEl.textContent = "Áp Flash Voucher / Chi tiết đơn →";
        }
        if (modalVietqrRefRow) modalVietqrRefRow.classList.add("hidden");
        if (modalInvoicePdfLink) {
            modalInvoicePdfLink.classList.add("hidden");
            modalInvoicePdfLink.classList.remove("block");
            modalInvoicePdfLink.href = "#";
        }
        if (modalConfirmBtn) {
            modalConfirmBtn.classList.remove("hidden");
            modalConfirmBtn.disabled = true;
        }
        setModalPaymentStatus("");
        orderModal.classList.remove("hidden");
        orderModal.classList.add("flex");
        void prepareModalVietqr(evt.order_code);
    }

    if (modalConfirmBtn) {
        modalConfirmBtn.addEventListener("click", async () => {
            if (!currentModalVietqr) return;
            modalConfirmBtn.disabled = true;
            modalConfirmBtn.textContent = "Đang xác thực chữ ký HMAC-SHA256...";
            try {
                const res = await fetch("/api/payments/vietqr/confirm-sandbox", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        order_code: currentModalVietqr.order_code,
                        transaction_ref: currentModalVietqr.transaction_ref,
                        amount: currentModalVietqr.amount,
                        signature: currentModalVietqr.sandbox_signature,
                    }),
                });
                const data = await res.json();
                if (!res.ok) {
                    setModalPaymentStatus(data.detail || "Xác nhận thanh toán VietQR thất bại.", false);
                    modalConfirmBtn.disabled = false;
                    modalConfirmBtn.textContent = "Thử xác nhận VietQR lại";
                    return;
                }
                if (modalTitleEl) modalTitleEl.textContent = "Thanh toán VietQR Thành công!";
                setModalPaymentStatus(
                    `Đơn ${data.order_code} đã xác thực chữ ký HMAC-SHA256 và chuyển trạng thái CONFIRMED.`,
                    true
                );
                modalConfirmBtn.classList.add("hidden");
                if (modalInvoicePdfLink) {
                    modalInvoicePdfLink.href = `/api/orders/${encodeURIComponent(data.order_code)}/invoice.pdf`;
                    modalInvoicePdfLink.classList.remove("hidden");
                    modalInvoicePdfLink.classList.add("block");
                }
                if (modalLinkEl) {
                    modalLinkEl.textContent = "Xem chi tiết & Xác thực hóa đơn →";
                }
                if (window.techliveTrack) {
                    window.techliveTrack("purchase", String(data.order_code));
                }
                showAlert(`Đã thanh toán VietQR thành công cho đơn ${data.order_code}!`, false);
            } catch (_) {
                setModalPaymentStatus("Lỗi kết nối khi xác nhận VietQR.", false);
                modalConfirmBtn.disabled = false;
                modalConfirmBtn.textContent = "Xác nhận thanh toán VietQR ngay (HMAC-SHA256)";
            }
        });
    }

    if (modalCloseBtn && orderModal) {
        modalCloseBtn.addEventListener("click", () => {
            orderModal.classList.add("hidden");
            orderModal.classList.remove("flex");
        });
    }

    // Initialize existing active Flash Voucher countdown if present on SSR render
    if (voucherBanner && voucherBanner.dataset.expiresAt) {
        startVoucherCountdown(voucherBanner.dataset.expiresAt);
    }

    // Assign a stable anonymous viewer cookie so multiple guest tabs deduplicate cleanly
    if (!document.cookie.includes("live_viewer_id=")) {
        const randId = Math.random().toString(36).slice(2) + Date.now().toString(36);
        document.cookie = `live_viewer_id=${randId}; path=/; SameSite=Lax`;
    }

    const wsScheme = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${wsScheme}://${window.location.host}/ws/live/${sessionId}`);

    // Close WebSocket immediately on navigation/tab-close so bfcache never leaves zombie viewers
    function closeSocketCleanly() {
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
            ws.close(1000, "page_leave");
        }
    }
    window.addEventListener("pagehide", closeSocketCleanly);
    window.addEventListener("beforeunload", closeSocketCleanly);
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            window.location.reload();
        }
    });

    ws.addEventListener("message", (event) => {
        const msg = JSON.parse(event.data);
        if (msg.type === "ccv_update") {
            if (ccvBadge) ccvBadge.textContent = String(msg.ccv);
        } else if (msg.type === "new_comment") {
            appendComment(msg.user_name, msg.content, Boolean(msg.is_order_syntax));
        } else if (msg.type === "product_pinned" && msg.product) {
            updatePinnedProduct(msg.product);
        } else if (msg.type === "flash_voucher") {
            renderFlashVoucher(
                msg.code,
                msg.discount_type,
                msg.discount_value,
                msg.expires_at
            );
        } else if (msg.type === "stock_updated") {
            updateStockDisplay(msg.product_id, msg.stock_quantity);
        } else if (msg.type === "order_draft_created") {
            showAlert(`Chốt đơn thành công! Mã đơn: ${msg.order_code}`, false);
            openOrderModal(msg);
        } else if (msg.type === "order_error") {
            showAlert(msg.message || "Không thể chốt đơn.", true);
        } else if (msg.type === "session_status") {
            const statusEl = document.getElementById("live-status-badge");
            if (statusEl) statusEl.textContent = msg.status;
        }
    });

    function sendComment(text) {
        const trimmed = (text || "").trim();
        if (!trimmed || ws.readyState !== WebSocket.OPEN) return;
        ws.send(JSON.stringify({ type: "chat_comment", content: trimmed }));
        if (/^#MUA\s+/i.test(trimmed) && window.techliveTrack) {
            window.techliveTrack("comment_order", String(sessionId));
        }
    }

    async function loadReferralStatus() {
        const urlInput = document.getElementById("referral-share-url");
        const progressEl = document.getElementById("referral-progress");
        const copyBtn = document.getElementById("btn-copy-referral");
        const fbEl = document.getElementById("referral-feedback");
        if (!urlInput || !progressEl) return;

        try {
            const res = await fetch(`/api/marketing/referral/me?session_id=${encodeURIComponent(sessionId)}`);
            if (!res.ok) return;
            const data = await res.json();
            urlInput.value = data.share_url;
            progressEl.textContent = `${data.valid_clicks}/${data.target_clicks} click hợp lệ`;
            if (data.reward_coupon_code && fbEl) {
                fbEl.classList.remove("hidden");
                fbEl.textContent = `Đã mở khóa Voucher 100.000₫: ${data.reward_coupon_code}`;
            }
            if (copyBtn) {
                copyBtn.addEventListener("click", async () => {
                    try {
                        await navigator.clipboard.writeText(urlInput.value);
                    } catch (_) {
                        urlInput.select();
                    }
                    if (window.techliveTrack) {
                        window.techliveTrack("share_live", String(sessionId));
                    }
                    if (fbEl) {
                        fbEl.classList.remove("hidden");
                        fbEl.textContent = `Đã sao chép link chia sẻ: ${urlInput.value}`;
                    }
                });
            }
        } catch (_) {}
    }
    void loadReferralStatus();

    if (chatForm && chatInput) {
        chatForm.addEventListener("submit", (e) => {
            e.preventDefault();
            sendComment(chatInput.value);
            chatInput.value = "";
        });
    }

    document.querySelectorAll(".btn-quick-mua").forEach((btn) => {
        btn.addEventListener("click", () => {
            const code = btn.dataset.liveCode;
            if (!code) return;
            if (chatInput) {
                chatInput.value = `#MUA ${code} 1`;
                chatInput.focus();
            }
        });
    });
})();
