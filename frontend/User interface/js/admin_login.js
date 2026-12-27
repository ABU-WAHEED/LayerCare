
document.addEventListener("DOMContentLoaded", () => {

    const form = document.getElementById("admin-login-form");
    const emailInput = document.getElementById("admin-email");
    const passwordInput = document.getElementById("admin-password");
    const loginButton = document.getElementById("admin-login-button");
    const message = document.getElementById("admin-login-message");

    if (!form || !emailInput || !passwordInput || !loginButton || !message) {
        console.error("Administrator login elements could not be found.");
        return;
    }

    // ========================================================
    // CHECK EXISTING ADMINISTRATOR SESSION
    // ========================================================

    async function checkExistingSession() {

        loginButton.disabled = true;
        loginButton.textContent = "Checking session...";

        try {
            const response = await fetch("/api/admin/session", {
                method: "GET",
                credentials: "same-origin"
            });

            if (response.status === 401) {
                // No valid administrator session.
                loginButton.disabled = false;
                loginButton.textContent = "Login as Administrator";
                return;
            }

            const result = await response.json();

            if (!response.ok) {
                throw new Error(
                    result.message || "Unable to verify administrator session."
                );
            }

            if (
                result.status === "success" &&
                result.authenticated === true &&
                result.data?.role === "admin"
            ) {
                message.style.color = "#16845b";
                message.textContent =
                    "You are already logged in. Redirecting...";

                window.location.replace("admin_dashboard.html");
                return;
            }

            throw new Error("Unexpected administrator session response.");

        } catch (error) {

            console.error("Session verification failed:", error);

            message.style.color = "#b42318";
            message.textContent =
                "Unable to verify your session. You can try logging in again.";

            loginButton.disabled = false;
            loginButton.textContent = "Login as Administrator";
        }
    }


    // ========================================================
    // ADMINISTRATOR LOGIN
    // ========================================================

    form.addEventListener("submit", async (event) => {

        event.preventDefault();

        const email = emailInput.value.trim();
        const password = passwordInput.value;

        if (!email || !password) {
            message.style.color = "#b42318";
            message.textContent =
                "Please enter your email and password.";
            return;
        }

        loginButton.disabled = true;
        loginButton.textContent = "Logging in...";

        message.style.color = "#667085";
        message.textContent =
            "Verifying administrator credentials...";

        try {
            const response = await fetch("/api/admin/login", {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    email: email,
                    password: password
                })
            });

            const result = await response.json();

            if (!response.ok) {
                throw new Error(
                    result.message || "Administrator login failed."
                );
            }

            if (
                result.status !== "success" ||
                !result.data ||
                result.data.role !== "admin"
            ) {
                throw new Error(
                    "Invalid administrator login response."
                );
            }

            message.style.color = "#16845b";
            message.textContent =
                "Login successful! Redirecting to dashboard...";

            passwordInput.value = "";

            window.location.replace("admin_dashboard.html");

        } catch (error) {

            message.style.color = "#b42318";
            message.textContent =
                error.message || "Unable to connect to the server.";

            loginButton.disabled = false;
            loginButton.textContent = "Login as Administrator";
        }
    });


    // Check the session whenever the login page opens.
    checkExistingSession();

});
