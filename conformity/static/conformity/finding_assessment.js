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
    const automatic = new Option("Automatically determined on save", "__auto__");
    severity.add(automatic);
    automatic.hidden = true;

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
        score.placeholder = hasVector ? "Calculated on save" : "0.0 – 10.0";
        if (!readonly) {
            if (hasVector) {
                severity.value = "__auto__";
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
        message("vector", positive ? "CVSS is not applicable to positive findings." :
            "Paste a vector to calculate score and severity on save.", positive);
        message("score", hasVector ? "Calculated automatically from the vector." :
            positive ? "No score for positive findings." :
            other ? "Other comments have a score of 0.0." :
            "Enter a manual score if no vector is available.", score.disabled);
        message("manual", severity.disabled ?
            (readonly ? "This finding is read-only." : "Severity is derived from CVSS.") : "", severity.disabled);
        score.setCustomValidity(!score.disabled && hasScore && !valid ?
            "Enter a score from 0.0 to 10.0 with at most one decimal place." : "");
    };

    vector.addEventListener("input", () => {
        // A vector replaces the manual score. Clearing it restores manual entry.
        if (vector.value !== "") score.value = "";
        sync();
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
        sync();
        vector.focus();
    });
    clearScore.addEventListener("click", () => {
        score.value = "";
        sync();
        score.focus();
    });
    formatScore();
    sync();
})();
