
/* ============================================================
   LAYERCARE ADMINISTRATOR SETTINGS
============================================================ */

document.addEventListener("DOMContentLoaded", () => {

    const API_BASE = "/api/admin";

    const elements = {
        layout: document.getElementById("admin-layout"),

        sidebar: document.getElementById("admin-sidebar"),
        menuButton: document.getElementById("admin-menu-button"),
        closeButton: document.getElementById("admin-sidebar-close"),
        overlay: document.getElementById("admin-sidebar-overlay"),

        logoutButton: document.getElementById("admin-logout-button"),
        refreshButton: document.getElementById("settings-refresh-button"),

        globalMessage: document.getElementById("settings-global-message"),

        sidebarName: document.getElementById("sidebar-admin-name"),
        sidebarAvatar: document.getElementById("sidebar-admin-avatar"),

        headerName: document.getElementById("header-admin-name"),
        headerAvatar: document.getElementById("header-admin-avatar"),

        profileName: document.getElementById("settings-profile-name"),
        profileAvatar: document.getElementById("settings-profile-avatar"),
        displayName: document.getElementById("settings-display-name"),

        nameInput: document.getElementById("settings-full-name"),

        currentEmail: document.getElementById("settings-current-email"),
        currentPhone: document.getElementById("settings-current-phone"),

        accountId: document.getElementById("settings-account-id"),
        accountRole: document.getElementById("settings-account-role"),
        accountCreated: document.getElementById("settings-account-created"),
        accountUpdated: document.getElementById("settings-account-updated")
    };

    const forms = {
        name: document.getElementById("settings-name-form"),
        email: document.getElementById("settings-email-form"),
        phone: document.getElementById("settings-phone-form"),
        password: document.getElementById("settings-password-form")
    };

    const messages = {
        name: document.getElementById("settings-name-message"),
        email: document.getElementById("settings-email-message"),
        phone: document.getElementById("settings-phone-message"),
        password: document.getElementById("settings-password-message")
    };


    /* ========================================================
       API HELPERS
    ======================================================== */

    async function apiRequest(url, options = {}) {

        const response = await fetch(url, {
            credentials: "same-origin",
            ...options,
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {})
            }
        });

        let result;

        try {
            result = await response.json();
        } catch {
            throw new Error("The server returned an invalid response.");
        }

        if (!response.ok || result.status === "error") {
            throw new Error(
                result.message || "The requested operation failed."
            );
        }

        return result;
    }


    function showMessage(element, message, type = "success") {

        if (!element) return;

        element.textContent = message;
        element.className = "settings-form-message " + type;
    }


    function showGlobalMessage(message, type = "success") {

        const element = elements.globalMessage;

        element.textContent = message;
        element.className = "admin-settings-message " + type;
        element.hidden = false;

        element.scrollIntoView({
            behavior: "smooth",
            block: "nearest"
        });
    }


    function clearMessage(element) {

        if (!element) return;

        element.textContent = "";
        element.className = "settings-form-message";
    }


    function setButtonLoading(button, loading, originalText) {

        button.disabled = loading;

        button.textContent = loading
            ? "Please wait..."
            : originalText;
    }


    function getInitials(fullName) {

        if (!fullName) return "A";

        const words = fullName.trim().split(/\s+/);

        if (words.length === 1) {
            return words[0].charAt(0).toUpperCase();
        }

        return (
            words[0].charAt(0) +
            words[words.length - 1].charAt(0)
        ).toUpperCase();
    }


    function formatDate(value) {

        if (!value) return "Not available";

        const date = new Date(
            value.includes("T")
                ? value
                : value.replace(" ", "T") + "Z"
        );

        if (Number.isNaN(date.getTime())) {
            return value;
        }

        return date.toLocaleString();
    }


    /* ========================================================
       EDIT FORM CONTROLS
    ======================================================== */

    function closeEditForm(type) {

        const form = forms[type];

        if (!form) return;

        form.reset();
        form.hidden = true;

        clearMessage(messages[type]);

        if (type === "password") {
            document.getElementById(
                "settings-change-password-toggle"
            ).textContent = "Change Password";
        }
    }


    function openEditForm(type) {

        Object.keys(forms).forEach(key => {
            if (key !== type && !forms[key].hidden) {
                closeEditForm(key);
            }
        });

        const form = forms[type];

        if (!form) return;

        form.reset();
        clearMessage(messages[type]);

        if (type === "name") {
            elements.nameInput.value =
                elements.displayName.textContent === "Loading..."
                    ? ""
                    : elements.displayName.textContent;
        }

        if (type === "email") {
            document.getElementById("settings-email").value =
                elements.currentEmail.textContent === "Not provided"
                    ? ""
                    : elements.currentEmail.textContent;
        }

        if (type === "phone") {
            document.getElementById("settings-phone").value =
                elements.currentPhone.textContent === "Not provided"
                    ? ""
                    : elements.currentPhone.textContent;
        }

        form.hidden = false;

        if (type === "password") {
            document.getElementById(
                "settings-change-password-toggle"
            ).textContent = "Cancel";
        }

        const firstInput = form.querySelector("input");

        if (firstInput) {
            firstInput.focus();
        }

        form.scrollIntoView({
            behavior: "smooth",
            block: "nearest"
        });
    }


    document.querySelectorAll("[data-edit]").forEach(button => {

        button.addEventListener("click", () => {
            openEditForm(button.dataset.edit);
        });

    });


    document.querySelectorAll("[data-cancel]").forEach(button => {

        button.addEventListener("click", () => {
            closeEditForm(button.dataset.cancel);
        });

    });


    document.getElementById(
        "settings-change-password-toggle"
    ).addEventListener("click", () => {

        if (forms.password.hidden) {
            openEditForm("password");
        } else {
            closeEditForm("password");
        }
    });


    /* ========================================================
       ADMINISTRATOR SESSION
    ======================================================== */

    async function validateAdminSession() {

        try {

            const result = await apiRequest(
                `${API_BASE}/session`,
                {
                    method: "GET",
                    headers: {}
                }
            );

            const admin = result.data || result;

            if (
                result.authenticated === false ||
                admin.role !== "admin"
            ) {
                window.location.replace("admin_login.html");
                return false;
            }

            const fullName = admin.full_name || "Administrator";
            const initials = getInitials(fullName);

            elements.sidebarName.textContent = fullName;
            elements.headerName.textContent = fullName;

            elements.sidebarAvatar.textContent = initials;
            elements.headerAvatar.textContent = initials;

            document.getElementById("admin-current-year").textContent =
                new Date().getFullYear();

            return true;

        } catch (error) {

            window.location.replace("admin_login.html");
            return false;
        }
    }


    /* ========================================================
       LOAD ADMINISTRATOR PROFILE
    ======================================================== */

    async function loadProfile() {

        const result = await apiRequest(
            `${API_BASE}/settings/profile`,
            {
                method: "GET",
                headers: {}
            }
        );

        const profile = result.data;

        if (!profile) {
            throw new Error("Administrator profile data is missing.");
        }

        const fullName = profile.full_name || "Administrator";
        const initials = getInitials(fullName);

        elements.nameInput.value = profile.full_name || "";

        elements.profileName.textContent = fullName;
        elements.displayName.textContent = fullName;
        elements.profileAvatar.textContent = initials;

        elements.sidebarName.textContent = fullName;
        elements.headerName.textContent = fullName;

        elements.sidebarAvatar.textContent = initials;
        elements.headerAvatar.textContent = initials;

        elements.currentEmail.textContent =
            profile.email || "Not provided";

        elements.currentPhone.textContent =
            profile.phone || "Not provided";

        elements.accountId.textContent =
            profile.id ?? "—";

        elements.accountRole.textContent =
            profile.role || "Administrator";

        elements.accountCreated.textContent =
            formatDate(profile.created_at);

        elements.accountUpdated.textContent =
            formatDate(profile.updated_at);

        return profile;
    }


    /* ========================================================
       MOBILE SIDEBAR
    ======================================================== */

    function closeSidebar() {
        elements.layout.classList.remove("sidebar-open");
    }


    elements.menuButton.addEventListener("click", () => {
        elements.layout.classList.add("sidebar-open");
    });

    elements.closeButton.addEventListener("click", closeSidebar);

    elements.overlay.addEventListener("click", closeSidebar);

    document.querySelectorAll(".admin-nav-link").forEach(link => {
        link.addEventListener("click", closeSidebar);
    });


    /* ========================================================
       REFRESH PROFILE
    ======================================================== */

    elements.refreshButton.addEventListener("click", async () => {

        setButtonLoading(
            elements.refreshButton,
            true,
            "↻ Refresh data"
        );

        elements.globalMessage.hidden = true;

        try {

            await loadProfile();

            Object.keys(forms).forEach(closeEditForm);

        } catch (error) {

            showGlobalMessage(error.message, "error");

        } finally {

            setButtonLoading(
                elements.refreshButton,
                false,
                "↻ Refresh data"
            );
        }
    });


    /* ========================================================
       UPDATE NAME
    ======================================================== */

    forms.name.addEventListener("submit", async event => {

        event.preventDefault();

        const button = document.getElementById("settings-name-button");
        const fullName = elements.nameInput.value.trim();

        clearMessage(messages.name);

        if (fullName.length < 2) {
            showMessage(
                messages.name,
                "Full name must contain at least 2 characters.",
                "error"
            );
            return;
        }

        setButtonLoading(button, true, "Save Changes");

        try {

            const result = await apiRequest(
                `${API_BASE}/settings/profile/name`,
                {
                    method: "PATCH",
                    body: JSON.stringify({
                        full_name: fullName
                    })
                }
            );

            await loadProfile();
            closeEditForm("name");

            showGlobalMessage(
                result.message || "Name updated successfully."
            );

        } catch (error) {

            showMessage(messages.name, error.message, "error");

        } finally {

            setButtonLoading(button, false, "Save Changes");
        }
    });


    /* ========================================================
       UPDATE EMAIL
    ======================================================== */

    forms.email.addEventListener("submit", async event => {

        event.preventDefault();

        const button = document.getElementById("settings-email-button");

        const email = document.getElementById(
            "settings-email"
        ).value.trim();

        const currentPassword = document.getElementById(
            "settings-email-password"
        ).value;

        clearMessage(messages.email);

        if (!email || !currentPassword) {
            showMessage(
                messages.email,
                "Enter your new email address and current password.",
                "error"
            );
            return;
        }

        setButtonLoading(button, true, "Save Changes");

        try {

            const result = await apiRequest(
                `${API_BASE}/settings/profile/email`,
                {
                    method: "PATCH",
                    body: JSON.stringify({
                        email,
                        current_password: currentPassword
                    })
                }
            );

            await loadProfile();
            closeEditForm("email");

            showGlobalMessage(
                result.message || "Email updated successfully."
            );

        } catch (error) {

            showMessage(messages.email, error.message, "error");

        } finally {

            setButtonLoading(button, false, "Save Changes");
        }
    });


    /* ========================================================
       UPDATE PHONE
    ======================================================== */

    forms.phone.addEventListener("submit", async event => {

        event.preventDefault();

        const button = document.getElementById("settings-phone-button");

        const phone = document.getElementById(
            "settings-phone"
        ).value.trim();

        const currentPassword = document.getElementById(
            "settings-phone-password"
        ).value;

        clearMessage(messages.phone);

        if (!currentPassword) {
            showMessage(
                messages.phone,
                "Enter your current password to update your phone number.",
                "error"
            );
            return;
        }

        setButtonLoading(button, true, "Save Changes");

        try {

            const result = await apiRequest(
                `${API_BASE}/settings/profile/phone`,
                {
                    method: "PATCH",
                    body: JSON.stringify({
                        phone,
                        current_password: currentPassword
                    })
                }
            );

            await loadProfile();
            closeEditForm("phone");

            showGlobalMessage(
                result.message || "Phone number updated successfully."
            );

        } catch (error) {

            showMessage(messages.phone, error.message, "error");

        } finally {

            setButtonLoading(button, false, "Save Changes");
        }
    });


    /* ========================================================
       CHANGE PASSWORD
    ======================================================== */

    forms.password.addEventListener("submit", async event => {

        event.preventDefault();

        const button = document.getElementById(
            "settings-password-button"
        );

        const currentPassword = document.getElementById(
            "settings-current-password"
        ).value;

        const newPassword = document.getElementById(
            "settings-new-password"
        ).value;

        const confirmPassword = document.getElementById(
            "settings-confirm-password"
        ).value;

        clearMessage(messages.password);

        if (!currentPassword || !newPassword || !confirmPassword) {
            showMessage(
                messages.password,
                "Please complete all password fields.",
                "error"
            );
            return;
        }

        if (newPassword.length < 6) {
            showMessage(
                messages.password,
                "New password must contain at least 6 characters.",
                "error"
            );
            return;
        }

        if (newPassword !== confirmPassword) {
            showMessage(
                messages.password,
                "The new passwords do not match.",
                "error"
            );
            return;
        }

        setButtonLoading(button, true, "Save New Password");

        try {

            const result = await apiRequest(
                `${API_BASE}/settings/password`,
                {
                    method: "PATCH",
                    body: JSON.stringify({
                        current_password: currentPassword,
                        new_password: newPassword,
                        confirm_password: confirmPassword
                    })
                }
            );

            closeEditForm("password");

            showGlobalMessage(
                result.message || "Password changed successfully."
            );

        } catch (error) {

            showMessage(messages.password, error.message, "error");

        } finally {

            setButtonLoading(button, false, "Save New Password");
        }
    });


    /* ========================================================
       LOGOUT
    ======================================================== */

    elements.logoutButton.addEventListener("click", async () => {

        const confirmed = window.confirm(
            "Are you sure you want to log out of the administrator account?"
        );

        if (!confirmed) return;

        elements.logoutButton.disabled = true;
        elements.logoutButton.textContent = "Logging out...";

        try {

            await apiRequest(
                `${API_BASE}/logout`,
                {
                    method: "POST",
                    body: JSON.stringify({})
                }
            );

            window.location.replace("admin_login.html");

        } catch (error) {

            alert(error.message || "Unable to log out.");

            elements.logoutButton.disabled = false;
            elements.logoutButton.textContent = "↪ Logout";
        }
    });


    /* ========================================================
       INITIALIZATION
    ======================================================== */

    async function initializeSettingsPage() {

        const authenticated = await validateAdminSession();

        if (!authenticated) return;

        try {

            await loadProfile();

        } catch (error) {

            showGlobalMessage(
                error.message || "Unable to load administrator profile.",
                "error"
            );

        } finally {

            elements.layout.style.visibility = "visible";
        }
    }


    initializeSettingsPage();

});
