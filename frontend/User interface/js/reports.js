"use strict";

document.addEventListener("DOMContentLoaded", () => {

    const API_URL = "/api/reports";

    const $ = id => document.getElementById(id);

    let farmRecords = [];
    let vaccinations = [];
    let assessments = [];
    let flocks = [];

    let loading = false;
    let exporting = false;

    const activityTypes = [
        "Egg Production",
        "Mortality",
        "Feed Consumption",
        "Expense",
        "Sales",
        "Medication",
        "Water Consumption",
        "Vaccination",
        "Cleaning",
        "Other"
    ];

    const printClasses = {
        all: null,
        farm_activities: "print-farm-activities",
        financial: "print-financial-report",
        vaccinations: "print-vaccination-history",
        assessments: "print-assessment-history"
    };

    $("currentYear").textContent = new Date().getFullYear();

    // -------------------------------------------------
    // HELPERS
    // -------------------------------------------------

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, char => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[char]);
    }

    function number(value, digits = 2) {
        return new Intl.NumberFormat("en-NG", {
            maximumFractionDigits: digits
        }).format(Number(value) || 0);
    }

    function currency(value) {
        return new Intl.NumberFormat("en-NG", {
            style: "currency",
            currency: "NGN",
            maximumFractionDigits: 2
        }).format(Number(value) || 0);
    }

    function totalValue(record) {

        if (record.total_amount !== undefined) {
            return Number(record.total_amount) || 0;
        }

        return (
            (Number(record.quantity) || 0) *
            (Number(record.amount) || 0)
        );
    }

    function showError(message) {
        $("reportError").textContent = message;
        $("reportError").hidden = false;
    }

    function clearError() {
        $("reportError").hidden = true;
        $("reportError").textContent = "";
    }

    function formatDate(value) {
        if (!value) return "—";

        const datePart = String(value).slice(0, 10);
        const parts = datePart.split("-");

        if (parts.length !== 3) return String(value);

        return `${parts[2]}/${parts[1]}/${parts[0]}`;
    }

    function dateSortValue(value) {
        const parsed = Date.parse(value || "");
        return Number.isNaN(parsed) ? 0 : parsed;
    }

    // -------------------------------------------------
    // FILTERS
    // -------------------------------------------------

    function validateDates() {

        const start = $("startDate").value;
        const end = $("endDate").value;

        if (start && end && start > end) {
            $("filterError").textContent =
                "Start date cannot be later than end date.";

            $("filterError").hidden = false;
            return false;
        }

        $("filterError").hidden = true;
        return true;
    }

    function getQueryString(includeActivity = true) {

        const params = new URLSearchParams();

        const start = $("startDate").value;
        const end = $("endDate").value;
        const flock = $("flockFilter").value;
        const activity = $("activityFilter").value;

        if (start) params.set("start_date", start);
        if (end) params.set("end_date", end);

        if (flock && flock !== "all") {
            params.set("flock_id", flock);
        }

        if (
            includeActivity &&
            activity &&
            activity !== "all"
        ) {
            params.set("activity", activity);
        }

        return params.toString();
    }

    // -------------------------------------------------
    // LOAD REPORT
    // -------------------------------------------------

    async function loadReport() {

        if (loading || !validateDates()) return;

        loading = true;
        clearError();

        $("reportLoading").hidden = false;
        $("applyFiltersBtn").disabled = true;

        try {

            const query = getQueryString();

            const response = await fetch(
                `${API_URL}${query ? `?${query}` : ""}`,
                {
                    method: "GET",
                    headers: {
                        Accept: "application/json"
                    },
                    credentials: "same-origin"
                }
            );

            if (response.status === 401) {
                window.location.href = "login.html";
                return;
            }

            const payload = await response.json();

            if (!response.ok || payload.status !== "success") {
                throw new Error(
                    payload.message || "Could not load report data."
                );
            }

            const data = payload.data || {};

            farmRecords = Array.isArray(data.farm_records)
                ? data.farm_records : [];

            vaccinations = Array.isArray(data.vaccinations)
                ? data.vaccinations : [];

            assessments = Array.isArray(data.assessments)
                ? data.assessments : [];

            flocks = Array.isArray(data.flocks)
                ? data.flocks : [];

            populateFlockOptions();
            renderReport();

        } catch (error) {

            console.error(error);

            showError(
                error.message ||
                "An unexpected error occurred while loading the report."
            );

        } finally {

            loading = false;

            $("reportLoading").hidden = true;
            $("applyFiltersBtn").disabled = false;
        }
    }

    // -------------------------------------------------
    // FILTER OPTIONS
    // -------------------------------------------------

    function populateFlockOptions() {

        const select = $("flockFilter");
        const selected = select.value || "all";

        select.innerHTML =
            '<option value="all">All Flocks</option>' +

            flocks.map(flock => `
                <option value="${escapeHTML(flock.id)}">
                    ${escapeHTML(flock.name)}
                </option>
            `).join("");

        if ([...select.options].some(option =>
            option.value === selected
        )) {
            select.value = selected;
        }

        const activitySelect = $("activityFilter");
        const oldActivity = activitySelect.value || "all";

        activitySelect.innerHTML =
            '<option value="all">All Record Types</option>' +

            activityTypes.map(type => `
                <option value="${escapeHTML(type)}">
                    ${escapeHTML(type)}
                </option>
            `).join("");

        if ([...activitySelect.options].some(option =>
            option.value === oldActivity
        )) {
            activitySelect.value = oldActivity;
        }
    }

    // -------------------------------------------------
    // FARM RECORD FILTER
    // -------------------------------------------------

    function getDetailsRecords() {

        const type = $("activityFilter").value;

        if (type === "all") return farmRecords;

        return farmRecords.filter(record =>
            record.activity === type
        );
    }

    // -------------------------------------------------
    // FLOCK GROUPING AND CHRONOLOGICAL ORDER
    // -------------------------------------------------

    function sortRecordsByFlockAndDate(records) {

        return [...records].sort((a, b) => {

            const flockA = String(
                a.flock_name || "Unassigned"
            ).toLowerCase();

            const flockB = String(
                b.flock_name || "Unassigned"
            ).toLowerCase();

            const flockComparison = flockA.localeCompare(flockB);

            if (flockComparison !== 0) {
                return flockComparison;
            }

            const dateDifference =
                dateSortValue(a.date) - dateSortValue(b.date);

            if (dateDifference !== 0) {
                return dateDifference;
            }

            return Number(a.id || 0) - Number(b.id || 0);
        });
    }

    function groupRecordsByFlock(records) {

        const sorted = sortRecordsByFlockAndDate(records);
        const groups = new Map();

        sorted.forEach(record => {

            const flockName = record.flock_name || "Unassigned";

            if (!groups.has(flockName)) {
                groups.set(flockName, []);
            }

            groups.get(flockName).push(record);
        });

        return groups;
    }

    // -------------------------------------------------
    // FEED TOTALS BY UNIT
    // -------------------------------------------------

    function feedTotalsByUnit(records) {

        const totals = new Map();

        records
            .filter(record =>
                record.activity === "Feed Consumption"
            )
            .forEach(record => {

                const unit =
                    String(record.unit || "Unspecified").trim();

                totals.set(
                    unit,
                    (totals.get(unit) || 0) +
                    (Number(record.quantity) || 0)
                );
            });

        return [...totals.entries()]
            .sort((a, b) => a[0].localeCompare(b[0]));
    }

    // -------------------------------------------------
    // PERIOD LABEL
    // -------------------------------------------------

    function updatePeriodLabel() {

        const start = $("startDate").value;
        const end = $("endDate").value;
        const flockId = $("flockFilter").value;

        const flockName = flockId === "all"
            ? "All flocks"
            : (
                flocks.find(f =>
                    String(f.id) === flockId
                )?.name || "Selected flock"
            );

        const dateLabel = start || end
            ? `${start || "Earliest record"} to ${end || "Latest record"}`
            : "All available dates";

        $("reportPeriod").textContent =
            `${dateLabel} · ${flockName}`;
    }

    // -------------------------------------------------
    // MAIN REPORT RENDERING
    // -------------------------------------------------

    function renderReport() {

        /*
         * Date and flock filters are applied by the backend.
         * Activity filter only affects Farm Record History.
         */

        const eggs = farmRecords
            .filter(r => r.activity === "Egg Production")
            .reduce((sum, r) =>
                sum + (Number(r.quantity) || 0), 0);

        const mortality = farmRecords
            .filter(r => r.activity === "Mortality")
            .reduce((sum, r) =>
                sum + (Number(r.quantity) || 0), 0);

        const feedTotals = feedTotalsByUnit(farmRecords);

        const expenses = farmRecords
            .filter(r => r.activity === "Expense")
            .reduce((sum, r) =>
                sum + totalValue(r), 0);

        const sales = farmRecords
            .filter(r => r.activity === "Sales")
            .reduce((sum, r) =>
                sum + totalValue(r), 0);

        $("totalEggs").textContent = number(eggs, 0);
        $("totalMortality").textContent = number(mortality, 0);

        $("totalFeed").textContent = feedTotals.length
            ? feedTotals.map(([unit, quantity]) =>
                `${number(quantity)} ${unit}`
            ).join(" · ")
            : "0";

        $("totalExpenses").textContent = currency(expenses);

        $("totalSales").textContent = currency(sales);
        $("financialExpenses").textContent = currency(expenses);
        $("netBalance").textContent = currency(sales - expenses);

        $("vaccinationCount").textContent =
            number(vaccinations.length, 0);

        $("assessmentCount").textContent =
            number(assessments.length, 0);

        $("newcastleCount").textContent =
            number(
                vaccinations.filter(v =>
                    /newcastle/i.test(v.disease || "")
                ).length,
                0
            );

        $("gumboroCount").textContent =
            number(
                vaccinations.filter(v =>
                    /gumboro|infectious bursal/i.test(v.disease || "")
                ).length,
                0
            );

        renderActivityChart(eggs, mortality, feedTotals, farmRecords);
        renderFinancialChart(sales, expenses);
        renderDiseaseChart();

        renderFarmRecordTable(getDetailsRecords());
        renderAssessmentHistory();
        renderVaccinationHistory();

        updatePeriodLabel();
    }

    // -------------------------------------------------
    // ACTIVITY CHART
    // -------------------------------------------------

    function renderActivityChart(
        eggs,
        mortality,
        feedTotals,
        records
    ) {

        const items = [
            {
                label: "Egg production",
                value: eggs,
                unit: "eggs"
            },
            {
                label: "Mortality",
                value: mortality,
                unit: "birds"
            },
            ...feedTotals.map(([unit, value]) => ({
                label: `Feed (${unit})`,
                value,
                unit
            }))
        ];

        const max = Math.max(
            1,
            ...items.map(item => item.value)
        );

        const bars = items.map(item => `
            <div class="bar-row">
                <div class="bar-label">
                    <span>${escapeHTML(item.label)}</span>
                    <strong>
                        ${number(item.value)}
                        ${escapeHTML(item.unit)}
                    </strong>
                </div>

                <div class="bar-track">
                    <span
                        class="bar-fill"
                        style="width:${Math.max(
                            0,
                            item.value / max * 100
                        )}%">
                    </span>
                </div>
            </div>
        `).join("");

        const counts = new Map();

        records.forEach(record => {
            counts.set(
                record.activity,
                (counts.get(record.activity) || 0) + 1
            );
        });

        const activityMix = [...counts.entries()]
            .sort((a, b) => b[1] - a[1]);

        const mix = activityMix.length
            ? `
                <div class="activity-mix">
                    <h4>Record count by activity</h4>

                    ${activityMix.map(([label, count]) => `
                        <span>
                            ${escapeHTML(label)}
                            <b>${count}</b>
                        </span>
                    `).join("")}
                </div>
            `
            : "";

        $("activityChart").innerHTML = bars ||
            '<p class="empty-state">No production or feed records for this period.</p>';

        $("activityChart").insertAdjacentHTML("beforeend", mix);
    }

    // -------------------------------------------------
    // FINANCIAL CHART
    // -------------------------------------------------

    function renderFinancialChart(sales, expenses) {

        const max = Math.max(1, sales, expenses);

        const items = [
            { label: "Sales", value: sales },
            { label: "Expenses", value: expenses }
        ];

        $("financialChart").innerHTML =
            items.map(item => `
                <div class="bar-row">
                    <div class="bar-label">
                        <span>${item.label}</span>
                        <strong>${currency(item.value)}</strong>
                    </div>

                    <div class="bar-track">
                        <span
                            class="bar-fill ${
                                item.label === "Expenses"
                                    ? "bar-expense"
                                    : ""
                            }"
                            style="width:${Math.max(
                                0,
                                item.value / max * 100
                            )}%">
                        </span>
                    </div>
                </div>
            `).join("");
    }

    // -------------------------------------------------
    // DISEASE CHART
    // -------------------------------------------------

    function renderDiseaseChart() {

        const counts = new Map();

        assessments.forEach(assessment => {

            const label =
                assessment.suspected_disease || "Inconclusive";

            counts.set(
                label,
                (counts.get(label) || 0) + 1
            );
        });

        const entries = [...counts.entries()]
            .sort((a, b) => b[1] - a[1]);

        if (!entries.length) {
            $("diseaseChart").innerHTML =
                '<p class="empty-state">No assessment data for this period.</p>';
            return;
        }

        const max = Math.max(
            1,
            ...entries.map(entry => entry[1])
        );

        $("diseaseChart").innerHTML =
            entries.map(([label, count]) => `
                <div class="bar-row">
                    <div class="bar-label">
                        <span>${escapeHTML(label)}</span>
                        <strong>
                            ${number(count, 0)}
                            ${count === 1 ? "assessment" : "assessments"}
                        </strong>
                    </div>

                    <div class="bar-track">
                        <span
                            class="bar-fill"
                            style="width:${count / max * 100}%">
                        </span>
                    </div>
                </div>
            `).join("");
    }

    // -------------------------------------------------
    // FARM RECORD HISTORY
    // GROUPED BY FLOCK, OLDEST RECORD FIRST
    // -------------------------------------------------

    function renderFarmRecordTable(records) {

        $("recordCount").textContent =
            `${records.length} ${
                records.length === 1 ? "record" : "records"
            }`;

        $("reportDescription").textContent =
            `${records.length} farm record(s) match the current filters.`;

        const body = $("reportTableBody");

        if (!records.length) {
            body.innerHTML = `
                <tr>
                    <td colspan="7" class="empty-state">
                        No farm records match the selected filters.
                    </td>
                </tr>
            `;
            return;
        }

        const groups = groupRecordsByFlock(records);
        let html = "";

        groups.forEach((flockRecords, flockName) => {

            html += `
                <tr class="flock-group-row">
                    <td colspan="7">
                        <strong>${escapeHTML(flockName)}</strong>
                        <span>
                            ${flockRecords.length}
                            ${flockRecords.length === 1 ? "record" : "records"}
                        </span>
                    </td>
                </tr>
            `;

            html += flockRecords.map(record => `
                <tr>
                    <td>${escapeHTML(formatDate(record.date))}</td>

                    <td>${escapeHTML(record.flock_name || "Unassigned")}</td>

                    <td>${escapeHTML(record.activity)}</td>

                    <td>
                        ${number(record.quantity)}
                        ${escapeHTML(record.unit || "")}
                    </td>

                    <td>${currency(record.amount)}</td>

                    <td>${currency(totalValue(record))}</td>

                    <td>
                        ${escapeHTML(
                            record.description ||
                            record.notes ||
                            "—"
                        )}
                    </td>
                </tr>
            `).join("");
        });

        body.innerHTML = html;
    }

    // -------------------------------------------------
    // ASSESSMENT HISTORY
    // -------------------------------------------------

    function renderAssessmentHistory() {

        const body = $("assessmentHistoryBody");

        $("assessmentHistoryCount").textContent =
            `${assessments.length} ${
                assessments.length === 1
                    ? "assessment"
                    : "assessments"
            }`;

        if (!assessments.length) {
            body.innerHTML = `
                <tr>
                    <td colspan="7" class="empty-state">
                        No assessment history for the selected filters.
                    </td>
                </tr>
            `;
            return;
        }

        body.innerHTML = assessments.map(assessment => {

            const result =
                assessment.suspected_disease ||
                "Inconclusive / no single suspected disease";

            const resultUrl =
                `assessment-result.html?assessment_id=${
                    encodeURIComponent(assessment.id)
                }`;

            return `
                <tr>
                    <td>${escapeHTML(formatDate(assessment.date))}</td>

                    <td>
                        ${escapeHTML(
                            assessment.flock_name || "Unassigned"
                        )}
                    </td>

                    <td>${escapeHTML(result)}</td>

                    <td>${number(assessment.total_birds, 0)}</td>

                    <td>${number(assessment.affected_birds, 0)}</td>

                    <td>${number(assessment.deaths, 0)}</td>

                    <td>
                        <a
                            class="table-link no-print"
                            href="${resultUrl}">
                            View Result
                        </a>

                        <span class="print-only">
                            Assessment #${number(assessment.id, 0)}
                        </span>
                    </td>
                </tr>
            `;
        }).join("");
    }

    // -------------------------------------------------
    // VACCINATION HISTORY
    // -------------------------------------------------

    function renderVaccinationHistory() {

        const body = $("vaccinationHistoryBody");

        $("vaccinationHistoryCount").textContent =
            `${vaccinations.length} ${
                vaccinations.length === 1 ? "record" : "records"
            }`;

        if (!vaccinations.length) {
            body.innerHTML = `
                <tr>
                    <td colspan="7" class="empty-state">
                        No vaccination records for the selected filters.
                    </td>
                </tr>
            `;
            return;
        }

        body.innerHTML = vaccinations.map(v => `
            <tr>
                <td>${escapeHTML(formatDate(v.date))}</td>

                <td>${escapeHTML(v.flock_name || "Unassigned")}</td>

                <td>${escapeHTML(v.disease)}</td>

                <td>${escapeHTML(v.vaccine_name)}</td>

                <td>${number(v.birds_vaccinated, 0)}</td>

                <td>
                    ${escapeHTML(v.administration_method || "—")}
                </td>

                <td>${escapeHTML(v.batch_number || "—")}</td>
            </tr>
        `).join("");
    }

    // -------------------------------------------------
    // EXCEL EXPORT
    // -------------------------------------------------

    async function exportExcel() {

        if (exporting || !validateDates()) return;

        exporting = true;
        clearError();

        const button = $("exportReportBtn");
        const originalText = button.textContent;

        button.disabled = true;
        button.textContent = "Preparing Excel…";

        try {

            const category = $("exportReportCategory").value;

            const params = new URLSearchParams(
                getQueryString(false)
            );

            params.set("category", category);

            const response = await fetch(
                `${API_URL}/export.xlsx?${params.toString()}`,
                {
                    method: "GET",
                    credentials: "same-origin"
                }
            );

            if (response.status === 401) {
                window.location.href = "login.html";
                return;
            }

            if (!response.ok) {

                let message = "Could not export the Excel report.";

                try {
                    const errorData = await response.json();
                    message = errorData.message || message;
                } catch (_) {
                    // The server may return a non-JSON error response.
                }

                throw new Error(message);
            }

            const blob = await response.blob();

            if (!blob.size) {
                throw new Error("The Excel export returned an empty file.");
            }

            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");

            const dateStamp = new Date()
                .toISOString()
                .slice(0, 10);

            link.href = url;
            link.download =
                `layercare-${category.replace(/_/g, "-")}-report-${dateStamp}.xlsx`;

            document.body.appendChild(link);
            link.click();
            link.remove();

            URL.revokeObjectURL(url);

        } catch (error) {

            console.error(error);
            showError(
                error.message ||
                "An unexpected error occurred during Excel export."
            );

        } finally {

            exporting = false;
            button.disabled = false;
            button.textContent = originalText;
        }
    }

    // -------------------------------------------------
    // CATEGORY-SPECIFIC PRINTING
    // -------------------------------------------------

    function printReport(category) {

        const className = printClasses[category];

        document.body.classList.remove(
            ...Object.values(printClasses).filter(Boolean)
        );

        if (className) {
            document.body.classList.add(className);
        }

        window.print();
    }

    function cleanupPrintClasses() {

        document.body.classList.remove(
            ...Object.values(printClasses).filter(Boolean)
        );
    }

    window.addEventListener("afterprint", cleanupPrintClasses);

    // -------------------------------------------------
    // EVENT LISTENERS
    // -------------------------------------------------

    $("toggleFiltersBtn").addEventListener("click", () => {

        const panel = $("reportFilterPanel");

        panel.hidden = !panel.hidden;

        $("toggleFiltersBtn").setAttribute(
            "aria-expanded",
            String(!panel.hidden)
        );
    });

    $("reportFilterForm").addEventListener("submit", event => {
        event.preventDefault();
        loadReport();
    });

    $("resetFiltersBtn").addEventListener("click", () => {

        $("startDate").value = "";
        $("endDate").value = "";
        $("flockFilter").value = "all";
        $("activityFilter").value = "all";
        $("filterError").hidden = true;

        loadReport();
    });

    /*
     * Activity filtering affects only the Farm Record History.
     * It does not change summary cards, charts, or health histories.
     */

    $("activityFilter").addEventListener("change", () => {
        renderFarmRecordTable(getDetailsRecords());
    });

    $("printReportBtn").addEventListener("click", () => {
        printReport($("printReportCategory").value);
    });

    $("exportReportBtn").addEventListener("click", exportExcel);

    const printAssessmentButton = $("printAssessmentHistoryBtn");

    if (printAssessmentButton) {
        printAssessmentButton.addEventListener("click", () => {
            printReport("assessments");
        });
    }

    // Initial load

    loadReport();

});