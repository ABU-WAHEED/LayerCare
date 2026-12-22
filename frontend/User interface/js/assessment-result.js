
document.addEventListener("DOMContentLoaded", async () => {
  const params = new URLSearchParams(window.location.search);
  const assessmentId = params.get("assessment_id");

  const loading = document.getElementById("result-loading");
  const content = document.getElementById("result-content");
  const errorPanel = document.getElementById("result-error");
  const errorText = document.getElementById("result-error-text");

  const evidenceList = document.getElementById("evidence-list");
  const recommendationsList = document.getElementById("recommendations");

  document.getElementById("current-year").textContent =
      new Date().getFullYear();

  document.getElementById("print-result")?.addEventListener(
      "click",
      () => window.print()
  );

  /* =====================================================
     GENERAL HELPERS
  ====================================================== */

  const setText = (id, value) => {
      const element = document.getElementById(id);

      if (!element) return;

      element.textContent =
          value === null || value === undefined || value === ""
              ? "—"
              : String(value);
  };

  const safeArray = value =>
      Array.isArray(value) ? value : [];

  const normalise = value =>
      String(value ?? "")
          .trim()
          .toLowerCase();

  const normaliseCode = value =>
      normalise(value).replace(/[^a-z0-9_]/g, "");

  const formatDate = value => {
      if (!value) return "Not recorded";

      const datePart = String(value).split(" ")[0];
      const date = new Date(`${datePart}T00:00:00`);

      if (Number.isNaN(date.getTime())) {
          return String(value);
      }

      return date.toLocaleDateString("en-GB");
  };

  const formatAnswer = value => {
      if (value === true) return "Yes";
      if (value === false) return "No";

      if (Array.isArray(value)) {
          return value.map(formatAnswer).join(", ");
      }

      if (value === null || value === undefined || value === "") {
          return "Not recorded";
      }

      const labels = {
          yes: "Yes",
          no: "No",
          not_sure: "Not sure",
          unknown: "Unknown",
          fully_vaccinated: "Fully vaccinated",
          partially_vaccinated: "Partially vaccinated",
          not_vaccinated: "Not vaccinated",
          one_to_two_weeks: "1–2 weeks",
          "1_to_2_weeks": "1–2 weeks",
          "3_to_6_weeks": "3–6 weeks",
          "7_to_8_weeks": "7–8 weeks",
          "9_to_14_weeks": "9–14 weeks",
          "15_to_20_weeks": "15–20 weeks",
          above_20_weeks: "Above 20 weeks"
      };

      const key = normalise(value);

      if (labels[key]) return labels[key];

      return String(value).replaceAll("_", " ");
  };

  const isYes = value => {
      return value === true ||
          normalise(value) === "yes";
  };

  /* =====================================================
     EVIDENCE DISPLAY
  ====================================================== */

  const addEvidence = (
      title,
      description,
      state = "Recorded",
      imageUrl = null,
      imageAlt = ""
  ) => {
      if (!evidenceList) return;

      const article = document.createElement("article");
      article.className = "evidence-item";

      const body = document.createElement("div");
      body.className = "evidence-information";

      const heading = document.createElement("h3");
      heading.textContent = title;

      const paragraph = document.createElement("p");
      paragraph.textContent = description;

      body.append(heading, paragraph);

      if (imageUrl) {
          const image = document.createElement("img");

          image.className = "result-evidence-image";
          image.src = imageUrl;
          image.alt = imageAlt || title;
          image.loading = "lazy";

          image.addEventListener("error", () => {
              image.remove();
          });

          body.appendChild(image);
      }

      const indicator = document.createElement("span");
      indicator.className = "evidence-indicator";
      indicator.textContent = state;

      if (normalise(state).includes("not applicable")) {
          indicator.classList.add("unavailable");
      } else if (
          normalise(state).includes("not recorded") ||
          normalise(state).includes("reviewed")
      ) {
          indicator.classList.add("warning");
      }

      article.append(body, indicator);
      evidenceList.appendChild(article);
  };

  /* =====================================================
     PRELIMINARY ANSWERS
  ====================================================== */

  const buildAnswerMap = (preliminaryAnswers, followUpAnswers) => {
      const map = {};

      // Preliminary answers are returned separately by the
      // assessment workflow results endpoint.
      if (
          preliminaryAnswers &&
          !Array.isArray(preliminaryAnswers) &&
          typeof preliminaryAnswers === "object"
      ) {
          Object.entries(preliminaryAnswers).forEach(([key, value]) => {
              map[key] = value;
          });
      }

      if (Array.isArray(preliminaryAnswers)) {
          preliminaryAnswers.forEach(item => {
              const code =
                  item.question_code ||
                  item.question_code_snapshot ||
                  item.code;

              if (code) {
                  map[code] =
                      item.answer ?? item.answer_value ?? item.value;
              }
          });
      }

      // Follow-up answers are kept separately and added
      // without overwriting preliminary answers.
      safeArray(followUpAnswers).forEach(item => {
          const code =
              item.question_code_snapshot ||
              item.question_code ||
              item.code;

          if (code) {
              map[code] =
                  item.answer ?? item.answer_value ?? item.value;
          }
      });

      return map;
  };

  /* =====================================================
     DISEASE INFORMATION
  ====================================================== */

  const diseaseNames = {
      newcastle_disease: "Newcastle Disease",
      newcastle: "Newcastle Disease",
      salmonellosis: "Salmonellosis",
      salmonella: "Salmonellosis",
      gumboro: "Gumboro Disease",
      fowl_cholera: "Fowl Cholera",
      coccidiosis: "Coccidiosis"
  };

  const getDiseaseName = code => {
      const key = normalise(code);

      return diseaseNames[key] ||
          String(code || "Unknown disease")
              .replaceAll("_", " ")
              .replace(/\b\w/g, char => char.toUpperCase());
  };

  const getDiseaseCode = item =>
      item?.disease_code ||
      item?.code ||
      item?.disease ||
      "";

  const getResultStatus = item =>
      normalise(
          item?.status ||
          item?.result_status ||
          item?.assessment_status
      );

  const getSuspiciousResult = results => {
      return results.find(item =>
          ["suspected", "suspicious"].includes(getResultStatus(item))
      );
  };

  const getFinalDisease = (data, assessment, results) => {
      const finalDisease =
          data.final_disease ||
          assessment.final_disease ||
          data.assessment_answers?.final_disease;

      if (
          finalDisease &&
          normalise(finalDisease) !== "inconclusive"
      ) {
          const matchingResult = results.find(item =>
              normalise(getDiseaseCode(item)) === normalise(finalDisease)
          );

          if (matchingResult) return matchingResult;

          return {
              disease_code: finalDisease,
              disease_name: getDiseaseName(finalDisease),
              status: "suspected"
          };
      }

      return getSuspiciousResult(results);
  };

  /* =====================================================
     DROPPINGS PREDICTION
  ====================================================== */

  const getPredictionClass = prediction => {
      if (!prediction) return "";

      return (
          prediction.predicted_class ||
          prediction.class_name ||
          prediction.prediction ||
          prediction.class ||
          ""
      );
  };

  const getPredictionConfidence = prediction => {
      if (!prediction) return null;

      let confidence =
          prediction.confidence ??
          prediction.prediction_confidence;

      if (confidence === null || confidence === undefined) {
          return null;
      }

      confidence = Number(confidence);

      if (!Number.isFinite(confidence)) {
          return null;
      }

      // The model may return confidence as 0–1 or 0–100.
      if (confidence >= 0 && confidence <= 1) {
          confidence *= 100;
      }

      return `${confidence.toFixed(2)}%`;
  };

  const supportedDroppingsClasses = {
      coccidiosis: "Coccidiosis",
      newcastle: "Newcastle Disease",
      salmonella: "Salmonellosis"
  };

  const getSupportedDroppingsDisease = predictedClass => {
      const key = normalise(predictedClass)
          .replace(/[^a-z]/g, "");

      return supportedDroppingsClasses[key] || null;
  };

  const getImageUrl = filePath => {
      if (!filePath) return null;

      const path = String(filePath).replaceAll("\\", "/");

      if (/^https?:\/\//i.test(path)) {
          return path;
      }

      if (path.startsWith("/")) {
          return path;
      }

      // Avoid creating /uploads/uploads/... when the
      // backend already returns an uploads-relative path.
      const uploadsIndex = path.toLowerCase().indexOf("uploads/");

      if (uploadsIndex !== -1) {
          return "/" + path.substring(uploadsIndex)
              .split("/")
              .map((part, index) =>
                  index === 0 ? part : encodeURIComponent(part)
              )
              .join("/");
      }

      return "/uploads/" +
          path.split("/")
              .map(encodeURIComponent)
              .join("/");
  };

  /* =====================================================
     RECOMMENDATIONS
  ====================================================== */

  const displayRecommendations = () => {
      if (!recommendationsList) return;

      recommendationsList.replaceChildren();

      const recommendations = [
          "Separate visibly sick birds where practical and reduce unnecessary movement between flocks.",
          "Provide clean drinking water, adequate feed and good ventilation; maintain clean, dry litter.",
          "Record new signs, deaths and changes in feed or water consumption.",
          "Contact a qualified poultry veterinarian promptly for examination and appropriate laboratory testing."
      ];

      recommendations.forEach(text => {
          const item = document.createElement("li");
          item.textContent = text;
          recommendationsList.appendChild(item);
      });
  };

  /* =====================================================
     LOAD ASSESSMENT RESULTS
  ====================================================== */

  try {
      if (!assessmentId || !/^\d+$/.test(assessmentId)) {
          throw new Error(
              "A valid assessment reference was not provided."
          );
      }

      const response = await fetch(
          `/api/assess/workflow/${encodeURIComponent(assessmentId)}/results`,
          {
              method: "GET",
              credentials: "same-origin"
          }
      );

      const payload = await response.json();

      if (!response.ok || payload.status !== "success") {
          throw new Error(
              payload.message ||
              "Unable to retrieve this assessment."
          );
      }

      const data = payload.data || {};

      const assessment = data.assessment || {};
      const results = safeArray(data.results);
      const predictions = safeArray(data.predictions);
      const answers = safeArray(data.answers);
      const images = safeArray(data.images);

      const preliminaryAnswers =
          data.preliminary_answers || {};

      const answerMap = buildAnswerMap(
          preliminaryAnswers,
          answers
      );

      /* ---------------------------------------------
         ASSESSMENT STATISTICS
      ---------------------------------------------- */

      setText("assessment-id", assessment.id || assessmentId);

      setText(
          "assessment-date",
          formatDate(assessment.assessment_date)
      );

      setText("total-birds", assessment.total_birds);
      setText("affected-birds", assessment.affected_birds);
      setText("dead-birds", assessment.deaths);

      /* ---------------------------------------------
         FINAL DISEASE RESULT
      ---------------------------------------------- */

      const primaryTitle =
          document.getElementById("primary-disease");

      const primaryExplanation =
          document.getElementById("primary-explanation");

      const statusBadge =
          document.getElementById("result-status");

      const resultCard =
          document.getElementById("primary-result-card");

      const symbol =
          document.getElementById("result-symbol");

      const caveat =
          document.getElementById("result-caveat");

      const suspected = getFinalDisease(
          data,
          assessment,
          results
      );

      const isInconclusive = !suspected;

      if (resultCard) {
          resultCard.classList.remove("inconclusive");
      }

      if (isInconclusive) {
          primaryTitle.textContent = "Inconclusive";

          primaryExplanation.textContent =
              "No single disease was sufficiently distinguished by the reported characteristic signs and available supporting evidence.";

          statusBadge.textContent = "Inconclusive";
          statusBadge.className =
              "status-badge status-warning";

          symbol.textContent = "?";

          resultCard?.classList.add("inconclusive");
      } else {
          const diseaseCode = getDiseaseCode(suspected);

          primaryTitle.textContent =
              suspected.disease_name ||
              getDiseaseName(diseaseCode);

          primaryExplanation.textContent =
              assessment.overall_conclusion ||
              suspected.explanation ||
              suspected.conclusion ||
              `LayerCare identified suspicious evidence for ${getDiseaseName(diseaseCode)}. Veterinary examination is recommended.`;

          statusBadge.textContent = "Suspicious finding";
          statusBadge.className =
              "status-badge status-warning";

          symbol.textContent = "!";
      }

      if (caveat) {
          caveat.textContent =
              "This is preliminary decision support, not a confirmed veterinary diagnosis. Consult a poultry veterinarian for examination and laboratory testing.";
      }

      /* ---------------------------------------------
         PRELIMINARY FARM AND FLOCK INFORMATION
      ---------------------------------------------- */

      const ageLabels = {
          "1_to_2_weeks": "1–2 weeks",
          "3_to_6_weeks": "3–6 weeks",
          "7_to_8_weeks": "7–8 weeks",
          "9_to_14_weeks": "9–14 weeks",
          "15_to_20_weeks": "15–20 weeks",
          "above_20_weeks": "Above 20 weeks",
          "unknown": "Not sure"
      };

      const vaccinationLabels = {
          fully_vaccinated: "Fully vaccinated",
          partially_vaccinated: "Partially vaccinated",
          not_vaccinated: "Not vaccinated",
          unknown: "Unknown"
      };

      const ageValue = answerMap.bird_age_group;
      const vaccinationValue = answerMap.vaccination_status;

      const age =
          ageLabels[normalise(ageValue)] ||
          formatAnswer(ageValue);

      const vaccination =
          vaccinationLabels[normalise(vaccinationValue)] ||
          formatAnswer(vaccinationValue);

      const flockName =
          assessment.flock_name ||
          assessment.flock?.name ||
          (assessment.flock_id ? `Flock ${assessment.flock_id}` : "Other / not linked");

      const farmName =
          assessment.farm_name ||
          assessment.farm?.name ||
          "Not recorded";

      addEvidence(
          "Farm and flock information",
          `Farm: ${farmName}. Flock: ${flockName}. Age group: ${age}. Vaccination status: ${vaccination}. Total birds: ${assessment.total_birds ?? "Not recorded"}.`
      );

      /* ---------------------------------------------
         VACCINATION HISTORY
      ---------------------------------------------- */

      const vaccinesReceived =
          answerMap.vaccines_received ??
          assessment.vaccination_history;

      if (
          vaccinesReceived !== undefined &&
          vaccinesReceived !== null &&
          vaccinesReceived !== ""
      ) {
          addEvidence(
              "Vaccination history",
              `Vaccines reported: ${formatAnswer(vaccinesReceived)}.`
          );
      }

      const lastVaccinationDate =
          answerMap.last_vaccination_date ||
          assessment.last_vaccination_date;

      if (lastVaccinationDate) {
          addEvidence(
              "Last vaccination date",
              formatDate(lastVaccinationDate)
          );
      }

      /* ---------------------------------------------
         FOLLOW-UP CLINICAL SIGNS
      ---------------------------------------------- */

      evidenceList.replaceChildren();

      // Re-add the farm and flock information after clearing
      // the list, then add the clinical evidence.
      addEvidence(
          "Farm and flock information",
          `Farm: ${farmName}. Flock: ${flockName}. Age group: ${age}. Vaccination status: ${vaccination}. Total birds: ${assessment.total_birds ?? "Not recorded"}.`
      );

      if (
          vaccinesReceived !== undefined &&
          vaccinesReceived !== null &&
          vaccinesReceived !== ""
      ) {
          addEvidence(
              "Vaccination history",
              `Vaccines reported: ${formatAnswer(vaccinesReceived)}.`
          );
      }

      if (lastVaccinationDate) {
          addEvidence(
              "Last vaccination date",
              formatDate(lastVaccinationDate)
          );
      }

      if (suspected) {
          const diseaseCode = getDiseaseCode(suspected);

          const prefixByDisease = {
              newcastle_disease: "ncd",
              salmonellosis: "salmonella",
              gumboro: "gumboro",
              fowl_cholera: "cholera",
              coccidiosis: "cocci"
          };

          const prefix =
              prefixByDisease[diseaseCode] ||
              prefixByDisease[normalise(diseaseCode)];

          const getPositiveTexts = type => {
              return answers
                  .filter(answer => {
                      const code = normaliseCode(
                          answer.question_code_snapshot ||
                          answer.question_code ||
                          answer.code
                      );

                      return (
                          code.startsWith(`${type}_${prefix}_`) &&
                          isYes(
                              answer.answer ??
                              answer.answer_value ??
                              answer.value
                          )
                      );
                  })
                  .map(answer =>
                      answer.question_text_snapshot ||
                      answer.question_text ||
                      answer.question_code_snapshot ||
                      answer.question_code
                  )
                  .filter(Boolean);
          };

          const characteristicTexts =
              prefix ? getPositiveTexts("char") : [];

          const supportingTexts =
              prefix ? getPositiveTexts("support") : [];

          addEvidence(
              "Characteristic signs reported",
              characteristicTexts.length
                  ? characteristicTexts.join("; ")
                  : "No positive characteristic signs were recorded."
          );

          addEvidence(
              "Supporting symptoms reported",
              supportingTexts.length
                  ? supportingTexts.join("; ")
                  : "No supporting symptoms were recorded as positive."
          );

          const diseaseEvidence =
              suspected.evidence ||
              data.disease_evidence?.[diseaseCode];

          if (
              diseaseEvidence &&
              typeof diseaseEvidence === "object"
          ) {
              addEvidence(
                  "Age suitability",
                  `The recorded age group is ${age}. Age suitability: ${
                      diseaseEvidence.age_suitable === true
                          ? "Within the configured range."
                          : diseaseEvidence.age_suitable === false
                              ? "Outside the configured range."
                              : "Not established."
                  }`
              );
          }
      } else {
          addEvidence(
              "Farmer-reported clinical signs",
              "No single suspicious disease was selected from the reported characteristic signs. Supporting symptoms alone do not establish suspicion.",
              "Reviewed"
          );
      }

      /* ---------------------------------------------
         DROPPINGS IMAGE ANALYSIS
      ---------------------------------------------- */

      const droppingsPrediction = predictions.find(
          prediction =>
              normalise(prediction.model_type) === "droppings"
      );

      const droppingsImage = images.find(
          image =>
              normalise(image.image_type) === "droppings"
      );

      const predictedClass =
          getPredictionClass(droppingsPrediction);

      const supportedDisease =
          getSupportedDroppingsDisease(predictedClass);

      // Only display droppings image analysis when the
      // CNN predicts one of its supported disease classes.
      if (supportedDisease && droppingsPrediction) {
          const confidence =
              getPredictionConfidence(droppingsPrediction);

          const confidenceText = confidence
              ? ` Confidence: ${confidence}.`
              : "";

          const description =
              `CNN prediction: ${supportedDisease}.${confidenceText} This is supporting evidence only and is not a confirmed diagnosis.`;

          const imageUrl = droppingsImage
              ? getImageUrl(droppingsImage.file_path)
              : null;

          addEvidence(
              "Droppings Image Analysis",
              description,
              imageUrl ? "Image analysed" : "Image recorded",
              imageUrl,
              "Uploaded droppings sample"
          );
      } else {
          addEvidence(
              "Droppings Image Analysis",
              "Not applicable. The model did not predict one of the supported disease classes for this assessment.",
              "Not applicable"
          );
      }

      /* ---------------------------------------------
         RECOMMENDATIONS
      ---------------------------------------------- */

      displayRecommendations();

      /* ---------------------------------------------
         SHOW RESULT
      ---------------------------------------------- */

      loading.hidden = true;
      content.hidden = false;

  } catch (error) {
      console.error("Assessment result loading error:", error);

      loading.hidden = true;

      errorText.textContent =
          error.message ||
          "An unexpected error occurred while loading the assessment.";

      errorPanel.hidden = false;
  }
});
