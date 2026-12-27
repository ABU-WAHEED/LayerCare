document.addEventListener("DOMContentLoaded", () => {

    // ========================================================
    // ELEMENTS
    // ========================================================

    const form = document.getElementById("login-form");
    const message = document.getElementById("login-message");
    const loginButton = document.getElementById("login-button");


    // ========================================================
    // FOOTER YEAR
    // ========================================================

    const currentYear = document.getElementById("current-year");

    if (currentYear) {
        currentYear.textContent = new Date().getFullYear();
    }


    // ========================================================
    // LOGIN FORM
    // ========================================================

    if (!form) return;

    form.addEventListener("submit", async event => {

        event.preventDefault();

        message.textContent = "";
        message.style.color = "";

        const payload = {
            email: document.getElementById("email").value.trim(),
            password: document.getElementById("password").value
        };


        // ====================================================
        // VALIDATION
        // ====================================================

        if (!payload.email || !payload.password) {

            message.style.color = "#b42318";
            message.textContent =
                "Please enter your email address and password.";

            return;
        }


        // ====================================================
        // LOADING STATE
        // ====================================================

        loginButton.disabled = true;
        loginButton.textContent = "Logging in...";

        message.style.color = "#16845b";
        message.textContent = "Authenticating your account...";


        try {

            // =================================================
            // LOGIN API REQUEST
            // =================================================

            const response = await fetch("/api/auth/login", {

                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                credentials: "same-origin",

                body: JSON.stringify(payload)

            });


            const result = await response.json();


            // =================================================
            // HANDLE FAILED LOGIN
            // =================================================

            if (!response.ok || result.status !== "success") {

                throw new Error(
                    result.message || "Login failed. Please try again."
                );

            }


            // =================================================
            // STORE USER INFORMATION
            // =================================================

            if (result.data) {

                localStorage.setItem(
                    "layercareUser",
                    JSON.stringify(result.data)
                );

            }


            // =================================================
            // LOGIN SUCCESS
            // =================================================

            message.style.color = "#16845b";

            message.textContent =
                "Login successful! Redirecting to dashboard...";

            loginButton.textContent = "Login Successful";


            // =================================================
            // REDIRECT TO FARMER DASHBOARD
            // =================================================

            setTimeout(() => {

                window.location.href = "dashboard.html";

            }, 1000);


        } catch (error) {

            console.error("Login error:", error);

            message.style.color = "#b42318";
            message.textContent =
                error.message || "Network error. Please try again.";

            loginButton.disabled = false;
            loginButton.textContent = "Login";

        }

    });

});