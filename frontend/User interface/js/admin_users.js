
document.addEventListener("DOMContentLoaded", () => {

    "use strict";

    // ========================================================
    // ELEMENTS
    // ========================================================

    const layout = document.getElementById("admin-layout");
    const sidebar = document.getElementById("admin-sidebar");

    const menuButton = document.getElementById("admin-menu-button");
    const closeButton = document.getElementById("admin-sidebar-close");
    const overlay = document.getElementById("admin-sidebar-overlay");

    const logoutButton = document.getElementById("admin-logout-button");
    const refreshButton = document.getElementById("refresh-users-button");

    const usersBody = document.getElementById("registered-users-body");
    const totalUsersElement = document.getElementById("total-registered-users");

    const loadingElement = document.getElementById("users-loading");
    const errorElement = document.getElementById("users-error");
    const errorMessageElement = document.getElementById("users-error-message");

    const emptyElement = document.getElementById("users-empty");
    const noResultsElement = document.getElementById("users-no-results");
    const tableContainer = document.getElementById("users-table-container");

    const searchInput = document.getElementById("users-search-input");
    const roleFilter = document.getElementById("users-role-filter");
    const startDateInput = document.getElementById("users-start-date");
    const endDateInput = document.getElementById("users-end-date");

    const applyFilterButton = document.getElementById("apply-users-filter");
    const resetFilterButton = document.getElementById("reset-users-filter");
    const resultCountElement = document.getElementById("users-result-count");

    // User details modal
    const detailsModal = document.getElementById("user-details-modal");
    const detailsBackdrop = document.getElementById("user-details-backdrop");
    const closeDetailsButton = document.getElementById("close-user-details");

    const detailsLoading = document.getElementById("user-details-loading");
    const detailsError = document.getElementById("user-details-error");
    const detailsErrorMessage = document.getElementById("user-details-error-message");
    const detailsContent = document.getElementById("user-details-content");

    let adminAuthenticated = false;
    let searchTimer = null;
    let currentRequest = null;


    // ========================================================
    // HTML ESCAPING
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


    // ========================================================
    // DATE FORMATTING
    // ========================================================

    function parseDatabaseDate(value) {

        if (!value) {
            return null;
        }

        let dateValue = String(value).trim();

        // SQLite CURRENT_TIMESTAMP uses UTC without a timezone suffix.
        if (
            /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(dateValue)
        ) {
            dateValue = dateValue.replace(" ", "T") + "Z";
        }

        const date = new Date(dateValue);

        return Number.isNaN(date.getTime()) ? null : date;
    }


    function formatDate(value) {

        const date = parseDatabaseDate(value);

        if (!date) {
            return "Not available";
        }

        return date.toLocaleDateString("en-GB", {
            day: "2-digit",
            month: "short",
            year: "numeric"
        });
    }


    function formatDateTime(value) {

        const date = parseDatabaseDate(value);

        if (!date) {
            return "Never logged in";
        }

        return date.toLocaleString("en-GB", {
            day: "2-digit",
            month: "short",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit"
        });
    }


    function formatRole(role) {

        return String(role || "owner")
            .replace(/_/g, " ")
            .replace(/\b\w/g, character =>
                character.toUpperCase()
            );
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
    // DISPLAY STATES
    // ========================================================

    function hideAllUserStates() {

        loadingElement.hidden = true;
        errorElement.hidden = true;
        emptyElement.hidden = true;
        noResultsElement.hidden = true;
        tableContainer.hidden = true;
    }


    function showLoading() {

        hideAllUserStates();

        loadingElement.hidden = false;

        if (refreshButton) {
            refreshButton.disabled = true;
        }
    }


    function showError(message) {

        hideAllUserStates();

        errorElement.hidden = false;
        errorMessageElement.textContent = message;

        if (refreshButton) {
            refreshButton.disabled = false;
        }
    }


    function showEmptyState() {

        hideAllUserStates();

        emptyElement.hidden = false;

        if (refreshButton) {
            refreshButton.disabled = false;
        }
    }


    function showNoResults() {

        hideAllUserStates();

        noResultsElement.hidden = false;

        if (refreshButton) {
            refreshButton.disabled = false;
        }
    }


    function showUsersTable() {

        hideAllUserStates();

        tableContainer.hidden = false;

        if (refreshButton) {
            refreshButton.disabled = false;
        }
    }


    // ========================================================
    // RENDER USERS
    // ========================================================

    function renderUsers(users) {

        usersBody.innerHTML = "";

        users.forEach(user => {

            const row = document.createElement("tr");

            row.innerHTML = `
                <td>${escapeHTML(user.id)}</td>

                <td>
                    <strong>
                        ${escapeHTML(user.full_name || "Not provided")}
                    </strong>
                </td>

                <td>${escapeHTML(user.email || "Not provided")}</td>

                <td>${escapeHTML(user.phone || "Not provided")}</td>

                <td>${escapeHTML(user.farm_name || "Not provided")}</td>

                <td>${escapeHTML(formatRole(user.role))}</td>

                <td>${escapeHTML(formatDate(user.created_at))}</td>

                <td>${escapeHTML(formatDateTime(user.last_login))}</td>

                <td>
                    <button
                        type="button"
                        class="admin-secondary-button user-details-button"
                        data-user-id="${escapeHTML(user.id)}">
                        View
                    </button>
                </td>
            `;

            usersBody.appendChild(row);

        });

        showUsersTable();
    }


    // ========================================================
    // FILTER PARAMETERS
    // ========================================================

    function getFilterParameters() {

        return {
            search: searchInput.value.trim(),
            role: roleFilter.value,
            start_date: startDateInput.value,
            end_date: endDateInput.value
        };
    }


    function validateDateFilters() {

        const startDate = startDateInput.value;
        const endDate = endDateInput.value;

        if (startDate && endDate && startDate > endDate) {

            window.alert(
                "The registration start date cannot be later than the end date."
            );

            return false;
        }

        return true;
    }


    // ========================================================
    // LOAD REGISTERED USERS
    // ========================================================

    async function loadRegisteredUsers() {

        if (!adminAuthenticated) {
            return;
        }

        if (!validateDateFilters()) {
            return;
        }

        // Cancel an older search/filter request if it is still running.
        if (currentRequest) {
            currentRequest.abort();
        }

        currentRequest = new AbortController();

        showLoading();

        const filters = getFilterParameters();

        const queryParameters = new URLSearchParams();

        Object.entries(filters).forEach(([key, value]) => {

            if (value) {
                queryParameters.set(key, value);
            }

        });

        const queryString = queryParameters.toString();

        const endpoint = queryString
            ? `/api/admin/users?${queryString}`
            : "/api/admin/users";

        try {

            const response = await fetch(
                endpoint,
                {
                    method: "GET",
                    credentials: "same-origin",
                    headers: {
                        "Accept": "application/json"
                    },
                    signal: currentRequest.signal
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
                    "Unable to retrieve registered users."
                );
            }

            const users = result.data?.users;

            if (!Array.isArray(users)) {

                throw new Error(
                    "The server returned an invalid users response."
                );
            }

            const totalUsers =
                Number(result.data.total_users) || 0;

            const filteredUsers =
                Number(result.data.filtered_users) || users.length;

            totalUsersElement.textContent =
                totalUsers.toLocaleString();

            resultCountElement.textContent =
                `Showing ${filteredUsers.toLocaleString()} of ${totalUsers.toLocaleString()} users`;

            if (totalUsers === 0) {

                usersBody.innerHTML = "";

                showEmptyState();

                return;
            }

            if (users.length === 0) {

                usersBody.innerHTML = "";

                showNoResults();

                return;
            }

            renderUsers(users);

        } catch (error) {

            if (error.name === "AbortError") {
                return;
            }

            console.error(
                "Registered users loading failed:",
                error
            );

            showError(
                error.message ||
                "Unable to load registered users. Please try again."
            );

        } finally {

            currentRequest = null;
        }
    }


    // ========================================================
    // SEARCH
    // ========================================================

    searchInput?.addEventListener("input", () => {

        clearTimeout(searchTimer);

        searchTimer = setTimeout(() => {
            loadRegisteredUsers();
        }, 300);

    });


    // ========================================================
    // FILTERS
    // ========================================================

    applyFilterButton?.addEventListener(
        "click",
        loadRegisteredUsers
    );


    roleFilter?.addEventListener("change", loadRegisteredUsers);


    resetFilterButton?.addEventListener("click", () => {

        searchInput.value = "";
        roleFilter.value = "";
        startDateInput.value = "";
        endDateInput.value = "";

        loadRegisteredUsers();

    });


    // ========================================================
    // REFRESH
    // ========================================================

    refreshButton?.addEventListener(
        "click",
        loadRegisteredUsers
    );


    // ========================================================
    // USER DETAILS MODAL
    // ========================================================

    function showDetailsLoading() {

        detailsLoading.hidden = false;
        detailsError.hidden = true;
        detailsContent.hidden = true;
    }


    function showDetailsError(message) {

        detailsLoading.hidden = true;
        detailsError.hidden = false;
        detailsContent.hidden = true;

        detailsErrorMessage.textContent = message;
    }


    function populateUserDetails(user) {

        document.getElementById("detail-user-id").textContent =
            user.id ?? "-";

        document.getElementById("detail-user-name").textContent =
            user.full_name || "Not provided";

        document.getElementById("detail-user-email").textContent =
            user.email || "Not provided";

        document.getElementById("detail-user-phone").textContent =
            user.phone || "Not provided";

        document.getElementById("detail-user-farm").textContent =
            user.farm_name || "Not provided";

        document.getElementById("detail-user-role").textContent =
            formatRole(user.role);

        document.getElementById("detail-user-registration").textContent =
            formatDate(user.created_at);

        document.getElementById("detail-user-last-login").textContent =
            formatDateTime(user.last_login);

        detailsLoading.hidden = true;
        detailsError.hidden = true;
        detailsContent.hidden = false;
    }


    async function openUserDetails(userId) {

        detailsModal.hidden = false;

        showDetailsLoading();

        try {

            const response = await fetch(
                `/api/admin/users/${encodeURIComponent(userId)}`,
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
                    "Unable to retrieve user details."
                );
            }

            populateUserDetails(result.data);

        } catch (error) {

            console.error(
                "User details loading failed:",
                error
            );

            showDetailsError(
                error.message ||
                "Unable to retrieve user details."
            );
        }
    }


    usersBody?.addEventListener("click", event => {

        const button = event.target.closest(".user-details-button");

        if (!button) {
            return;
        }

        const userId = button.dataset.userId;

        if (userId) {
            openUserDetails(userId);
        }

    });


    function closeUserDetails() {

        detailsModal.hidden = true;
    }


    closeDetailsButton?.addEventListener(
        "click",
        closeUserDetails
    );

    detailsBackdrop?.addEventListener(
        "click",
        closeUserDetails
    );


    document.addEventListener("keydown", event => {

        if (event.key === "Escape" && !detailsModal.hidden) {
            closeUserDetails();
        }

    });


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

        loadRegisteredUsers();

    });

});
