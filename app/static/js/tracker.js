/* Lightweight behavioral event and UTM attribution tracker for TechLive Store. */

(() => {
    const SESSION_COOKIE_NAME = "tl_session_id";
    const UTM_KEYS = ["utm_source", "utm_medium", "utm_campaign"];
    const COOKIE_DAYS = 7;

    function getCookie(name) {
        const prefix = name + "=";
        const parts = document.cookie ? document.cookie.split(";") : [];
        for (let i = 0; i < parts.length; i += 1) {
            const item = parts[i].trim();
            if (item.indexOf(prefix) === 0) {
                const raw = item.slice(prefix.length);
                try {
                    return decodeURIComponent(raw);
                } catch (_) {
                    return raw;
                }
            }
        }
        return null;
    }

    function setCookie(name, value, days) {
        const maxAge = days * 24 * 60 * 60;
        document.cookie = `${name}=${encodeURIComponent(value)}; max-age=${maxAge}; path=/; SameSite=Lax`;
    }

    function getOrCreateSessionId() {
        const existing = getCookie(SESSION_COOKIE_NAME);
        if (existing && existing.length >= 4 && existing.length <= 64) {
            return existing;
        }
        let generated = "";
        if (window.crypto && typeof window.crypto.randomUUID === "function") {
            generated = "tl_" + window.crypto.randomUUID().replace(/-/g, "").slice(0, 24);
        } else {
            generated = "tl_" + Math.random().toString(36).slice(2) + Date.now().toString(36);
        }
        generated = generated.slice(0, 64);
        setCookie(SESSION_COOKIE_NAME, generated, COOKIE_DAYS);
        return generated;
    }

    function persistUtmCookiesFromUrl() {
        const params = new URLSearchParams(window.location.search || "");
        UTM_KEYS.forEach((key) => {
            const value = params.get(key);
            if (value && value.trim()) {
                setCookie(key, value.trim().slice(0, 120), COOKIE_DAYS);
            }
        });
    }

    function detectDeviceType() {
        const ua = (navigator.userAgent || "").toLowerCase();
        if (/ipad|tablet|playbook|silk|(android(?!.*mobi))/i.test(ua)) {
            return "tablet";
        }
        if (/mobi|iphone|ipod|android|blackberry|iemobile|opera mini/i.test(ua)) {
            return "mobile";
        }
        return "desktop";
    }

    function techliveTrack(eventType, targetId = null) {
        if (!eventType) return Promise.resolve();
        const sessionId = getOrCreateSessionId();
        const payload = {
            session_id: sessionId,
            event_type: eventType,
            target_id:
                targetId !== null && targetId !== undefined && String(targetId).trim() !== ""
                    ? String(targetId).trim().slice(0, 80)
                    : null,
            utm_source: getCookie("utm_source") || null,
            utm_medium: getCookie("utm_medium") || null,
            utm_campaign: getCookie("utm_campaign") || null,
            device_type: detectDeviceType(),
        };

        return fetch("/api/marketing/events", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
            keepalive: true,
        }).catch(() => {});
    }

    persistUtmCookiesFromUrl();
    getOrCreateSessionId();
    window.techliveTrack = techliveTrack;

    function emitInitialPageEvents() {
        persistUtmCookiesFromUrl();
        techliveTrack("page_view", window.location.pathname || "/");

        const productEl = document.querySelector("[data-track-product-id]");
        if (productEl) {
            const productId = productEl.getAttribute("data-track-product-id");
            if (productId) {
                techliveTrack("product_view", productId);
            }
        }

        const liveRoot = document.getElementById("live-room-root");
        if (liveRoot) {
            const sessionId = liveRoot.getAttribute("data-session-id");
            techliveTrack("join_live", sessionId || null);
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", emitInitialPageEvents);
    } else {
        emitInitialPageEvents();
    }
})();
