
document.addEventListener("DOMContentLoaded", () => {

    "use strict";

    // ========================================================
    // ELEMENTS
    // ========================================================

    const layout = document.getElementById("admin-layout");

    const message = document.getElementById("visitor-message");

    const refreshButton = document.getElementById(
        "visitor-refresh-button"
    );

    const dateFilter = document.getElementById(
        "visitor-date-filter"
    );

    const startDateInput = document.getElementById(
        "visitor-start-date"
    );

    const endDateInput = document.getElementById(
        "visitor-end-date"
    );

    const resetButton = document.getElementById(
        "visitor-reset-button"
    );

    const pageTableBody = document.getElementById(
        "most-visited-pages-body"
    );

    const pagesEmpty = document.getElementById(
        "visitor-pages-empty"
    );

    const chartContainer = document.getElementById(
        "visitor-daily-chart"
    );

    const sidebar = document.getElementById("admin-sidebar");

    const overlay = document.getElementById(
        "admin-sidebar-overlay"
    );

    const menuButton = document.getElementById(
        "admin-menu-button"
    );

    const closeButton = document.getElementById(
        "admin-sidebar-close"
    );

    let adminAuthenticated = false;


    // ========================================================
    // GENERAL HELPERS
    // ========================================================

    function escapeHTML(value) {

        return String(value ?? "").replace(
            /[&<>"']/g,
            character => ({
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#039;"
            })[character]
        );
    }


    function formatNumber(value) {

        return Number(value || 0).toLocaleString("en-NG");
    }


    function formatDate(dateString) {

        const date = new Date(`${dateString}T00:00:00`);

        if (Number.isNaN(date.getTime())) {
            return dateString;
        }

        return date.toLocaleDateString("en-NG", {
            day: "numeric",
            month: "short",
            year: "numeric"
        });
    }


    function getLocalDateString(date) {

        const year = date.getFullYear();

        const month = String(
            date.getMonth() + 1
        ).padStart(2, "0");

        const day = String(
            date.getDate()
        ).padStart(2, "0");

        return `${year}-${month}-${day}`;
    }


    function getDefaultDateRange() {

        const end = new Date();

        const start = new Date(end);

        start.setDate(start.getDate() - 29);

        return {
            start: getLocalDateString(start),
            end: getLocalDateString(end)
        };
    }


    function showMessage(text, type = "info") {

        message.textContent = text;

        message.dataset.type = type;

        message.style.display = "block";
    }


    function hideMessage() {

        message.style.display = "none";
    }


    async function fetchJSON(url) {

        const response = await fetch(url, {
            method: "GET",
            credentials: "same-origin",
            headers: {
                "Accept": "application/json"
            }
        });

        if (response.status === 401 ||
            response.status === 403) {

            window.location.replace("admin_login.html");

            throw new Error("Administrator session expired.");
        }

        const result = await response.json();

        if (!response.ok || result.status !== "success") {

            throw new Error(
                result.message || "Unable to retrieve analytics."
            );
        }

        return result.data;
    }


    // ========================================================
    // ADMIN SESSION
    // ========================================================

    async function verifyAdminSession() {

        try {

            const response = await fetch(
                "/api/admin/session",
                {
                    method: "GET",
                    credentials: "same-origin",
                    headers: {
                        "Accept": "application/json"
                    }
                }
            );

            if (response.status === 401 ||
                response.status === 403) {

                window.location.replace("admin_login.html");

                return false;
            }

            const result = await response.json();

            if (!response.ok ||
                result.status !== "success" ||
                !result.authenticated ||
                result.data?.role !== "admin") {

                window.location.replace("admin_login.html");

                return false;
            }

            const adminName =
                result.data.full_name || "Administrator";

            const initial =
                adminName.trim().charAt(0).toUpperCase() || "A";

            document.getElementById(
                "sidebar-admin-name"
            ).textContent = adminName;

            document.getElementById(
                "header-admin-name"
            ).textContent = adminName;

            document.getElementById(
                "sidebar-admin-avatar"
            ).textContent = initial;

            document.getElementById(
                "header-admin-avatar"
            ).textContent = initial;

            adminAuthenticated = true;

            return true;

        } catch (error) {

            if (error.message !== "Administrator session expired.") {

                showMessage(
                    "Unable to verify administrator session.",
                    "error"
                );
            }

            return false;
        }
    }


    // ========================================================
    // SUMMARY CARDS
    // ========================================================

    async function loadVisitorOverview() {

        const data = await fetchJSON(
            "/api/admin/visitors/overview"
        );

        document.getElementById(
            "visitor-total-views"
        ).textContent = formatNumber(
            data.total_page_views
        );

        document.getElementById(
            "visitor-today-views"
        ).textContent = formatNumber(
            data.today_page_views
        );

        document.getElementById(
            "visitor-week-views"
        ).textContent = formatNumber(
            data.this_week_page_views
        );

        document.getElementById(
            "visitor-month-views"
        ).textContent = formatNumber(
            data.this_month_page_views
        );

        renderMostVisitedPages(data);
    }


    // ========================================================
    // MOST VISITED PAGES
    // ========================================================

    function renderMostVisitedPages(data) {

        const pages = data.most_visited_pages || [];

        const totalViews = Number(
            data.total_page_views || 0
        );

        pageTableBody.innerHTML = "";

        if (pages.length === 0) {

            pageTableBody.innerHTML = `
                <tr>
                    <td colspan="4" class="admin-empty-cell">
                        No page views have been recorded yet.
                    </td>
                </tr>
            `;

            pagesEmpty.hidden = true;

            return;
        }

        pagesEmpty.hidden = true;

        pages.forEach((page, index) => {

            const views = Number(page.total_views || 0);

            const percentage = totalViews > 0
                ? (views / totalViews) * 100
                : 0;

            const row = document.createElement("tr");

            row.innerHTML = `
                <td>${index + 1}</td>

                <td>
                    <span class="visitor-page-path">
                        ${escapeHTML(page.page_path)}
                    </span>
                </td>

                <td>${formatNumber(views)}</td>

                <td>
                    <div class="visitor-share-cell">
                        <span>${percentage.toFixed(1)}%</span>

                        <div class="visitor-share-track">
                            <div class="visitor-share-fill"
                                 style="width: ${percentage.toFixed(2)}%">
                            </div>
                        </div>
                    </div>
                </td>
            `;

            pageTableBody.appendChild(row);
        });
    }


    // ========================================================
    // DAILY TRENDS
    // ========================================================

    async function loadDailyTrends(startDate, endDate) {

        const params = new URLSearchParams({
            start_date: startDate,
            end_date: endDate
        });

        const data = await fetchJSON(
            `/api/admin/visitors/trends?${params.toString()}`
        );

        renderDailyChart(data);
    }


    function renderDailyChart(data) {

        const trends = data.daily_trends || [];

        const total = trends.reduce(
            (sum, item) => sum + Number(item.total_views || 0),
            0
        );

        document.getElementById(
            "visitor-period-total"
        ).textContent = formatNumber(total);

        document.getElementById(
            "visitor-period-label"
        ).textContent =
            `${formatDate(data.start_date)} – ${formatDate(data.end_date)}`;

        if (trends.length === 0) {

            chartContainer.innerHTML = `
                <p class="admin-empty-state">
                    No daily page-view data is available.
                </p>
            `;

            return;
        }

        const maximum = Math.max(
            ...trends.map(item => Number(item.total_views || 0)),
            1
        );

        chartContainer.innerHTML = "";

        const chart = document.createElement("div");

        chart.className = "visitor-bar-chart";

        trends.forEach(item => {

            const views = Number(item.total_views || 0);

            const height = views > 0
                ? Math.max((views / maximum) * 100, 3)
                : 0;

            const date = new Date(
                `${item.date}T00:00:00`
            );

            const label = date.toLocaleDateString("en-NG", {
                day: "numeric",
                month: "short"
            });

            const column = document.createElement("div");

            column.className = "visitor-chart-column";

            column.innerHTML = `
                <div class="visitor-chart-value">
                    ${formatNumber(views)}
                </div>

                <div class="visitor-chart-bar-area">
                    <div class="visitor-chart-bar"
                         style="height: ${height}%"
                         title="${escapeHTML(item.date)}: ${formatNumber(views)} views">
                    </div>
                </div>

                <span class="visitor-chart-date">
                    ${escapeHTML(label)}
                </span>
            `;

            chart.appendChild(column);
        });

        chartContainer.appendChild(chart);
    }


    // ========================================================
    // DATE FILTER
    // ========================================================

    function setDefaultDateRange() {

        const range = getDefaultDateRange();

        startDateInput.value = range.start;
        endDateInput.value = range.end;

        endDateInput.max = range.end;
    }


    async function applyDateFilter(event) {

        if (event) {
            event.preventDefault();
        }

        const startDate = startDateInput.value;
        const endDate = endDateInput.value;

        if (!startDate || !endDate) {

            showMessage(
                "Please select both start and end dates.",
                "error"
            );

            return;
        }

        if (startDate > endDate) {

            showMessage(
                "The start date cannot be later than the end date.",
                "error"
            );

            return;
        }

        const start = new Date(`${startDate}T00:00:00`);
        const end = new Date(`${endDate}T00:00:00`);

        const difference = Math.round(
            (end - start) / (1000 * 60 * 60 * 24)
        );

        if (difference > 365) {

            showMessage(
                "Please select a date range of no more than 366 days.",
                "error"
            );

            return;
        }

        try {

            hideMessage();

            await loadDailyTrends(startDate, endDate);

        } catch (error) {

            showMessage(
                error.message || "Unable to load daily trends.",
                "error"
            );
        }
    }


    // ========================================================
    // LOAD ALL ANALYTICS
    // ========================================================

    async function loadAllAnalytics() {

        if (!adminAuthenticated) {
            return;
        }

        try {

            showMessage("Loading visitor analytics...");

            await loadVisitorOverview();

            await applyDateFilter();

            hideMessage();

        } catch (error) {

            showMessage(
                error.message || "Unable to load visitor analytics.",
                "error"
            );
        }
    }


    // ========================================================
    // SIDEBAR
    // ========================================================

    function openSidebar() {

        if (!layout || !sidebar) {
            return;
        }

        layout.classList.add("sidebar-open");
    }


    function closeSidebar() {

        if (!layout) {
            return;
        }

        layout.classList.remove("sidebar-open");
    }


    menuButton?.addEventListener("click", openSidebar);

    closeButton?.addEventListener("click", closeSidebar);

    overlay?.addEventListener("click", closeSidebar);

    document.querySelectorAll(".admin-nav-link").forEach(link => {

        link.addEventListener("click", closeSidebar);
    });


    // ========================================================
    // LOGOUT
    // ========================================================

    document.getElementById(
        "admin-logout-button"
    )?.addEventListener("click", async () => {

        const confirmed = window.confirm(
            "Are you sure you want to log out?"
        );

        if (!confirmed) {
            return;
        }

        try {

            const response = await fetch(
                "/api/admin/logout",
                {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {
                        "Accept": "application/json"
                    }
                }
            );

            const result = await response.json();

            if (!response.ok ||
                result.status !== "success") {

                throw new Error(
                    result.message || "Logout failed."
                );
            }

            window.location.replace("admin_login.html");

        } catch (error) {

            window.alert(
                error.message || "Unable to log out."
            );
        }
    });


    // ========================================================
    // EVENT LISTENERS
    // ========================================================

    dateFilter.addEventListener(
        "submit",
        applyDateFilter
    );

    resetButton.addEventListener("click", async () => {

        setDefaultDateRange();

        await applyDateFilter();
    });

    refreshButton.addEventListener("click", loadAllAnalytics);


    // ========================================================
    // INITIALIZATION
    // ========================================================

    document.getElementById(
        "admin-current-year"
    ).textContent = new Date().getFullYear();

    setDefaultDateRange();

    layout.style.visibility = "hidden";

    verifyAdminSession().then(async authenticated => {

        if (!authenticated) {
            return;
        }

        layout.style.visibility = "visible";

        await loadAllAnalytics();
    });

});
