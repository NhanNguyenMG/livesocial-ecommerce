/* Interactive Apache ECharts 5 BI Dashboard controller for TechLive Store. */

(() => {
    "use strict";

    const dom = {
        alertBox: document.getElementById("dashboard-alert"),
        filterRange: document.getElementById("filter-range"),
        filterDateFrom: document.getElementById("filter-date-from"),
        filterDateTo: document.getElementById("filter-date-to"),
        filterCategory: document.getElementById("filter-category"),
        filterUtm: document.getElementById("filter-utm"),
        filterOrderSource: document.getElementById("filter-order-source"),
        btnReset: document.getElementById("btn-reset-filters"),
        btnRefresh: document.getElementById("btn-refresh-dashboard"),
        activeCrossFilters: document.getElementById("active-cross-filters"),
        kpiRevenue: document.getElementById("kpi-revenue"),
        kpiRevenueSub: document.getElementById("kpi-revenue-sub"),
        kpiOrders: document.getElementById("kpi-orders"),
        kpiOrdersSub: document.getElementById("kpi-orders-sub"),
        kpiLiveRate: document.getElementById("kpi-live-rate"),
        kpiLiveRateSub: document.getElementById("kpi-live-rate-sub"),
        kpiAlerts: document.getElementById("kpi-alerts"),
        liveSessionSelect: document.getElementById("live-session-select"),
        timelineWsStatus: document.getElementById("timeline-ws-status"),
        convSummaryPills: document.getElementById("conv-summary-pills"),
        secFailureRate: document.getElementById("sec-failure-rate"),
        secChecksum: document.getElementById("sec-checksum"),
        secLogin: document.getElementById("sec-login"),
        secCancel: document.getElementById("sec-cancel"),
        secSpam: document.getElementById("sec-spam"),
        secTopIps: document.getElementById("security-top-ips"),
        secLogsTbody: document.getElementById("security-logs-tbody"),
        drilldownCount: document.getElementById("drilldown-count"),
        drilldownTbody: document.getElementById("drilldown-tbody"),
    };

    if (!dom.filterRange || !dom.drilldownTbody) {
        return;
    }

    const state = {
        range: "180d",
        dateFrom: "",
        dateTo: "",
        category: "",
        utmSource: "",
        orderSource: "ALL",
        province: "",
        sessionId: null,
        geoRegistered: false,
        geoProvinceNames: [],
        activeSocket: null,
        activeWsSessionId: null,
        wsRefreshTimer: null,
        charts: {},
    };

    function formatVnd(value) {
        return Number(value || 0).toLocaleString("vi-VN") + "₫";
    }

    function formatShortVnd(value) {
        const num = Number(value || 0);
        if (num >= 1_000_000_000) return (num / 1_000_000_000).toFixed(1) + " tỷ";
        if (num >= 1_000_000) return (num / 1_000_000).toFixed(1) + " tr";
        if (num >= 1_000) return Math.round(num / 1_000) + "k";
        return String(num);
    }

    function formatDateTime(isoStr) {
        if (!isoStr) return "—";
        const d = new Date(isoStr);
        if (Number.isNaN(d.getTime())) return String(isoStr);
        return d.toLocaleString("vi-VN", {
            year: "numeric",
            month: "2-digit",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
        });
    }

    function escapeHtml(raw) {
        return String(raw ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function showAlert(message, isError = true) {
        if (!dom.alertBox) return;
        dom.alertBox.classList.remove("hidden");
        dom.alertBox.className = isError
            ? "text-sm px-4 py-3 rounded-xl border bg-rose-50 text-rose-700 border-rose-200"
            : "text-sm px-4 py-3 rounded-xl border bg-emerald-50 text-emerald-700 border-emerald-200";
        dom.alertBox.textContent = message;
    }

    function hideAlert() {
        if (!dom.alertBox) return;
        dom.alertBox.classList.add("hidden");
        dom.alertBox.textContent = "";
    }

    function getLocalIsoToday() {
        const now = new Date();
        const pad = (n) => String(n).padStart(2, "0");
        const localStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
        const utcStr = now.toISOString().slice(0, 10);
        return localStr >= utcStr ? localStr : utcStr;
    }

    function applyPresetDates(preset) {
        if (preset === "all") {
            state.dateFrom = "";
            state.dateTo = "";
            if (dom.filterDateFrom) dom.filterDateFrom.value = "";
            if (dom.filterDateTo) dom.filterDateTo.value = "";
            return;
        }
        const days = parseInt(preset, 10) || 180;
        const todayStr = getLocalIsoToday();
        const endDate = new Date(`${todayStr}T00:00:00Z`);
        const startDate = new Date(endDate.getTime() - days * 86400000);
        const fromStr = startDate.toISOString().slice(0, 10);

        state.dateFrom = fromStr;
        state.dateTo = todayStr;
        if (dom.filterDateFrom) dom.filterDateFrom.value = fromStr;
        if (dom.filterDateTo) dom.filterDateTo.value = todayStr;
    }

    function buildQueryParams(options = {}) {
        const {
            includeCategory = true,
            includeUtm = true,
            includeOrderSource = true,
            includeProvince = true,
            extra = {},
        } = options;

        const params = new URLSearchParams();
        if (state.dateFrom) params.set("date_from", state.dateFrom);
        if (state.dateTo) params.set("date_to", state.dateTo);
        if (includeCategory && state.category) params.set("category", state.category);
        if (includeUtm && state.utmSource) params.set("utm_source", state.utmSource);
        if (includeOrderSource && state.orderSource && state.orderSource !== "ALL") {
            params.set("order_source", state.orderSource);
        }
        if (includeProvince && state.province) params.set("province", state.province);

        Object.entries(extra).forEach(([k, v]) => {
            if (v !== null && v !== undefined && v !== "") {
                params.set(k, String(v));
            }
        });
        return params.toString();
    }

    async function fetchJson(url) {
        const res = await fetch(url, { headers: { Accept: "application/json" } });
        if (!res.ok) {
            let detail = `HTTP ${res.status}`;
            try {
                const body = await res.json();
                if (body && body.detail) detail = String(body.detail);
            } catch (_err) {
                // Keep HTTP status fallback
            }
            throw new Error(detail);
        }
        return res.json();
    }

    function getChart(containerId) {
        if (typeof echarts === "undefined") return null;
        const el = document.getElementById(containerId);
        if (!el) return null;
        if (!state.charts[containerId]) {
            state.charts[containerId] = echarts.getInstanceByDom(el) || echarts.init(el);
        }
        return state.charts[containerId];
    }

    function renderCrossFilterBadges() {
        if (!dom.activeCrossFilters) return;
        dom.activeCrossFilters.replaceChildren();

        const badges = [];
        if (state.utmSource) {
            badges.push({
                label: `Kênh UTM: ${state.utmSource} ×`,
                onClear: () => {
                    state.utmSource = "";
                    if (dom.filterUtm) dom.filterUtm.value = "";
                    void refreshFilteredData();
                },
            });
        }
        if (state.province) {
            badges.push({
                label: `Tỉnh/Thành: ${state.province} ×`,
                onClear: () => {
                    state.province = "";
                    void refreshFilteredData();
                },
            });
        }
        if (state.category) {
            badges.push({
                label: `Danh mục: ${state.category} ×`,
                onClear: () => {
                    state.category = "";
                    if (dom.filterCategory) dom.filterCategory.value = "";
                    void refreshFilteredData();
                },
            });
        }

        if (badges.length === 0) {
            const hint = document.createElement("span");
            hint.className = "text-slate-400";
            hint.textContent = "Chưa chọn — Nhấp vào cột UTM hoặc Tỉnh/Thành trên bản đồ để lọc nhanh.";
            dom.activeCrossFilters.appendChild(hint);
            return;
        }

        badges.forEach((b) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className =
                "px-3 py-1 rounded-full bg-sky-500/12 hover:bg-sky-500/20 text-sky-800 font-semibold transition-colors";
            btn.textContent = b.label;
            btn.addEventListener("click", b.onClear);
            dom.activeCrossFilters.appendChild(btn);
        });
    }

    function syncUtmDropdown(utmSources) {
        if (!dom.filterUtm) return;
        const current = state.utmSource;
        const seen = new Set();
        const ordered = [];

        (utmSources || []).forEach((src) => {
            if (src && !seen.has(src)) {
                seen.add(src);
                ordered.push(src);
            }
        });
        if (current && !seen.has(current)) {
            ordered.push(current);
        }

        dom.filterUtm.replaceChildren();
        const allOpt = document.createElement("option");
        allOpt.value = "";
        allOpt.textContent = "Tất cả kênh UTM";
        dom.filterUtm.appendChild(allOpt);

        ordered.forEach((src) => {
            const opt = document.createElement("option");
            opt.value = src;
            opt.textContent = src;
            dom.filterUtm.appendChild(opt);
        });
        dom.filterUtm.value = current;
    }

    function renderOverview(data) {
        if (dom.kpiRevenue) dom.kpiRevenue.textContent = formatVnd(data.total_revenue);
        if (dom.kpiRevenueSub) {
            dom.kpiRevenueSub.textContent = `AOV: ${formatVnd(data.avg_order_value)} • Peak CCV: ${data.peak_ccv || 0}`;
        }
        if (dom.kpiOrders) dom.kpiOrders.textContent = Number(data.total_orders || 0).toLocaleString("vi-VN");
        if (dom.kpiOrdersSub) {
            dom.kpiOrdersSub.textContent = `Web: ${data.web_orders || 0} • Live: ${data.live_orders || 0} • Giao: ${data.delivered_orders || 0}`;
        }
        if (dom.kpiLiveRate) dom.kpiLiveRate.textContent = `${Number(data.live_success_rate || 0).toFixed(1)}%`;
        if (dom.kpiLiveRateSub) {
            dom.kpiLiveRateSub.textContent = `Xác nhận: ${data.confirmed_orders || 0} • Hủy: ${data.cancelled_orders || 0}`;
        }
        if (dom.kpiAlerts) dom.kpiAlerts.textContent = Number(data.security_alert_count || 0).toLocaleString("vi-VN");

        if (data.filter_options && Array.isArray(data.filter_options.utm_sources)) {
            syncUtmDropdown(data.filter_options.utm_sources);
        }
    }

    function closeTimelineSocket() {
        if (state.wsRefreshTimer) {
            clearTimeout(state.wsRefreshTimer);
            state.wsRefreshTimer = null;
        }
        if (state.activeSocket) {
            const sock = state.activeSocket;
            state.activeSocket = null;
            state.activeWsSessionId = null;
            if (sock.readyState === WebSocket.OPEN || sock.readyState === WebSocket.CONNECTING) {
                sock.close(1000, "dashboard_switch");
            }
        }
    }

    function updateWsStatusBadge(selectedSession, connected = false) {
        if (!dom.timelineWsStatus) return;
        if (!selectedSession) {
            dom.timelineWsStatus.className = "text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-100 text-slate-600";
            dom.timelineWsStatus.textContent = "Chưa có phiên";
            return;
        }
        if (selectedSession.status === "LIVE") {
            dom.timelineWsStatus.className = connected
                ? "text-xs font-semibold px-2.5 py-1 rounded-full bg-rose-600 text-white"
                : "text-xs font-semibold px-2.5 py-1 rounded-full bg-amber-100 text-amber-800";
            dom.timelineWsStatus.textContent = connected
                ? "● LIVE • Đồng bộ Real-time"
                : "LIVE • Đang kết nối WS...";
        } else if (selectedSession.status === "SCHEDULED") {
            dom.timelineWsStatus.className = "text-xs font-semibold px-2.5 py-1 rounded-full bg-amber-100 text-amber-800";
            dom.timelineWsStatus.textContent = "SCHEDULED";
        } else {
            dom.timelineWsStatus.className = "text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-200 text-slate-700";
            dom.timelineWsStatus.textContent = selectedSession.status || "ENDED";
        }
    }

    function ensureLiveTimelineSocket(selectedSession) {
        if (!selectedSession || selectedSession.status !== "LIVE") {
            closeTimelineSocket();
            updateWsStatusBadge(selectedSession, false);
            return;
        }

        if (
            state.activeSocket &&
            state.activeWsSessionId === selectedSession.id &&
            (state.activeSocket.readyState === WebSocket.OPEN ||
                state.activeSocket.readyState === WebSocket.CONNECTING)
        ) {
            return;
        }

        closeTimelineSocket();
        updateWsStatusBadge(selectedSession, false);

        const wsScheme = window.location.protocol === "https:" ? "wss" : "ws";
        const ws = new WebSocket(`${wsScheme}://${window.location.host}/ws/live/${selectedSession.id}`);
        state.activeSocket = ws;
        state.activeWsSessionId = selectedSession.id;

        ws.addEventListener("open", () => {
            updateWsStatusBadge(selectedSession, true);
        });

        ws.addEventListener("message", (event) => {
            let msg;
            try {
                msg = JSON.parse(event.data);
            } catch (_err) {
                return;
            }
            const interestingTypes = new Set([
                "ccv_update",
                "new_comment",
                "stock_updated",
                "session_status",
            ]);
            if (!interestingTypes.has(msg.type)) return;

            if (state.wsRefreshTimer) clearTimeout(state.wsRefreshTimer);
            state.wsRefreshTimer = setTimeout(() => {
                void loadLiveTimeline(selectedSession.id);
                if (msg.type === "ccv_update" && Number(msg.minute_revenue || 0) > 0) {
                    void refreshFilteredData();
                } else if (msg.type === "session_status") {
                    void loadLiveTimeline(selectedSession.id);
                }
            }, 900);
        });

        ws.addEventListener("close", () => {
            if (state.activeSocket === ws) {
                state.activeSocket = null;
                state.activeWsSessionId = null;
            }
            updateWsStatusBadge(selectedSession, false);
        });
    }

    function renderLiveTimeline(data) {
        if (dom.liveSessionSelect) {
            dom.liveSessionSelect.replaceChildren();
            const sessions = data.sessions || [];
            if (sessions.length === 0) {
                const emptyOpt = document.createElement("option");
                emptyOpt.value = "";
                emptyOpt.textContent = "Chưa có phiên Livestream";
                dom.liveSessionSelect.appendChild(emptyOpt);
            } else {
                sessions.forEach((sess) => {
                    const opt = document.createElement("option");
                    opt.value = String(sess.id);
                    opt.textContent = `[${sess.status}] ${sess.title}`;
                    dom.liveSessionSelect.appendChild(opt);
                });
                if (data.selected_session) {
                    dom.liveSessionSelect.value = String(data.selected_session.id);
                    state.sessionId = data.selected_session.id;
                }
            }
        }

        ensureLiveTimelineSocket(data.selected_session || null);

        const chart = getChart("chart-live-timeline");
        if (!chart) return;

        const points = data.points || [];
        const labels = points.map((p) => p.minute_label);
        const ccvData = points.map((p) => p.ccv_count);
        const commentData = points.map((p) => p.comment_count);
        const revenueData = points.map((p) => p.revenue_amount);

        chart.setOption({
            tooltip: {
                trigger: "axis",
                formatter: (params) => {
                    if (!Array.isArray(params) || params.length === 0) return "";
                    const title = escapeHtml(params[0].axisValue);
                    const lines = params.map((item) => {
                        const val = item.seriesName === "Doanh thu/phút"
                            ? formatVnd(item.value)
                            : Number(item.value || 0).toLocaleString("vi-VN");
                        return `${escapeHtml(item.seriesName)}: <strong>${escapeHtml(val)}</strong>`;
                    });
                    return `<div><strong>Phút ${title}</strong><br/>${lines.join("<br/>")}</div>`;
                },
            },
            legend: {
                data: ["CCV", "Bình luận/phút", "Doanh thu/phút"],
                bottom: 0,
            },
            grid: { left: 48, right: 64, top: 32, bottom: 48 },
            xAxis: {
                type: "category",
                data: labels.length ? labels : ["Chưa có dữ liệu"],
                axisLabel: { fontSize: 11, color: "#64748b" },
            },
            yAxis: [
                {
                    type: "value",
                    name: "CCV / Bình luận",
                    nameTextStyle: { color: "#64748b", fontSize: 11 },
                    splitLine: { lineStyle: { color: "#f1f5f9" } },
                },
                {
                    type: "value",
                    name: "Doanh thu",
                    nameTextStyle: { color: "#64748b", fontSize: 11 },
                    axisLabel: { formatter: (val) => formatShortVnd(val) },
                    splitLine: { show: false },
                },
            ],
            series: [
                {
                    name: "CCV",
                    type: "line",
                    smooth: true,
                    yAxisIndex: 0,
                    itemStyle: { color: "#0284c7" },
                    areaStyle: { color: "rgba(2, 132, 199, 0.12)" },
                    data: ccvData,
                },
                {
                    name: "Bình luận/phút",
                    type: "line",
                    smooth: true,
                    yAxisIndex: 0,
                    itemStyle: { color: "#d97706" },
                    data: commentData,
                },
                {
                    name: "Doanh thu/phút",
                    type: "bar",
                    yAxisIndex: 1,
                    barMaxWidth: 16,
                    itemStyle: { color: "#059669", borderRadius: [5, 5, 0, 0] },
                    data: revenueData,
                },
            ],
        }, true);
    }

    function renderFunnel(data) {
        const chart = getChart("chart-funnel");
        if (!chart) return;

        const stages = data.stages || [];
        const funnelData = stages.map((st) => ({
            name: st.label,
            value: st.count,
            conversionRate: st.conversion_rate,
        }));

        chart.setOption({
            tooltip: {
                trigger: "item",
                formatter: (params) => {
                    const rate = params.data && params.data.conversionRate !== undefined
                        ? params.data.conversionRate
                        : 0;
                    return `${escapeHtml(params.name)}<br/>Số lượng: <strong>${Number(params.value || 0).toLocaleString("vi-VN")}</strong> (${escapeHtml(rate)}%)`;
                },
            },
            color: ["#202124", "#0284c7", "#38bdf8", "#059669"],
            legend: {
                bottom: 0,
                textStyle: { fontSize: 11, color: "#475569" },
                itemWidth: 10,
                itemHeight: 10,
            },
            series: [
                {
                    name: "Phễu chuyển đổi",
                    type: "funnel",
                    left: "8%",
                    top: 12,
                    bottom: 52,
                    width: "84%",
                    minSize: "34%",
                    sort: "none",
                    gap: 6,
                    label: {
                        show: true,
                        position: "inside",
                        formatter: (p) => `${p.data.conversionRate ?? 0}%`,
                        color: "#ffffff",
                        fontSize: 12,
                        fontWeight: 600,
                    },
                    itemStyle: { borderColor: "#ffffff", borderWidth: 1.5, borderRadius: 4 },
                    data: funnelData,
                },
            ],
        }, true);
    }

    function renderLiveConversion(data) {
        const summary = data.summary || {};
        if (dom.convSummaryPills) {
            dom.convSummaryPills.replaceChildren();

            const okPill = document.createElement("span");
            okPill.className = "px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700";
            okPill.textContent = `Thành công: ${summary.success_count || 0} (${Number(summary.success_rate || 0).toFixed(1)}%)`;

            const cancelPill = document.createElement("span");
            cancelPill.className = "px-2.5 py-1 rounded-full bg-rose-50 text-rose-700";
            cancelPill.textContent = `Hủy đơn: ${summary.cancelled_count || 0} (${Number(summary.cancel_rate || 0).toFixed(1)}%)`;

            const pendingPill = document.createElement("span");
            pendingPill.className = "px-2.5 py-1 rounded-full bg-amber-50 text-amber-800";
            pendingPill.textContent = `Đang chờ: ${summary.pending_count || 0}`;

            dom.convSummaryPills.appendChild(okPill);
            dom.convSummaryPills.appendChild(cancelPill);
            dom.convSummaryPills.appendChild(pendingPill);
        }

        const convChart = getChart("chart-live-conversion");
        if (convChart) {
            const trend = data.monthly_trend || [];
            convChart.setOption({
                tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
                legend: { data: ["Thành công", "Hủy đơn"], bottom: 0 },
                grid: { left: 42, right: 16, top: 24, bottom: 48 },
                xAxis: {
                    type: "category",
                    data: trend.map((m) => m.month),
                    axisLabel: { fontSize: 11, color: "#64748b" },
                },
                yAxis: {
                    type: "value",
                    splitLine: { lineStyle: { color: "#f1f5f9" } },
                },
                series: [
                    {
                        name: "Thành công",
                        type: "bar",
                        stack: "orders",
                        barMaxWidth: 28,
                        itemStyle: { color: "#10b981" },
                        data: trend.map((m) => m.success_count),
                    },
                    {
                        name: "Hủy đơn",
                        type: "bar",
                        stack: "orders",
                        barMaxWidth: 28,
                        itemStyle: { color: "#f43f5e", borderRadius: [4, 4, 0, 0] },
                        data: trend.map((m) => m.cancelled_count),
                    },
                ],
            }, true);
        }

        const reasonsChart = getChart("chart-cancel-reasons");
        if (reasonsChart) {
            const reasons = [...(data.cancel_reasons || [])].reverse();
            reasonsChart.setOption({
                title: {
                    text: "Phân bổ lý do hủy đơn",
                    left: "left",
                    textStyle: { fontSize: 12, fontWeight: 600, color: "#475569" },
                },
                tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
                grid: { left: 215, right: 24, top: 34, bottom: 24 },
                xAxis: {
                    type: "value",
                    splitLine: { lineStyle: { color: "#f1f5f9" } },
                },
                yAxis: {
                    type: "category",
                    data: reasons.map((r) => r.reason),
                    axisLabel: {
                        fontSize: 11,
                        color: "#334155",
                        width: 205,
                        overflow: "break",
                        lineHeight: 14,
                    },
                },
                series: [
                    {
                        name: "Số đơn hủy",
                        type: "bar",
                        barMaxWidth: 18,
                        itemStyle: { color: "#fb7185", borderRadius: [0, 4, 4, 0] },
                        data: reasons.map((r) => r.count),
                    },
                ],
            }, true);
        }
    }

    async function ensureVietnamGeoRegistered() {
        if (state.geoRegistered) return true;
        if (typeof echarts === "undefined") return false;
        const geoJson = await fetchJson("/static/geo/vietnam_provinces.geojson");
        echarts.registerMap("vietnam", geoJson);
        state.geoProvinceNames = (geoJson.features || [])
            .map((f) => f && f.properties && f.properties.name)
            .filter(Boolean);
        state.geoRegistered = true;
        return true;
    }

    function renderUtmChart(utmChannels) {
        const chart = getChart("chart-utm");
        if (!chart) return;

        const channels = utmChannels || [];
        const labels = channels.map((c) => c.utm_source);
        const revenues = channels.map((c) => ({
            value: c.revenue,
            orders: c.orders,
            itemStyle: {
                color: state.utmSource && state.utmSource === c.utm_source
                    ? "#e11d48"
                    : state.utmSource
                        ? "rgba(2, 132, 199, 0.30)"
                        : "#202124",
                borderRadius: [5, 5, 0, 0],
            },
        }));
        const orderCounts = channels.map((c) => c.orders);

        chart.setOption({
            tooltip: {
                trigger: "axis",
                axisPointer: { type: "shadow" },
                formatter: (params) => {
                    if (!Array.isArray(params) || !params.length) return "";
                    const ch = escapeHtml(params[0].axisValue);
                    const rev = params[0] ? formatVnd(params[0].value) : "0₫";
                    const ord = params[1] ? params[1].value : 0;
                    return `<div><strong>UTM: ${ch}</strong><br/>Doanh thu: <strong>${escapeHtml(rev)}</strong><br/>Số đơn: <strong>${escapeHtml(ord)}</strong><br/><span style="color:#64748b">Nhấp để lọc chéo</span></div>`;
                },
            },
            legend: { data: ["Doanh thu (₫)", "Số đơn"], bottom: 0 },
            grid: { left: 60, right: 48, top: 36, bottom: 68 },
            xAxis: {
                type: "category",
                data: labels.length ? labels : ["Chưa có UTM"],
                axisLabel: { fontSize: 11, color: "#334155", interval: 0, rotate: 18, margin: 12 },
            },
            yAxis: [
                {
                    type: "value",
                    name: "Doanh thu",
                    axisLabel: { formatter: (v) => formatShortVnd(v) },
                    splitLine: { lineStyle: { color: "#f1f5f9" } },
                },
                {
                    type: "value",
                    name: "Đơn",
                    splitLine: { show: false },
                },
            ],
            series: [
                {
                    name: "Doanh thu (₫)",
                    type: "bar",
                    yAxisIndex: 0,
                    barMaxWidth: 26,
                    itemStyle: { color: "#202124", borderRadius: [5, 5, 0, 0] },
                    data: revenues,
                },
                {
                    name: "Số đơn",
                    type: "bar",
                    yAxisIndex: 1,
                    barMaxWidth: 18,
                    itemStyle: { color: "#0ea5e9", borderRadius: [4, 4, 0, 0] },
                    data: orderCounts,
                },
            ],
        }, true);

        chart.off("click");
        chart.on("click", (params) => {
            if (!params || !params.name || params.name === "Chưa có UTM") return;
            const clickedUtm = String(params.name);
            state.utmSource = state.utmSource === clickedUtm ? "" : clickedUtm;
            if (dom.filterUtm) dom.filterUtm.value = state.utmSource;
            void refreshFilteredData();
        });
    }

    async function renderGeoMap(provinces) {
        const chart = getChart("chart-geo-map");
        if (!chart) return;

        await ensureVietnamGeoRegistered();

        const byProv = new Map((provinces || []).map((p) => [p.province, p]));
        let maxOrders = 1;
        (provinces || []).forEach((p) => {
            if (p.orders > maxOrders) maxOrders = p.orders;
        });

        const allNames = state.geoProvinceNames.length
            ? state.geoProvinceNames
            : Array.from(byProv.keys());

        const mapSeriesData = allNames.map((provName) => {
            const hit = byProv.get(provName);
            const orders = hit ? hit.orders : 0;
            const revenue = hit ? hit.revenue : 0;
            const isSelected = state.province === provName;
            return {
                name: provName,
                value: orders,
                revenue,
                itemStyle: isSelected
                    ? { areaColor: "#f59e0b", borderColor: "#be123c", borderWidth: 2.2 }
                    : undefined,
            };
        });

        chart.setOption({
            tooltip: {
                trigger: "item",
                formatter: (params) => {
                    const name = escapeHtml(params.name || "Không rõ");
                    const orders = params.data ? Number(params.data.value || 0) : 0;
                    const rev = params.data ? formatVnd(params.data.revenue || 0) : "0₫";
                    return `<div><strong>${name}</strong><br/>Số đơn: <strong>${orders.toLocaleString("vi-VN")}</strong><br/>Doanh thu: <strong>${escapeHtml(rev)}</strong><br/><span style="color:#64748b">Nhấp để lọc chéo tỉnh/thành</span></div>`;
                },
            },
            visualMap: {
                min: 0,
                max: maxOrders,
                left: 8,
                bottom: 8,
                text: ["Cao", "Thấp"],
                calculable: true,
                inRange: {
                    color: ["#f0f9ff", "#7dd3fc", "#0284c7"],
                },
            },
            series: [
                {
                    name: "Đơn hàng Việt Nam",
                    type: "map",
                    map: "vietnam",
                    roam: true,
                    emphasis: {
                        label: { show: true, color: "#0f172a", fontSize: 11 },
                        itemStyle: { areaColor: "#38bdf8" },
                    },
                    itemStyle: {
                        borderColor: "#94a3b8",
                        borderWidth: 0.8,
                    },
                    data: mapSeriesData,
                },
            ],
        }, true);

        chart.off("click");
        chart.on("click", (params) => {
            if (!params || !params.name) return;
            const clickedProvince = String(params.name);
            state.province = state.province === clickedProvince ? "" : clickedProvince;
            void refreshFilteredData();
        });
    }

    function renderSecurityMonitor(data) {
        const s = data.summary || {};
        if (dom.secChecksum) dom.secChecksum.textContent = String(s.payment_checksum_fail || 0);
        if (dom.secLogin) dom.secLogin.textContent = String(s.login_anomalies || 0);
        if (dom.secCancel) dom.secCancel.textContent = String(s.suspicious_cancels || 0);
        if (dom.secSpam) dom.secSpam.textContent = String(s.spam_and_invalid_referrals || 0);
        if (dom.secFailureRate) {
            dom.secFailureRate.textContent = `Tỷ lệ lỗi thanh toán: ${Number(s.payment_failure_rate || 0).toFixed(1)}% • Tổng cảnh báo: ${s.total_alerts || 0}`;
        }

        const secChart = getChart("chart-security-trend");
        if (secChart) {
            const trend = data.daily_trend || [];
            secChart.setOption({
                tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
                grid: { left: 36, right: 16, top: 18, bottom: 28 },
                xAxis: {
                    type: "category",
                    data: trend.length ? trend.map((d) => d.date) : ["Chưa có sự kiện"],
                    axisLabel: { fontSize: 10, color: "#64748b" },
                },
                yAxis: {
                    type: "value",
                    splitLine: { lineStyle: { color: "#f1f5f9" } },
                },
                series: [
                    {
                        name: "Số cảnh báo",
                        type: "bar",
                        barMaxWidth: 20,
                        itemStyle: { color: "#e11d48", borderRadius: [4, 4, 0, 0] },
                        data: trend.map((d) => d.count),
                    },
                ],
            }, true);
        }

        if (dom.secTopIps) {
            dom.secTopIps.replaceChildren();
            const ips = data.top_suspicious_ips || [];
            if (ips.length === 0) {
                const li = document.createElement("li");
                li.className = "px-3 py-3 text-xs text-slate-400 text-center";
                li.textContent = "Không có IP bất thường trong khoảng lọc.";
                dom.secTopIps.appendChild(li);
            } else {
                ips.forEach((item) => {
                    const li = document.createElement("li");
                    li.className = "px-3 py-2 flex items-center justify-between gap-2 text-xs";

                    const ipSpan = document.createElement("span");
                    ipSpan.className = "font-mono text-slate-800";
                    ipSpan.textContent = item.ip_address;

                    const cntBadge = document.createElement("span");
                    cntBadge.className = "px-2 py-0.5 rounded-full bg-rose-100 text-rose-700 font-semibold";
                    cntBadge.textContent = `${item.count} lần`;

                    li.appendChild(ipSpan);
                    li.appendChild(cntBadge);
                    dom.secTopIps.appendChild(li);
                });
            }
        }

        if (dom.secLogsTbody) {
            dom.secLogsTbody.replaceChildren();
            const logs = data.recent_logs || [];
            if (logs.length === 0) {
                const tr = document.createElement("tr");
                const td = document.createElement("td");
                td.colSpan = 5;
                td.className = "px-3 py-4 text-center text-slate-400";
                td.textContent = "Chưa ghi nhận nhật ký bảo mật nào trong khoảng thời gian này.";
                tr.appendChild(td);
                dom.secLogsTbody.appendChild(tr);
            } else {
                const sevClassMap = {
                    CRITICAL: "bg-rose-600 text-white",
                    HIGH: "bg-orange-100 text-orange-800",
                    MEDIUM: "bg-amber-100 text-amber-800",
                    LOW: "bg-slate-100 text-slate-700",
                };
                logs.forEach((log) => {
                    const tr = document.createElement("tr");
                    tr.className = "hover:bg-slate-50";

                    const tdTime = document.createElement("td");
                    tdTime.className = "px-3 py-2 text-slate-500 whitespace-nowrap";
                    tdTime.textContent = formatDateTime(log.created_at);

                    const tdSev = document.createElement("td");
                    tdSev.className = "px-3 py-2";
                    const sevBadge = document.createElement("span");
                    sevBadge.className = `px-2 py-0.5 rounded-full text-[11px] font-bold ${sevClassMap[log.severity] || "bg-slate-100 text-slate-700"}`;
                    sevBadge.textContent = log.severity;
                    tdSev.appendChild(sevBadge);

                    const tdCat = document.createElement("td");
                    tdCat.className = "px-3 py-2 font-semibold text-slate-800";
                    tdCat.textContent = log.event_category;

                    const tdIp = document.createElement("td");
                    tdIp.className = "px-3 py-2 font-mono text-slate-600";
                    tdIp.textContent = log.ip_address;

                    const tdDetails = document.createElement("td");
                    tdDetails.className = "px-3 py-2 text-slate-600 max-w-md truncate";
                    const detailStr = log.details ? JSON.stringify(log.details) : "";
                    tdDetails.textContent = detailStr;
                    tdDetails.title = detailStr;

                    tr.appendChild(tdTime);
                    tr.appendChild(tdSev);
                    tr.appendChild(tdCat);
                    tr.appendChild(tdIp);
                    tr.appendChild(tdDetails);
                    dom.secLogsTbody.appendChild(tr);
                });
            }
        }
    }

    function renderDrilldown(data) {
        const total = Number(data.total_matching || 0);
        if (dom.drilldownCount) {
            dom.drilldownCount.textContent = `${total.toLocaleString("vi-VN")} đơn khớp bộ lọc`;
        }
        dom.drilldownTbody.replaceChildren();

        const orders = data.orders || [];
        if (orders.length === 0) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 8;
            td.className = "px-3 py-6 text-center text-slate-400";
            td.textContent = "Không có đơn hàng nào khớp bộ lọc hiện tại.";
            tr.appendChild(td);
            dom.drilldownTbody.appendChild(tr);
            return;
        }

        const statusStyleMap = {
            DELIVERED: "bg-emerald-500/12 text-emerald-800",
            CONFIRMED: "bg-sky-500/12 text-sky-800",
            PROCESSING: "bg-cyan-500/12 text-cyan-800",
            SHIPPING: "bg-blue-500/12 text-blue-800",
            PENDING: "bg-amber-500/12 text-amber-800",
            CANCELLED: "bg-rose-500/12 text-rose-800",
        };

        orders.forEach((o) => {
            const tr = document.createElement("tr");
            tr.className = "hover:bg-slate-50/70";

            const tdCode = document.createElement("td");
            tdCode.className = "px-3.5 py-2.5 whitespace-nowrap";
            const link = document.createElement("a");
            link.href = `/don-hang/${encodeURIComponent(o.order_code)}`;
            link.className = "font-semibold font-mono text-slate-900 hover:text-sky-700";
            link.textContent = o.order_code;
            tdCode.appendChild(link);

            const tdCustomer = document.createElement("td");
            tdCustomer.className = "px-3 py-2.5";
            const nameDiv = document.createElement("div");
            nameDiv.className = "font-medium text-slate-900";
            nameDiv.textContent = o.receiver_name;
            const dateDiv = document.createElement("div");
            dateDiv.className = "text-[11px] text-slate-400";
            dateDiv.textContent = formatDateTime(o.created_at);
            tdCustomer.appendChild(nameDiv);
            tdCustomer.appendChild(dateDiv);

            const tdProvince = document.createElement("td");
            tdProvince.className = "px-3 py-2.5 text-slate-700 whitespace-nowrap";
            tdProvince.textContent = o.shipping_province;

            const tdSource = document.createElement("td");
            tdSource.className = "px-3 py-2.5 whitespace-nowrap";
            const srcBadge = document.createElement("span");
            srcBadge.className = o.order_source === "LIVE"
                ? "px-2 py-0.5 rounded-full text-[11px] font-bold bg-rose-100 text-rose-700"
                : "px-2 py-0.5 rounded-full text-[11px] font-bold bg-slate-100 text-slate-700";
            srcBadge.textContent = o.order_source;
            tdSource.appendChild(srcBadge);

            const tdUtm = document.createElement("td");
            tdUtm.className = "px-3 py-2.5 text-slate-600 whitespace-nowrap";
            tdUtm.textContent = o.utm_source || "direct";

            const tdStatus = document.createElement("td");
            tdStatus.className = "px-3 py-2.5 whitespace-nowrap";
            const stBadge = document.createElement("span");
            stBadge.className = `px-2 py-0.5 rounded-full text-[11px] font-semibold ${statusStyleMap[o.status] || "bg-slate-100 text-slate-700"}`;
            stBadge.textContent = o.status;
            tdStatus.appendChild(stBadge);

            const tdTotal = document.createElement("td");
            tdTotal.className = "px-3 py-2.5 text-right font-bold text-slate-900 whitespace-nowrap";
            tdTotal.textContent = formatVnd(o.total_amount);

            const tdItems = document.createElement("td");
            tdItems.className = "px-3 py-2.5 text-slate-600 max-w-xs truncate";
            tdItems.textContent = o.items_summary || "—";
            tdItems.title = o.items_summary || "";

            tr.appendChild(tdCode);
            tr.appendChild(tdCustomer);
            tr.appendChild(tdProvince);
            tr.appendChild(tdSource);
            tr.appendChild(tdUtm);
            tr.appendChild(tdStatus);
            tr.appendChild(tdTotal);
            tr.appendChild(tdItems);
            dom.drilldownTbody.appendChild(tr);
        });
    }

    async function loadLiveTimeline(sessionId = state.sessionId) {
        const q = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
        const data = await fetchJson(`/api/dashboard/live-timeline${q}`);
        renderLiveTimeline(data);
    }

    async function loadSecurityMonitor() {
        const qs = buildQueryParams({
            includeCategory: false,
            includeUtm: false,
            includeOrderSource: false,
            includeProvince: false,
        });
        const data = await fetchJson(`/api/dashboard/security-monitor${qs ? `?${qs}` : ""}`);
        renderSecurityMonitor(data);
    }

    async function refreshFilteredData() {
        hideAlert();
        renderCrossFilterBadges();

        const fullQs = buildQueryParams();
        const funnelQs = buildQueryParams({
            includeCategory: false,
            includeOrderSource: false,
            includeProvince: false,
        });
        const drillQs = buildQueryParams({ extra: { limit: 30 } });

        try {
            const [overview, funnel, liveConv, trafficGeo, drilldown] = await Promise.all([
                fetchJson(`/api/dashboard/overview${fullQs ? `?${fullQs}` : ""}`),
                fetchJson(`/api/dashboard/funnel${funnelQs ? `?${funnelQs}` : ""}`),
                fetchJson(`/api/dashboard/live-conversion${fullQs ? `?${fullQs}` : ""}`),
                fetchJson(`/api/dashboard/traffic-geo${fullQs ? `?${fullQs}` : ""}`),
                fetchJson(`/api/dashboard/drilldown${drillQs ? `?${drillQs}` : ""}`),
            ]);

            renderOverview(overview);
            renderFunnel(funnel);
            renderLiveConversion(liveConv);
            renderUtmChart(trafficGeo.utm_channels || []);
            await renderGeoMap(trafficGeo.provinces || []);
            renderDrilldown(drilldown);
        } catch (err) {
            showAlert(`Không thể tải dữ liệu BI Dashboard: ${err.message}`, true);
        }
    }

    async function refreshAllDashboard() {
        await Promise.all([
            refreshFilteredData(),
            loadLiveTimeline(state.sessionId).catch((err) =>
                showAlert(`Lỗi tải timeline Livestream: ${err.message}`, true)
            ),
            loadSecurityMonitor().catch((err) =>
                showAlert(`Lỗi tải dữ liệu bảo mật: ${err.message}`, true)
            ),
        ]);
    }

    function bindEvents() {
        if (dom.filterRange) {
            dom.filterRange.addEventListener("change", () => {
                state.range = dom.filterRange.value;
                applyPresetDates(state.range);
                void refreshAllDashboard();
            });
        }

        const handleDateInput = () => {
            state.dateFrom = dom.filterDateFrom ? dom.filterDateFrom.value : "";
            state.dateTo = dom.filterDateTo ? dom.filterDateTo.value : "";
            void refreshAllDashboard();
        };
        if (dom.filterDateFrom) dom.filterDateFrom.addEventListener("change", handleDateInput);
        if (dom.filterDateTo) dom.filterDateTo.addEventListener("change", handleDateInput);

        if (dom.filterCategory) {
            dom.filterCategory.addEventListener("change", () => {
                state.category = dom.filterCategory.value;
                void refreshFilteredData();
            });
        }

        if (dom.filterUtm) {
            dom.filterUtm.addEventListener("change", () => {
                state.utmSource = dom.filterUtm.value;
                void refreshFilteredData();
            });
        }

        if (dom.filterOrderSource) {
            dom.filterOrderSource.addEventListener("change", () => {
                state.orderSource = dom.filterOrderSource.value || "ALL";
                void refreshFilteredData();
            });
        }

        if (dom.btnReset) {
            dom.btnReset.addEventListener("click", () => {
                state.range = "180d";
                state.category = "";
                state.utmSource = "";
                state.orderSource = "ALL";
                state.province = "";
                if (dom.filterRange) dom.filterRange.value = "180d";
                if (dom.filterCategory) dom.filterCategory.value = "";
                if (dom.filterUtm) dom.filterUtm.value = "";
                if (dom.filterOrderSource) dom.filterOrderSource.value = "ALL";
                applyPresetDates("180d");
                void refreshAllDashboard();
            });
        }

        if (dom.btnRefresh) {
            dom.btnRefresh.addEventListener("click", () => {
                void refreshAllDashboard();
            });
        }

        if (dom.liveSessionSelect) {
            dom.liveSessionSelect.addEventListener("change", () => {
                const val = dom.liveSessionSelect.value;
                state.sessionId = val ? Number(val) : null;
                void loadLiveTimeline(state.sessionId).catch((err) =>
                    showAlert(`Lỗi chuyển phiên Live: ${err.message}`, true)
                );
            });
        }

        window.addEventListener("resize", () => {
            Object.values(state.charts).forEach((chart) => {
                if (chart && typeof chart.resize === "function") {
                    chart.resize();
                }
            });
        });

        window.addEventListener("pagehide", closeTimelineSocket);
        window.addEventListener("beforeunload", closeTimelineSocket);
    }

    document.addEventListener("DOMContentLoaded", () => {
        applyPresetDates(state.range);
        bindEvents();
        void refreshAllDashboard();
    });
})();
