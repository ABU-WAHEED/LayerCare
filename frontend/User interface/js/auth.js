
// LayerCare Authentication Helper
// ============================================================

// ============================================================
// AUTOMATIC VISITOR TRACKING
// ============================================================

(function loadVisitorTracking() {

    "use strict";

    // Prevent duplicate script loading.
    if (window.layerCareTrackingScriptLoaded) {
        return;
    }

    window.layerCareTrackingScriptLoaded = true;

    // Find the currently loaded auth.js script.
    const scripts = document.querySelectorAll("script[src]");

    let authScript = null;

    for (const script of scripts) {

        if (
            script.src.endsWith("/js/auth.js") ||
            script.src.endsWith("/js/auth.js?") ||
            script.src.endsWith("/js/auth.js#")
        ) {
            authScript = script;
        }
    }

    if (!authScript) {
        window.layerCareTrackingScriptLoaded = false;
        return;
    }

    // Load visitor_tracking.js from the same directory.
    const trackingScript = document.createElement("script");

    trackingScript.src = new URL(
        "visitor_tracking.js",
        authScript.src
    ).href;

    trackingScript.async = true;

    trackingScript.onerror = () => {
        window.layerCareTrackingScriptLoaded = false;
        console.warn("LayerCare visitor tracking could not load.");
    };

    document.head.appendChild(trackingScript);

})();


// ============================================================
// AUTHENTICATION
// ============================================================

const LOGIN_PAGE = "login.html";
const AUTH_CHECK_URL = "/api/auth/me";


/**
 * Check if the current user is authenticated.
 * Returns the user object if logged in, otherwise null.
 */
async function checkAuth() {

    try {

        const response = await fetch(AUTH_CHECK_URL, {
            method: "GET",
            headers: {
                "Accept": "application/json"
            },
            credentials: "same-origin"
        });

        if (response.status === 401) {
            return null;
        }

        if (!response.ok) {

            console.error(
                "Auth check failed:",
                response.status
            );

            return null;
        }

        const result = await response.json();

        return result.data || null;

    } catch (error) {

        console.error("Auth check error:", error);

        return null;
    }
}


/**
 * Protect the current page.
 * Redirects unauthenticated users to login.
 */
async function protectPage() {

    const user = await checkAuth();

    if (!user) {

        sessionStorage.setItem(
            "redirectAfterLogin",
            window.location.pathname
        );

        window.location.href = LOGIN_PAGE;

        return null;
    }

    return user;
}


/**
 * Logout the user.
 */
async function logout() {

    try {

        await fetch("/api/auth/logout", {
            method: "POST",
            credentials: "same-origin"
        });

    } catch (error) {

        console.error("Logout error:", error);

    } finally {

        window.location.href = LOGIN_PAGE;
    }
}
