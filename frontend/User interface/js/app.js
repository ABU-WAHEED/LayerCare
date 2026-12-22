/* =========================================
   LayerCare - Shared JavaScript
   File: frontend/js/app.js
   ========================================= */

"use strict";

/* 1. Application Configuration */
const LayerCare = {
    name: "LayerCare",
    version: "1.0.0",
    currency: "NGN",
    storagePrefix: "layercare_"
};

/* 2. Shared Utility Functions */
const LCUtils = {

    // Format numbers using Nigerian conventions.
    formatNumber(value) {
        return new Intl.NumberFormat("en-NG").format(
            Number(value) || 0
        );
    },

    // Format amounts as Nigerian naira.
    formatCurrency(value) {
        return new Intl.NumberFormat("en-NG", {
            style: "currency",
            currency: "NGN",
            maximumFractionDigits: 2
        }).format(Number(value) || 0);
    },

    // Return today's date in YYYY-MM-DD format.
    today() {
        const now = new Date();
        const year = now.getFullYear();
        const month = String(now.getMonth() + 1).padStart(2, "0");
        const day = String(now.getDate()).padStart(2, "0");

        return `${year}-${month}-${day}`;
    },

    // Safely parse JSON.
    parseJSON(value, fallback = null) {
        try {
            return JSON.parse(value);
        } catch {
            return fallback;
        }
    },

    // Escape values before inserting them into CSV files.
    escapeCSV(value) {
        const text = String(value ?? "");
        return '"' + text.replace(/"/g, '""') + '"';
    },

    // Download text content as a file.
    downloadFile(filename, content, mimeType = "text/plain") {
        const blob = new Blob(
            [content],
            { type: mimeType }
        );

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = filename;

        document.body.appendChild(link);
        link.click();
        link.remove();

        setTimeout(() => URL.revokeObjectURL(url), 1000);
    },

    // Display a confirmation dialog.
    confirmAction(message) {
        return window.confirm(message);
    }
};

/* 3. Local Storage Helpers */
const LCStorage = {

    // Build a namespaced key.
    makeKey(key) {
        return LayerCare.storagePrefix + key;
    },

    // Save data in the current browser.
    save(key, data) {
        try {
            localStorage.setItem(
                this.makeKey(key),
                JSON.stringify(data)
            );

            return true;
        } catch (error) {
            console.error("LayerCare: Could not save data.", error);
            return false;
        }
    },

    // Read data from the current browser.
    get(key, fallback = null) {
        try {
            const value = localStorage.getItem(this.makeKey(key));

            if (value === null) {
                return fallback;
            }

            return JSON.parse(value);
        } catch (error) {
            console.error("LayerCare: Could not read data.", error);
            return fallback;
        }
    },

    // Remove one saved item.
    remove(key) {
        try {
            localStorage.removeItem(this.makeKey(key));
            return true;
        } catch (error) {
            console.error("LayerCare: Could not remove data.", error);
            return false;
        }
    },

    // Remove all items using the LayerCare prefix.
    clearAll() {
        try {
            const keysToRemove = [];

            for (let i = 0; i < localStorage.length; i++) {
                const key = localStorage.key(i);

                if (key && key.startsWith(LayerCare.storagePrefix)) {
                    keysToRemove.push(key);
                }
            }

            keysToRemove.forEach(key => {
                localStorage.removeItem(key);
            });

            return true;
        } catch (error) {
            console.error("LayerCare: Could not clear data.", error);
            return false;
        }
    }
};

/* 4. Navigation Helpers */
function initializeNavigation() {
    const currentPath = window.location.pathname;
    const navigationLinks = document.querySelectorAll(".nav-links a");

    navigationLinks.forEach(link => {
        const href = link.getAttribute("href");

        if (!href || href.startsWith("#") ||
            href.startsWith("http")) {
            return;
        }

        const linkPath = new URL(href, window.location.href).pathname;

        if (linkPath === currentPath) {
            link.classList.add("active");
            link.setAttribute("aria-current", "page");
        }
    });
}

/* 5. Footer Year */
function initializeFooterYear() {
    const yearElements = document.querySelectorAll("#currentYear");

    yearElements.forEach(element => {
        element.textContent = new Date().getFullYear();
    });
}

/* 6. Optional Form Validation */
function initializeRequiredFieldValidation() {
    const forms = document.querySelectorAll("form[data-layercare-validate]");

    forms.forEach(form => {
        form.addEventListener("submit", event => {
            if (!form.checkValidity()) {
                event.preventDefault();
                form.reportValidity();
            }
        });
    });
}

/* 7. Optional Delete Confirmation */
function initializeDeleteConfirmation() {
    document.addEventListener("click", event => {
        const button = event.target.closest("[data-confirm-delete]");

        if (!button) {
            return;
        }

        const message = button.dataset.confirmDelete ||
            "Are you sure you want to delete this item?";

        if (!window.confirm(message)) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }
    }, true);
}

/* 8. Initialize Shared Features */
function initializeLayerCare() {
    initializeNavigation();
    initializeFooterYear();
    initializeRequiredFieldValidation();
    initializeDeleteConfirmation();

    console.info(
        `${LayerCare.name} frontend initialized. Version ${LayerCare.version}`
    );
}

function setActiveNavigation() {
    const currentPage = window.location.pathname
        .split("/")
        .filter(Boolean)
        .pop() || "index.html";

    document.querySelectorAll(".nav-links a[data-page]").forEach((link) => {
        const isActive = link.dataset.page === currentPage;

        link.classList.toggle("active", isActive);

        if (isActive) {
            link.setAttribute("aria-current", "page");
        } else {
            link.removeAttribute("aria-current");
        }
    });
}

document.addEventListener("DOMContentLoaded", setActiveNavigation);

/* 9. Make Helpers Available to Other Scripts */
window.LayerCare = LayerCare;
window.LCUtils = LCUtils;
window.LCStorage = LCStorage;

/* 10. Start the Application */
if (document.readyState === "loading") {
    document.addEventListener(
        "DOMContentLoaded",
        initializeLayerCare
    );
} else {
    initializeLayerCare();
}



