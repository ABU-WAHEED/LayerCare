// LayerCare Authentication Helper
// ============================================================

const LOGIN_PAGE = "login.html";          // change if your login page has a different name
const AUTH_CHECK_URL = "/api/auth/me";

/**
 * Check if the current user is authenticated.
 * Returns the user object if logged in, otherwise null.
 */
async function checkAuth() {
    try {
        const response = await fetch(AUTH_CHECK_URL, {
            method: "GET",
            headers: { "Accept": "application/json" },
            credentials: "same-origin"   // important so the session cookie is sent
        });

        if (response.status === 401) {
            return null;   // not logged in or session expired
        }

        if (!response.ok) {
            console.error("Auth check failed:", response.status);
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
 * Call this on every protected page.
 * If the user is not logged in, redirect to login.
 */
async function protectPage() {
    const user = await checkAuth();

    if (!user) {
        // Save the current page so we can return after login (optional)
        sessionStorage.setItem("redirectAfterLogin", window.location.pathname);

        // Redirect to login
        window.location.href = LOGIN_PAGE;
        return null;
    }

    return user;
}

/**
 * Logout the user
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
        // Always redirect to login
        window.location.href = LOGIN_PAGE;
    }
}
