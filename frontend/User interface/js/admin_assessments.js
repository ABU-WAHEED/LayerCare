
document.addEventListener("DOMContentLoaded", () => {

    "use strict";

    // ========================================================
    // ELEMENTS
    // ========================================================

    const layout = document.getElementById("admin-layout");

    const menuButton = document.getElementById("admin-menu-button");
    const closeButton = document.getElementById("admin-sidebar-close");
    const overlay = document.getElementById("admin-sidebar-overlay");

    const logoutButton = document.getElementById("admin-logout-button");
    const refreshButton = document.getElementById(
        "refresh-assessments-button"
    );

    const errorElement = document.getElementById("assessment-error");

    const totalElement = document.getElementById("total-assessments");
    const completedElement = document.getElementById(
        "completed-assessments"
    );
    const inconclusiveElement = document.getElementById(
        "inconclusive-assessments"
    );
    const suspectedElement = document.getElementById(
        "suspected-assessments"
    );

    const distributionLoading = document.getElementById(
        "distribution-loading"
    );
    const distributionEmpty = document.getElementById(
        "distribution-empty"
    );
    const distributionList = document.getElementById(
        "distribution-list"
    );

    const startDateInput = document.getElementById(
        "assessment-start-date"
    );
    const endDateInput = document.getElementById(
        "assessment-end-date"
    );

    const applyFilterButton = document.getElementById(
        "apply-assessment-filter"
    );
    const resetFilterButton = document.getElementById(
        "reset-assessment-filter"
    );

    const trendRange = document.getElementById(
        "assessment-trend-range"
    );

    const trendsLoading = document.getElementById("trends-loading");
    const trendsError = document.getElementById("trends-error");
    const trendsErrorMessage = document.getElementById(
        "trends-error-message"
    );

    const trendsChartContainer = document.getElementById(
        "trends-chart-container"
    );
    const chartElement = document.getElementById(
        "assessment-bar-chart"
    );

    const trendTotalElement = document.getElementById(
        "trend-total-assessments"
    );
    const trendSuspectedElement = document.getElementById(
        "trend-suspected-assessments"
    );
    const trendInconclusiveElement = document.getElementById(
        "trend-inconclusive-assessments"
    );

    let adminAuthenticated = false;
    let trendRequest = null;


    // ========================================================
    // GENERAL HELPERS
    // ========================================================

    function formatNumber(value) {

        return (Number(value) || 0).toLocaleString("en-NG");
    }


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


    function formatDate(value) {

        if (!value) {
            return "Not available";
        }

        const parts = String(value).split("-");

        if (parts.length !== 3) {
            return "Not available";
        }

        const date = new Date(
            Number(parts[0]),
            Number(parts[1]) - 1,
            Number(parts[2])
        );

        if (Number.isNaN(date.getTime())) {
            return "Not available";
        }

        return date.toLocaleDateString("en-GB", {
            day: "2-digit",
            month: "short",
            year: "numeric"
        });
    }


    function showPageError(message) {

        errorElement.textContent = message;
        errorElement.hidden = false;
    }


    function hidePageError() {

        errorElement.hidden = true;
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

            if (response.status === 401 || response.status === 403) {

                window.location.replace("admin_login.html");

                return false;
            }

            const result = await response.json();

            if (
                !response.ok ||
                result.status !== "success" ||
                !result.authenticated ||
                result.data?.role !== "admin"
            ) {

                window.location.replace("admin_login.html");

                return false;
            }

            const adminName =
                result.data.full_name || "Administrator";

            const initial =
                adminName.trim().charAt(0).toUpperCase() || "A";

            document.getElementById("sidebar-admin-name").textContent =
                adminName;

            document.getElementById("header-admin-name").textContent =
                adminName;

            document.getElementById("sidebar-admin-avatar").textContent =
                initial;

            document.getElementById("header-admin-avatar").textContent =
                initial;

            adminAuthenticated = true;

            return true;

        } catch (error) {

            console.error(
                "Administrator session verification failed:",
                error
            );

            window.location.replace("admin_login.html");

            return false;
        }
    }


    // ========================================================
    // AUTHENTICATED API REQUEST
    // ========================================================

    async function fetchAdminData(endpoint, signal = undefined) {

        const response = await fetch(
            endpoint,
            {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                },
                signal
            }
        );

        if (response.status === 401 || response.status === 403) {

            window.location.replace("admin_login.html");

            throw new Error("Administrator session expired.");
        }

        const result = await response.json();

        if (!response.ok || result.status !== "success") {

            throw new Error(
                result.message || "Unable to retrieve analytics data."
            );
        }

        return result.data;
    }


    // ========================================================
    // SUMMARY STATISTICS
    // ========================================================

    async function loadAssessmentOverview() {

        try {

            const data = await fetchAdminData(
                "/api/admin/assessments/overview"
            );

            totalElement.textContent =
                formatNumber(data.total_assessments);

            completedElement.textContent =
                formatNumber(data.completed_assessments);

            inconclusiveElement.textContent =
                formatNumber(data.inconclusive_assessments);

            suspectedElement.textContent =
                formatNumber(data.suspected_assessments);

            return true;

        } catch (error) {

            console.error(
                "Assessment overview loading failed:",
                error
            );

            showPageError(
                error.message ||
                "Unable to retrieve assessment overview."
            );

            return false;
        }
    }


    // ========================================================
    // DISEASE DISTRIBUTION
    // ========================================================

    function showDistributionEmpty() {

        distributionLoading.hidden = true;
        distributionList.hidden = true;
        distributionEmpty.hidden = false;
    }


    function renderDiseaseDistribution(data) {

        const diseases = data.diseases;

        distributionLoading.hidden = true;

        if (!Array.isArray(diseases) || diseases.length === 0) {

            showDistributionEmpty();

            return;
        }

        const maximum = Math.max(
            ...diseases.map(item =>
                Number(item.assessment_count) || 0
            ),
            1
        );

        distributionList.innerHTML = diseases.map(disease => {

            const count = Number(disease.assessment_count) || 0;
            const percentage = Number(disease.percentage) || 0;

            const width = Math.min(
                (count / maximum) * 100,
                100
            );

            return `
                <div class="assessment-disease-item">

                    <div class="assessment-disease-heading">
                        <strong>
                            ${escapeHTML(disease.disease_name)}
                        </strong>

                        <span>
                            ${formatNumber(count)}
                            (${percentage.toFixed(1)}%)
                        </span>
                    </div>

                    <div class="assessment-disease-track">
                        <div
                            class="assessment-disease-fill"
                            style="width: ${width}%">
                        </div>
                    </div>

                </div>
            `;

        }).join("");

        distributionEmpty.hidden = true;
        distributionList.hidden = false;
    }


    async function loadDiseaseDistribution() {

        distributionLoading.hidden = false;
        distributionEmpty.hidden = true;
        distributionList.hidden = true;

        try {

            const data = await fetchAdminData(
                "/api/admin/assessments/disease-distribution"
            );

            renderDiseaseDistribution(data);

            return true;

        } catch (error) {

            console.error(
                "Disease distribution loading failed:",
                error
            );

            distributionLoading.hidden = true;
            distributionList.hidden = true;
            distributionEmpty.hidden = false;

            distributionEmpty.innerHTML = `
                <p>
                    ${escapeHTML(
                        error.message ||
                        "Unable to retrieve disease distribution."
                    )}
                </p>
            `;

            return false;
        }
    }


    // ========================================================
    // TREND DISPLAY STATES
    // ========================================================

    function showTrendLoading() {

        trendsLoading.hidden = false;
        trendsError.hidden = true;
        trendsChartContainer.hidden = true;

        trendRange.textContent = "Loading assessment trends...";
    }


    function showTrendError(message) {

        trendsLoading.hidden = true;
        trendsError.hidden = false;
        trendsChartContainer.hidden = true;

        trendsErrorMessage.textContent = message;
        trendRange.textContent = "Assessment trends unavailable.";
    }


    // ========================================================
    // ASSESSMENT TREND CHART
    // ========================================================

    function renderAssessmentTrends(data) {

        const trends = data.daily_trends;

        if (!Array.isArray(trends)) {

            throw new Error(
                "The server returned invalid assessment trend data."
            );
        }

        const total = trends.reduce(
            (sum, item) =>
                sum + (Number(item.total_assessments) || 0),
            0
        );

        const suspected = trends.reduce(
            (sum, item) =>
                sum + (Number(item.suspected_assessments) || 0),
            0
        );

        const inconclusive = trends.reduce(
            (sum, item) =>
                sum + (Number(item.inconclusive_assessments) || 0),
            0
        );

        trendTotalElement.textContent = formatNumber(total);

        trendSuspectedElement.textContent =
            formatNumber(suspected);

        trendInconclusiveElement.textContent =
            formatNumber(inconclusive);

        trendRange.textContent =
            `${formatDate(data.start_date)} – ${formatDate(data.end_date)}`;

        chartElement.innerHTML = "";

        const maximum = Math.max(
            ...trends.map(item =>
                Number(item.total_assessments) || 0
            ),
            1
        );

        trends.forEach(item => {

            const count =
                Number(item.total_assessments) || 0;

            const height = count > 0
                ? Math.max((count / maximum) * 100, 3)
                : 0;

            const column = document.createElement("div");

            column.className = "assessment-chart-column";

            const dateLabel = formatDate(item.date);

            column.innerHTML = `
                <span class="assessment-chart-value">
                    ${formatNumber(count)}
                </span>

                <div class="assessment-chart-bar-area">
                    <div
                        class="assessment-chart-bar"
                        style="height: ${height}%">
                    </div>
                </div>

                <span class="assessment-chart-date"
                      title="${escapeHTML(dateLabel)}">
                    ${escapeHTML(item.date.slice(5))}
                </span>
            `;

            chartElement.appendChild(column);

        });

        trendsLoading.hidden = true;
        trendsError.hidden = true;
        trendsChartContainer.hidden = false;
    }


    // ========================================================
    // LOAD ASSESSMENT TRENDS
    // ========================================================

    function validateTrendDates() {

        const start = startDateInput.value;
        const end = endDateInput.value;

        if (Boolean(start) !== Boolean(end)) {

            window.alert(
                "Please provide both the start date and end date."
            );

            return false;
        }

        if (start && end && start > end) {

            window.alert(
                "The start date cannot be later than the end date."
            );

            return false;
        }

        return true;
    }


    async function loadAssessmentTrends() {

        if (!adminAuthenticated) {
            return;
        }

        if (!validateTrendDates()) {
            return;
        }

        if (trendRequest) {
            trendRequest.abort();
        }

        trendRequest = new AbortController();

        showTrendLoading();

        const parameters = new URLSearchParams();

        if (startDateInput.value && endDateInput.value) {

            parameters.set("start_date", startDateInput.value);
            parameters.set("end_date", endDateInput.value);
        }

        const query = parameters.toString();

        const endpoint = query
            ? `/api/admin/assessments/trends?${query}`
            : "/api/admin/assessments/trends";

        const currentRequest = trendRequest;

        try {

            const data = await fetchAdminData(
                endpoint,
                currentRequest.signal
            );

            if (trendRequest !== currentRequest) {
                return;
            }

            renderAssessmentTrends(data);
            return true;

        } catch (error) {

            if (error.name === "AbortError") {
                return;
            }

            console.error(
                "Assessment trend loading failed:",
                error
            );

            showTrendError(
                error.message ||
                "Unable to retrieve assessment trends."
            );

            return false;

        } finally {

            if (trendRequest === currentRequest) {
                trendRequest = null;
            }
        }
    }


    // ========================================================
    // LOAD ALL ANALYTICS
    // ========================================================

    async function loadAllAssessmentAnalytics() {

        if (!adminAuthenticated) {
            return;
        }

        hidePageError();

        if (refreshButton) {
            refreshButton.disabled = true;
        }

        const results = await Promise.all([
            loadAssessmentOverview(),
            loadDiseaseDistribution(),
            loadAssessmentTrends()
        ]);

        if (results.some(result => result === false)) {

            if (errorElement.hidden) {
                showPageError(
                    "Some assessment analytics could not be loaded. Please refresh or try again."
                );
            }
        }

        if (refreshButton) {
            refreshButton.disabled = false;
        }
    }


    // ========================================================
    // FILTERS
    // ========================================================

    applyFilterButton?.addEventListener(
        "click",
        loadAssessmentTrends
    );


    resetFilterButton?.addEventListener("click", () => {

        startDateInput.value = "";
        endDateInput.value = "";

        loadAssessmentTrends();
    });


    // ========================================================
    // REFRESH
    // ========================================================

    refreshButton?.addEventListener(
        "click",
        loadAllAssessmentAnalytics
    );


    // ========================================================
    // SIDEBAR
    // ========================================================

    function openSidebar() {

        if (layout) {
            layout.classList.add("sidebar-open");
        }
    }


    function closeSidebar() {

        if (layout) {
            layout.classList.remove("sidebar-open");
        }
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

    logoutButton?.addEventListener(
        "click",
        async () => {

            if (!adminAuthenticated) {
                return;
            }

            const confirmed = window.confirm(
                "Are you sure you want to log out?"
            );

            if (!confirmed) {
                return;
            }

            logoutButton.disabled = true;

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

                if (!response.ok || result.status !== "success") {

                    throw new Error(
                        result.message || "Logout failed."
                    );
                }

                window.location.replace("admin_login.html");

            } catch (error) {

                console.error(
                    "Administrator logout failed:",
                    error
                );

                window.alert(
                    error.message || "Unable to log out."
                );

                logoutButton.disabled = false;
            }
        }
    );


    // ========================================================
    // INITIALIZATION
    // ========================================================

    const currentYear = document.getElementById(
        "admin-current-year"
    );

    if (currentYear) {
        currentYear.textContent = new Date().getFullYear();
    }

    if (layout) {
        layout.style.visibility = "hidden";
    }

    verifyAdminSession().then(authenticated => {

        if (!authenticated) {
            return;
        }

        if (layout) {
            layout.style.visibility = "visible";
        }

        loadAllAssessmentAnalytics();

    });

});
