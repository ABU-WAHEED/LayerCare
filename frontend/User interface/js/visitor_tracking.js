
/**
 * LayerCare Aggregate Page-View Tracking
 *
 * Records approved public page views only.
 * Does not collect visitor identities, IP addresses,
 * account information, or browser cookies.
 */

(() => {

    "use strict";

    // Prevent duplicate tracking on the same page.
    if (window.layerCarePageViewRecorded) {
        return;
    }

    // ========================================================
    // APPROVED PUBLIC PAGES
    // ========================================================

    const allowedPages = new Set([
        "/",
        "/index.html",
        "/pages/about.html",
        "/pages/assessment-result.html",
        "/pages/change-password.html",
        "/pages/dashboard.html",
        "/pages/disease-continuation.html",
        "/pages/disease-detection.html",
        "/pages/edit-profile.html",
        "/pages/farm-records.html",
        "/pages/flock-management.html",
        "/pages/login.html",
        "/pages/register.html",
        "/pages/reports.html",
        "/pages/settings.html",
        "/pages/vaccination.html",
        "/pages/view-profile.html"
    ]);

    // ========================================================
    // CURRENT PAGE
    // ========================================================

    const pagePath = window.location.pathname;

    // Never track administrator pages.
    if (
        pagePath.includes("/admin_") ||
        pagePath.startsWith("/admin/")
    ) {
        return;
    }

    // Only approved public pages are tracked.
    if (!allowedPages.has(pagePath)) {
        return;
    }

    // Mark this page as recorded to prevent duplicate calls.
    window.layerCarePageViewRecorded = true;

    // ========================================================
    // RECORD PAGE VIEW
    // ========================================================

    fetch("/api/visitors/page-view", {
        method: "POST",

        credentials: "omit",

        keepalive: true,

        headers: {
            "Content-Type": "application/json",
            "Accept": "application/json"
        },

        body: JSON.stringify({
            page_path: pagePath
        })

    }).catch(() => {
        // Analytics failure must never affect the website.
    });

})();
