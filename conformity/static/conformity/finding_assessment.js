(() => {
    const form = document.querySelector("[data-finding-assessment]");
    if (!form) return;
    const vector = form.elements.cvss_descriptor;
    const score = form.elements.cvss;
    const severity = form.elements.severity;
    if (!vector || !score || !severity) return;

    const readonly = vector.disabled || score.disabled || severity.disabled;
    const clearVector = form.querySelector('[data-clear-assessment="vector"]');
    const clearScore = form.querySelector('[data-clear-assessment="score"]');
    const message = (key, text, locked = false) => {
        const node = form.querySelector('[data-assessment-message="' + key + '"]');
        node.replaceChildren();
        node.hidden = !locked || !text;
        if (!locked || !text) return;
        if (locked) {
            const icon = document.createElement("span");
            icon.className = "bi bi-lock me-1";
            icon.setAttribute("aria-hidden", "true");
            node.append(icon);
        }
        node.append(document.createTextNode(text));
    };
    const classify = n => n >= 9 ? "CRT" : n >= 7 ? "MAJ" :
        n >= 4 ? "MIN" : n > 0 ? "OBS" : "OTHER";

    // Keep the user's manual selection separate from derived display values.
    let manualSeverity = severity.value || "OBS";
    if (vector.value || (score.value !== "" && manualSeverity !== "OTHER")) {
        manualSeverity = "OBS";
    }
    const automatic = new Option("Automatically determined", "__auto__");
    severity.add(automatic);
    automatic.hidden = true;

    let assessment = null;
    let timer;
    let controller;
    let generation = 0;
    const liveStatus = form.querySelector("[data-cvss-live-status]");
    const showStatus = (text = "", error = false) => {
        liveStatus.textContent = text;
        liveStatus.hidden = !text;
        liveStatus.classList.toggle("text-danger", error);
        liveStatus.classList.toggle("text-body-secondary", !error);
    };

    const badge = form.querySelector("[data-live-severity-badge]");
    const badgeStyles = {
        CRT: ["Critical", "text-bg-dark"],
        MAJ: ["Major", "text-bg-danger"],
        MIN: ["Minor", "text-bg-warning"],
        OBS: ["Opportunity", "text-bg-info"],
        OTHER: ["Other", "text-bg-light text-dark border"],
        POS: ["Positive", "text-bg-success"],
    };
    const updateBadge = () => {
        const code = severity.value;
        const style = badgeStyles[code];
        badge.hidden = !style;
        if (!style) return;
        const value = Number(score.value);
        const showScore = code !== "POS" && code !== "OTHER" && score.value !== "" &&
            Number.isFinite(value) && value >= 0 && value <= 10;
        badge.className = "ms-auto badge rounded-pill cvss-badge " + style[1];
        badge.textContent = style[0] + (showScore ? " (" + value.toFixed(1) + ")" : "");
    };
    const sync = () => {
        const hasVector = vector.value !== "";
        const positive = !hasVector && manualSeverity === "POS";
        const other = !hasVector && manualSeverity === "OTHER";
        const hasScore = !other && (score.value !== "" || score.validity.badInput);
        const n = Number(score.value);
        const valid = hasScore && !score.validity.badInput && Number.isFinite(n) &&
            n >= 0 && n <= 10 && Math.abs(n * 10 - Math.round(n * 10)) < 1e-8;

        vector.disabled = readonly || positive;
        score.disabled = readonly || hasVector || positive || other;
        severity.disabled = readonly || hasVector || hasScore;
        severity.required = !severity.disabled;
        score.placeholder = hasVector ? "Calculated automatically" : "0.0 – 10.0";
        if (!readonly) {
            if (hasVector) {
                score.value = assessment ? assessment.score : "";
                severity.value = assessment ? assessment.severity : "__auto__";
            } else if (hasScore) {
                severity.value = valid ? classify(n) : "__auto__";
            } else {
                severity.value = manualSeverity;
                if (other) score.value = "0.0";
                if (positive) score.value = "";
            }
        }
        clearVector.disabled = readonly || !hasVector;
        clearScore.disabled = readonly || !hasScore || hasVector || positive;
        message("vector", readonly ? "Read-only finding." :
            "Not applicable to positive findings.", vector.disabled);
        message("score", readonly ? "Read-only finding." :
            hasVector ? "Calculated from CVSS vector." :
            positive ? "Not applicable to positive findings." :
            "Fixed at 0.0 for other comments.", score.disabled);
        message("manual", readonly ? "Read-only finding." :
            "Severity is derived from CVSS.", severity.disabled);
        updateBadge();
        score.setCustomValidity(!score.disabled && hasScore && !valid ?
            "Enter a score from 0.0 to 10.0 with at most one decimal place." : "");
    };

    const refreshAssessment = () => {
        if (readonly) return;
        const requestId = ++generation;
        clearTimeout(timer);
        controller?.abort();
        assessment = null;
        const value = vector.value;
        showStatus();
        sync();
        if (!value) return;
        showStatus("Calculating CVSS…");
        timer = setTimeout(async () => {
            controller = new AbortController();
            try {
                const response = await fetch(form.dataset.cvssAssessUrl, {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {"X-CSRFToken": form.elements.csrfmiddlewaretoken.value},
                    body: new URLSearchParams({vector: value}),
                    signal: controller.signal,
                });
                const data = await response.json();
                if (requestId !== generation || value !== vector.value) return;
                if (!response.ok) {
                    showStatus(data.error || "Unable to calculate CVSS.", true);
                    return;
                }
                assessment = data;
                showStatus();
                sync();
            } catch (error) {
                if (error.name === "AbortError" || requestId !== generation) return;
                showStatus("Live calculation unavailable. The vector will be validated on save.", true);
            }
        }, 250);
    };

    vector.addEventListener("input", () => {
        score.value = "";
        refreshAssessment();
    });
    // Do not round invalid input or interfere with typing a decimal separator.
    const formatScore = () => {
        if (score.value === "" || score.validity.badInput) return;
        const value = Number(score.value);
        if (Number.isFinite(value) && value >= 0 && value <= 10 &&
            Math.abs(value * 10 - Math.round(value * 10)) < 1e-8) {
            score.value = value.toFixed(1);
        }
    };
    score.addEventListener("input", sync);
    score.addEventListener("blur", () => { formatScore(); sync(); });
    score.addEventListener("change", () => { formatScore(); sync(); });
    severity.addEventListener("change", () => {
        if (severity.value === "__auto__") return;
        if (manualSeverity === "OTHER") score.value = "";
        manualSeverity = severity.value;
        sync();
    });
    clearVector.addEventListener("click", () => {
        vector.value = "";
        score.value = "";
        refreshAssessment();
        vector.focus();
    });
    clearScore.addEventListener("click", () => {
        score.value = "";
        sync();
        score.focus();
    });
    formatScore();
    if (!readonly && vector.value) refreshAssessment();
    else sync();
})();
