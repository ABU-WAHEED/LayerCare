/* ============================================================
   ADMIN FLOCK STATISTICS
============================================================ */

document.addEventListener("DOMContentLoaded", () => {
    "use strict";

    const API_BASE = "/api/admin";

    const layout = document.getElementById("admin-layout");
    const refreshButton = document.getElementById("refresh-flocks-button");
    const logoutButton = document.getElementById("admin-logout-button");

    const messageBox = document.getElementById("flock-message");

    const purposeLoading = document.getElementById("flock-purpose-loading");
    const purposeList = document.getElementById("flock-purpose-list");
    const purposeEmpty = document.getElementById("flock-purpose-empty");

    const trendLoading = document.getElementById("flock-trend-loading");
    const trendEmpty = document.getElementById("flock-trend-empty");
    const trendContainer = document.getElementById("flock-chart-container");
    const trendChart = document.getElementById("flock-bar-chart");

    const startDateInput = document.getElementById("flock-start-date");
    const endDateInput = document.getElementById("flock-end-date");

    const applyFilterButton = document.getElementById("apply-flock-filter");
    const resetFilterButton = document.getElementById("reset-flock-filter");

    let trendRequestController = null;

    document.getElementById("admin-current-year").textContent =
        new Date().getFullYear();

    /* ========================================================
       GENERAL HELPERS
    ======================================================== */

    function formatNumber(value, maximumFractionDigits = 0) {
        const number = Number(value);

        if (!Number.isFinite(number)) {
            return "—";
        }

        return number.toLocaleString("en-NG", {
            minimumFractionDigits: 0,
            maximumFractionDigits
        });
    }

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, character => {
            const entities = {
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#039;"
            };

            return entities[character];
        });
    }

    function showMessage(message, isError = false) {
        messageBox.textContent = message;
        messageBox.classList.toggle("error", isError);
        messageBox.hidden = false;
    }

    function hideMessage() {
        messageBox.hidden = true;
        messageBox.textContent = "";
        messageBox.classList.remove("error");
    }

    function getResponseData(response) {
        return response?.data ?? {};
    }

    function formatDisplayDate(dateString) {
        if (!dateString) {
            return "—";
        }

        const parts = dateString.split("-").map(Number);

        if (parts.length !== 3 || parts.some(part => !Number.isFinite(part))) {
            return dateString;
        }

        const [year, month, day] = parts;
        const date = new Date(year, month - 1, day);

        return date.toLocaleDateString("en-GB", {
            day: "2-digit",
            month: "short",
            year: "numeric"
        });
    }

    /* ========================================================
       ADMIN SESSION
    ======================================================== */

    async function validateAdminSession() {
        try {
            const response = await fetch(`${API_BASE}/session`, {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            });

            if (response.status === 401 || response.status === 403) {
                window.location.replace("admin_login.html");
                return false;
            }

            if (!response.ok) {
                throw new Error("Unable to verify administrator session.");
            }

            const result = await response.json();

            if (result.status !== "success") {
                window.location.replace("admin_login.html");
                return false;
            }

            const data = getResponseData(result);

            const admin =
                data.admin ??
                data.user ??
                data.admin_user ??
                data;

            if (admin.role && admin.role.toLowerCase() !== "admin") {
                window.location.replace("admin_login.html");
                return false;
            }

            const adminName =
                admin.full_name ||
                admin.name ||
                admin.username ||
                "Administrator";

            const initials = adminName
                .trim()
                .split(/\s+/)
                .slice(0, 2)
                .map(part => part.charAt(0).toUpperCase())
                .join("") || "A";

            document.getElementById("sidebar-admin-name").textContent =
                adminName;

            document.getElementById("header-admin-name").textContent =
                adminName;

            document.getElementById("sidebar-admin-avatar").textContent =
                initials;

            document.getElementById("header-admin-avatar").textContent =
                initials;

            layout.style.visibility = "visible";

            return true;

        } catch (error) {
            console.error("Admin session error:", error);

            showMessage(
                "Your administrator session could not be verified. Please log in again.",
                true
            );

            window.location.replace("admin_login.html");
            return false;
        }
    }

    /* ========================================================
       API REQUEST HELPER
    ======================================================== */

    async function fetchAdminData(endpoint, signal = undefined) {
        const response = await fetch(`${API_BASE}${endpoint}`, {
            method: "GET",
            credentials: "same-origin",
            signal,
            headers: {
                "Accept": "application/json"
            }
        });

        if (response.status === 401 || response.status === 403) {
            window.location.replace("admin_login.html");
            throw new Error("Administrator authorization is required.");
        }

        let result;

        try {
            result = await response.json();
        } catch {
            throw new Error("The server returned an invalid response.");
        }

        if (!response.ok || result.status !== "success") {
            throw new Error(
                result.message || "Unable to retrieve flock statistics."
            );
        }

        return getResponseData(result);
    }

    /* ========================================================
       FLOCK OVERVIEW
    ======================================================== */

    async function loadFlockOverview() {
        try {
            const data = await fetchAdminData("/flocks/overview");

            document.getElementById("total-flocks").textContent =
                formatNumber(data.total_flocks);

            document.getElementById("active-flocks").textContent =
                formatNumber(data.active_flocks);

            document.getElementById("inactive-flocks").textContent =
                formatNumber(data.inactive_flocks);

            document.getElementById("total-birds").textContent =
                formatNumber(data.total_birds);

        } catch (error) {
            console.error("Flock overview error:", error);
            throw new Error(`Flock overview: ${error.message}`);
        }
    }

    /* ========================================================
       PRODUCTION PURPOSE DISTRIBUTION
    ======================================================== */

    async function loadPurposeDistribution() {
        purposeLoading.hidden = false;
        purposeList.hidden = true;
        purposeEmpty.hidden = true;

        try {
            const data = await fetchAdminData(
                "/flocks/purpose-distribution"
            );

            const purposes = Array.isArray(data.purposes)
                ? data.purposes
                : [];

            purposeLoading.hidden = true;

            if (purposes.length === 0) {
                purposeEmpty.hidden = false;
                return;
            }

            purposeList.innerHTML = purposes.map(item => {
                const percentage = Math.min(
                    100,
                    Math.max(0, Number(item.percentage) || 0)
                );

                const name = escapeHTML(
                    item.purpose_name || item.purpose || "Unspecified"
                );

                return `
                    <div class="flock-purpose-item">

                        <div class="flock-purpose-heading">
                            <strong>${name}</strong>

                            <span>
                                ${formatNumber(item.flock_count)}
                                ${Number(item.flock_count) === 1 ? "flock" : "flocks"}
                                (${formatNumber(percentage, 1)}%)
                            </span>
                        </div>

                        <div class="flock-purpose-track">
                            <div
                                class="flock-purpose-fill"
                                style="width: ${percentage}%">
                            </div>
                        </div>

                    </div>
                `;
            }).join("");

            purposeList.hidden = false;

        } catch (error) {
            purposeLoading.hidden = true;
            purposeEmpty.hidden = false;
            purposeEmpty.textContent =
                "Unable to load production-purpose distribution.";

            console.error("Purpose distribution error:", error);
            throw new Error(`Production distribution: ${error.message}`);
        }
    }

    /* ========================================================
       FLOCK SIZE STATISTICS
    ======================================================== */

    async function loadFlockSizeStatistics() {
        try {
            const data = await fetchAdminData(
                "/flocks/size-statistics"
            );

            document.getElementById("average-flock-size").textContent =
                formatNumber(data.average_flock_size, 2);

            document.getElementById("largest-flock").textContent =
                formatNumber(data.largest_flock);

            document.getElementById("smallest-flock").textContent =
                formatNumber(data.smallest_flock);

        } catch (error) {
            console.error("Flock size statistics error:", error);
            throw new Error(`Flock size statistics: ${error.message}`);
        }
    }

    /* ========================================================
       REGISTRATION TREND CHART
    ======================================================== */

    function renderTrendChart(trends) {
        trendChart.innerHTML = "";

        if (!Array.isArray(trends) || trends.length === 0) {
            trendContainer.hidden = true;
            trendEmpty.hidden = false;
            return;
        }

        const maximum = Math.max(
            1,
            ...trends.map(item => Number(item.flock_count) || 0)
        );

        trendChart.innerHTML = trends.map(item => {
            const count = Number(item.flock_count) || 0;
            const height = count > 0
                ? Math.max(3, (count / maximum) * 100)
                : 0;

            const dateLabel = formatDisplayDate(item.date);

            return `
                <div class="flock-chart-column"
                     title="${escapeHTML(dateLabel)}: ${formatNumber(count)} registrations">

                    <span class="flock-chart-value">
                        ${count > 0 ? formatNumber(count) : ""}
                    </span>

                    <div class="flock-chart-bar-area">
                        <div class="flock-chart-bar"
                             style="height: ${height}%">
                        </div>
                    </div>

                    <span class="flock-chart-date">
                        ${escapeHTML(dateLabel)}
                    </span>

                </div>
            `;
        }).join("");

        trendContainer.hidden = false;
        trendEmpty.hidden = true;
    }

    async function loadRegistrationTrends(startDate = "", endDate = "") {
        if (trendRequestController) {
            trendRequestController.abort();
        }

        trendRequestController = new AbortController();

        trendLoading.hidden = false;
        trendContainer.hidden = true;
        trendEmpty.hidden = true;

        try {
            const params = new URLSearchParams();

            if (startDate) {
                params.set("start_date", startDate);
            }

            if (endDate) {
                params.set("end_date", endDate);
            }

            const queryString = params.toString();

            const endpoint = queryString
                ? `/flocks/trends?${queryString}`
                : "/flocks/trends";

            const data = await fetchAdminData(
                endpoint,
                trendRequestController.signal
            );

            trendLoading.hidden = true;

            const trends = Array.isArray(data.daily_trends)
                ? data.daily_trends
                : [];

            document.getElementById("flock-total-registrations").textContent =
                formatNumber(data.total_registrations);

            document.getElementById("flock-selected-period").textContent =
                `${formatDisplayDate(data.start_date)} – ${formatDisplayDate(data.end_date)}`;

            document.getElementById("flock-trend-range").textContent =
                `Registration activity from ${formatDisplayDate(data.start_date)} to ${formatDisplayDate(data.end_date)}.`;

            renderTrendChart(trends);

        } catch (error) {
            if (error.name === "AbortError") {
                return;
            }

            trendLoading.hidden = true;
            trendContainer.hidden = true;
            trendEmpty.hidden = false;
            trendEmpty.textContent =
                "Unable to load flock registration trends.";

            console.error("Flock registration trends error:", error);
            throw new Error(`Registration trends: ${error.message}`);
        }
    }

    /* ========================================================
       LOAD ALL FLOCK STATISTICS
    ======================================================== */

    async function loadAllFlockStatistics() {
        hideMessage();

        refreshButton.disabled = true;
        refreshButton.textContent = "Loading...";

        const results = await Promise.allSettled([
            loadFlockOverview(),
            loadPurposeDistribution(),
            loadFlockSizeStatistics(),
            loadRegistrationTrends(
                startDateInput.value,
                endDateInput.value
            )
        ]);

        const errors = results
            .filter(result => result.status === "rejected")
            .map(result => result.reason.message);

        if (errors.length > 0) {
            showMessage(
                `Some flock statistics could not be loaded. ${errors.join(" ")}`,
                true
            );
        }

        refreshButton.disabled = false;
        refreshButton.textContent = "↻ Refresh data";
    }

    /* ========================================================
       DATE FILTERS
    ======================================================== */

    function applyDateFilter() {
        const startDate = startDateInput.value;
        const endDate = endDateInput.value;

        if (!startDate || !endDate) {
            showMessage(
                "Please select both a start date and an end date.",
                true
            );
            return;
        }

        if (startDate > endDate) {
            showMessage(
                "The start date cannot be later than the end date.",
                true
            );
            return;
        }

        hideMessage();
        loadRegistrationTrends(startDate, endDate).catch(error => {
            showMessage(error.message, true);
        });
    }

    function resetDateFilter() {
        startDateInput.value = "";
        endDateInput.value = "";

        hideMessage();

        loadRegistrationTrends().catch(error => {
            showMessage(error.message, true);
        });
    }

    /* ========================================================
       SIDEBAR
    ======================================================== */

    const menuButton = document.getElementById("admin-menu-button");
    const closeButton = document.getElementById("admin-sidebar-close");
    const overlay = document.getElementById("admin-sidebar-overlay");

    function closeSidebar() {
        layout.classList.remove("sidebar-open");
    }

    menuButton.addEventListener("click", () => {
        layout.classList.add("sidebar-open");
    });

    closeButton.addEventListener("click", closeSidebar);
    overlay.addEventListener("click", closeSidebar);

    /* ========================================================
       LOGOUT
    ======================================================== */

    logoutButton.addEventListener("click", async () => {
        const confirmed = window.confirm(
            "Are you sure you want to log out?"
        );

        if (!confirmed) {
            return;
        }

        logoutButton.disabled = true;

        try {
            const response = await fetch(`${API_BASE}/logout`, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            });

            if (!response.ok) {
                throw new Error("Logout failed.");
            }

            window.location.replace("admin_login.html");

        } catch (error) {
            console.error("Admin logout error:", error);

            showMessage(
                "Unable to log out. Please try again.",
                true
            );

            logoutButton.disabled = false;
        }
    });

    /* ========================================================
       EVENT LISTENERS AND INITIALIZATION
    ======================================================== */

    refreshButton.addEventListener("click", loadAllFlockStatistics);

    applyFilterButton.addEventListener("click", applyDateFilter);

    resetFilterButton.addEventListener("click", resetDateFilter);

    async function initializePage() {
        layout.style.visibility = "hidden";

        const authorized = await validateAdminSession();

        if (!authorized) {
            return;
        }

        await loadAllFlockStatistics();
    }

    initializePage();
});