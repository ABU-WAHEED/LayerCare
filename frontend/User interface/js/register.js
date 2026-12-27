
document.addEventListener("DOMContentLoaded", () => {
    const registerForm = document.getElementById("register-form");
    const registerButton = document.getElementById("register-button");
    const registerMessage = document.getElementById("register-message");
    const currentYear = document.getElementById("current-year");

    const API_URL = "/api/auth/register";

    // Display current year
    if (currentYear) {
        currentYear.textContent = new Date().getFullYear();
    }

    if (!registerForm || !registerButton || !registerMessage) {
        console.error("Registration form elements could not be found.");
        return;
    }

    function showMessage(message, type) {
        registerMessage.textContent = message;
        registerMessage.className = `admin-login-message ${type}`;
        registerMessage.style.display = "block";
    }

    function setLoading(isLoading) {
        registerButton.disabled = isLoading;

        if (isLoading) {
            registerButton.textContent = "Creating Account...";
        } else {
            registerButton.textContent = "Create Account";
        }
    }

    registerForm.addEventListener("submit", async (event) => {
        event.preventDefault();

        registerMessage.textContent = "";
        registerMessage.style.display = "none";

        const fullName = document.getElementById("full_name").value.trim();
        const email = document.getElementById("email").value.trim();
        const password = document.getElementById("password").value;
        const farmName = document.getElementById("farm_name").value.trim();
        const phone = document.getElementById("phone").value.trim();

        // Frontend validation
        if (fullName.length < 2) {
            showMessage("Please enter your full name (at least 2 characters).", "error");
            return;
        }

        if (!email) {
            showMessage("Please enter your email address.", "error");
            return;
        }

        if (password.length < 6) {
            showMessage("Password must be at least 6 characters.", "error");
            return;
        }

        const registrationData = {
            full_name: fullName,
            email: email,
            password: password,
            farm_name: farmName,
            phone: phone
        };

        setLoading(true);

        try {
            const response = await fetch(API_URL, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                credentials: "same-origin",
                body: JSON.stringify(registrationData)
            });

            const result = await response.json();

            if (!response.ok || result.status !== "success") {
                showMessage(
                    result.message || "Registration failed. Please try again.",
                    "error"
                );
                return;
            }

            showMessage(
                "Your LayerCare account has been created successfully! You can now log in.",
                "success"
            );

            // Clear the registration form after successful creation
            registerForm.reset();

        } catch (error) {
            console.error("Registration error:", error);

            showMessage(
                "Unable to connect to the server. Please check your internet connection and try again.",
                "error"
            );

        } finally {
            setLoading(false);
        }
    });
});
