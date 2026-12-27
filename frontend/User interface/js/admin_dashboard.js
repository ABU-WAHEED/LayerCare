
document.addEventListener("DOMContentLoaded", () => {

    const layout = document.getElementById("admin-layout");

    const menuButton = document.getElementById("admin-menu-button");
    const closeButton = document.getElementById("admin-sidebar-close");
    const overlay = document.getElementById("admin-sidebar-overlay");
    const logoutButton = document.getElementById("admin-logout-button");
    const refreshButton = document.getElementById("admin-refresh-button");

    const dashboardMessage =
        document.getElementById("dashboard-message");

    const visitorSummaryMessage =
        document.getElementById("visitor-summary-message");


    // ========================================================
    // INITIAL PAGE SETUP
    // ========================================================

    layout.style.visibility = "hidden";

    document.getElementById("admin-current-year").textContent =
        new Date().getFullYear();


    // ========================================================
    // SHARED HELPERS
    // ========================================================

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, character => {
            const entities = {
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#39;"
            };

            return entities[character];
        });
    }


    function formatNumber(value) {
        const number = Number(value);

        if (!Number.isFinite(number)) {
            return "—";
        }

        return number.toLocaleString("en-NG");
    }


    function formatDate(value) {
        if (!value) {
            return "—";
        }

        const date = new Date(value.replace(" ", "T"));

        if (Number.isNaN(date.getTime())) {
            return escapeHTML(value);
        }

        return date.toLocaleDateString("en-GB", {
            day: "2-digit",
            month: "short",
            year: "numeric"
        });
    }


    function showDashboardMessage(message, type = "info") {
        dashboardMessage.textContent = message;
        dashboardMessage.className =
            `admin-dashboard-message ${type}`;
        dashboardMessage.hidden = false;
    }


    function hideDashboardMessage() {
        dashboardMessage.hidden = true;
    }


    // ========================================================
    // SESSION VERIFICATION
    // ========================================================

    async function verifyAdminSession() {

        try {
            const response = await fetch("/api/admin/session", {
                method: "GET",
                credentials: "same-origin"
            });

            if (response.status === 401 || response.status === 403) {
                window.location.replace("admin_login.html");
                return false;
            }

            const result = await response.json();

            if (!response.ok) {
                throw new Error(
                    result.message ||
                    "Unable to verify administrator session."
                );
            }

            if (
                result.status !== "success" ||
                result.authenticated !== true ||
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

            document.getElementById("welcome-admin-name").textContent =
                adminName;

            document.getElementById("sidebar-admin-avatar").textContent =
                initial;

            document.getElementById("header-admin-avatar").textContent =
                initial;

            layout.style.visibility = "visible";

            await loadDashboardOverview();

            return true;

        } catch (error) {

            console.error("Admin session verification error:", error);

            document.body.innerHTML = `
                <main style="
                    max-width: 550px;
                    margin: 100px auto;
                    padding: 25px;
                    text-align: center;
                    font-family: Arial, sans-serif;
                ">
                    <h2>Unable to load administrator dashboard</h2>
                    <p>
                        We could not verify your administrator session.
                        Please check your connection and try again.
                    </p>
                    <button onclick="window.location.reload()">
                        Try Again
                    </button>
                    <p>
                        <a href="admin_login.html">Return to login</a>
                    </p>
                </main>
            `;

            return false;
        }
    }


    // ========================================================
    // DASHBOARD OVERVIEW API
    // ========================================================

    async function loadDashboardOverview() {

        refreshButton.disabled = true;
        refreshButton.textContent = "Loading...";

        showDashboardMessage("Loading dashboard statistics...");

        try {
            const response = await fetch(
                "/api/admin/dashboard/overview",
                {
                    method: "GET",
                    credentials: "same-origin"
                }
            );

            if (response.status === 401 || response.status === 403) {
                window.location.replace("admin_login.html");
                return;
            }

            const result = await response.json();

            if (!response.ok || result.status !== "success") {
                throw new Error(
                    result.message ||
                    "Unable to retrieve dashboard statistics."
                );
            }

            const data = result.data;

            renderSummary(data.summary || {});
            renderDiseaseDistribution(data.disease_distribution || []);
            renderMonthlyActivity(data.monthly_activity || []);
            renderRecentRegistrations(data.recent_registrations || []);
            renderRecentAssessments(data.recent_assessments || []);

            hideDashboardMessage();

            // Load visitor figures independently.
            await loadVisitorSummary();

        } catch (error) {

            console.error("Dashboard overview error:", error);

            showDashboardMessage(
                error.message ||
                "Unable to load dashboard information. Please try again.",
                "error"
            );

        } finally {

            refreshButton.disabled = false;
            refreshButton.textContent = "↻ Refresh data";
        }
    }


    // ========================================================
    // VISITOR SUMMARY API
    // ========================================================

    async function loadVisitorSummary() {

        const todayElement =
            document.getElementById("visitor-today-views");

        const weekElement =
            document.getElementById("visitor-week-views");

        const monthElement =
            document.getElementById("visitor-month-views");

        visitorSummaryMessage.hidden = true;

        try {

            const response = await fetch(
                "/api/admin/visitors/overview",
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
                return;
            }

            const result = await response.json();

            if (!response.ok || result.status !== "success") {
                throw new Error(
                    result.message ||
                    "Unable to retrieve visitor statistics."
                );
            }

            const data = result.data || {};

            todayElement.textContent =
                formatNumber(data.today_page_views);

            weekElement.textContent =
                formatNumber(data.this_week_page_views);

            monthElement.textContent =
                formatNumber(data.this_month_page_views);

        } catch (error) {

            console.error("Visitor summary error:", error);

            todayElement.textContent = "—";
            weekElement.textContent = "—";
            monthElement.textContent = "—";

            visitorSummaryMessage.textContent =
                "Visitor statistics are temporarily unavailable.";

            visitorSummaryMessage.hidden = false;
        }
    }


    // ========================================================
    // SUMMARY STATISTICS
    // ========================================================

    function renderSummary(summary) {

        document.getElementById("stat-registered-farmers").textContent =
            formatNumber(summary.registered_farmers);

        document.getElementById("stat-total-assessments").textContent =
            formatNumber(summary.total_assessments);

        document.getElementById("stat-completed-assessments").textContent =
            formatNumber(summary.completed_assessments);

        document.getElementById("stat-active-flocks").textContent =
            formatNumber(summary.active_flocks);

        document.getElementById("stat-total-flocks").textContent =
            `${formatNumber(summary.total_flocks)} total flocks`;

        document.getElementById("stat-with-suspected").textContent =
            formatNumber(
                summary.completed_assessments_with_suspected_disease
            );

        document.getElementById("stat-without-suspected").textContent =
            formatNumber(
                summary.completed_assessments_without_suspected_disease
            );
    }


    // ========================================================
    // DISEASE DISTRIBUTION
    // ========================================================

    function renderDiseaseDistribution(diseases) {

        const container =
            document.getElementById("disease-distribution-chart");

        if (!diseases.length) {
            container.innerHTML = `
                <p class="admin-empty-state">
                    No suspected disease records are available yet.
                </p>
            `;
            return;
        }

        const maximum = Math.max(
            ...diseases.map(item => Number(item.assessment_count) || 0),
            1
        );

        container.innerHTML = diseases.map(disease => {

            const count = Number(disease.assessment_count) || 0;
            const percentage = (count / maximum) * 100;

            return `
                <div class="admin-disease-row">

                    <div class="admin-disease-row-heading">
                        <span>${escapeHTML(disease.disease_name)}</span>
                        <strong>${formatNumber(count)}</strong>
                    </div>

                    <div class="admin-progress-track">
                        <div class="admin-progress-fill"
                             style="width: ${percentage}%;">
                        </div>
                    </div>

                </div>
            `;

        }).join("");
    }


    // ========================================================
    // MONTHLY ACTIVITY
    // ========================================================

    function renderMonthlyActivity(months) {

        const container =
            document.getElementById("monthly-activity-chart");

        if (!months.length) {
            container.innerHTML = `
                <p class="admin-empty-state">
                    No monthly activity records are available yet.
                </p>
            `;
            return;
        }

        const maximum = Math.max(
            ...months.flatMap(month => [
                Number(month.registrations) || 0,
                Number(month.assessments) || 0,
                Number(month.farm_records) || 0
            ]),
            1
        );

        container.innerHTML = months.map(month => {

            const registrations = Number(month.registrations) || 0;
            const assessments = Number(month.assessments) || 0;
            const records = Number(month.farm_records) || 0;

            const registrationHeight =
                (registrations / maximum) * 100;

            const assessmentHeight =
                (assessments / maximum) * 100;

            const recordHeight =
                (records / maximum) * 100;

            return `
                <div class="admin-month-column">

                    <div class="admin-month-bars">

                        <div class="admin-month-bar legend-registration"
                             style="height: ${registrationHeight}%"
                             title="Registrations: ${registrations}">
                        </div>

                        <div class="admin-month-bar legend-assessment"
                             style="height: ${assessmentHeight}%"
                             title="Assessments: ${assessments}">
                        </div>

                        <div class="admin-month-bar legend-record"
                             style="height: ${recordHeight}%"
                             title="Farm records: ${records}">
                        </div>

                    </div>

                    <span class="admin-month-label">
                        ${escapeHTML(month.month_label || month.month || "")}
                    </span>

                </div>
            `;

        }).join("");
    }


    // ========================================================
    // RECENT REGISTRATIONS
    // ========================================================

    function renderRecentRegistrations(registrations) {

        const tbody =
            document.getElementById("recent-registrations-body");

        if (!registrations.length) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="3" class="admin-empty-cell">
                        No farmer registrations found.
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = registrations.map(user => `
            <tr>
                <td>
                    <strong>${escapeHTML(user.full_name || "Unknown")}</strong>
                </td>

                <td>${escapeHTML(user.farm_name || "—")}</td>

                <td>${formatDate(user.created_at)}</td>
            </tr>
        `).join("");
    }


    // ========================================================
    // RECENT ASSESSMENTS
    // ========================================================

    function renderRecentAssessments(assessments) {

        const tbody =
            document.getElementById("recent-assessments-body");

        if (!assessments.length) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="3" class="admin-empty-cell">
                        No assessments found.
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = assessments.map(assessment => {

            const suspectedDisease =
                assessment.suspected_disease || "No suspected disease";

            return `
                <tr>
                    <td>
                        <strong>
                            ${escapeHTML(assessment.farmer_name || "Unknown")}
                        </strong>
                        <small class="admin-table-subtext">
                            Assessment #${escapeHTML(assessment.assessment_id)}
                        </small>
                    </td>

                    <td>
                        ${escapeHTML(suspectedDisease)}
                    </td>

                    <td>${formatDate(assessment.assessment_date)}</td>
                </tr>
            `;

        }).join("");
    }


    // ========================================================
    // SIDEBAR NAVIGATION
    // ========================================================

    function openSidebar() {
        layout.classList.add("sidebar-open");
    }

    function closeSidebar() {
        layout.classList.remove("sidebar-open");
    }

    menuButton.addEventListener("click", openSidebar);
    closeButton.addEventListener("click", closeSidebar);
    overlay.addEventListener("click", closeSidebar);

    document.querySelectorAll(".admin-nav-link").forEach(link => {
        link.addEventListener("click", closeSidebar);
    });


    // ========================================================
    // REFRESH DASHBOARD
    // ========================================================

    refreshButton.addEventListener("click", loadDashboardOverview);


    // ========================================================
    // ADMINISTRATOR LOGOUT
    // ========================================================

    logoutButton.addEventListener("click", async () => {

        const confirmed = window.confirm(
            "Are you sure you want to log out of the administrator dashboard?"
        );

        if (!confirmed) {
            return;
        }

        logoutButton.disabled = true;
        logoutButton.textContent = "Logging out...";

        try {
            const response = await fetch("/api/admin/logout", {
                method: "POST",
                credentials: "same-origin"
            });

            const result = await response.json();

            if (!response.ok || result.status !== "success") {
                throw new Error(
                    result.message || "Administrator logout failed."
                );
            }

            window.location.replace("admin_login.html");

        } catch (error) {

            console.error("Admin logout error:", error);

            alert(error.message || "Unable to log out.");

            logoutButton.disabled = false;
            logoutButton.innerHTML = "<span>↪</span> Logout";
        }
    });


    // ========================================================
    // INITIALIZATION
    // ========================================================

    verifyAdminSession();

});
