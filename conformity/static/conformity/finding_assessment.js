(() => {
    const form = document.querySelector("[data-finding-assessment]");
    if (!form) return;
    const vector = form.elements.cvss_descriptor;
    const score = form.elements.cvss;
    const severity = form.elements.severity;
    if (!vector || !score || !severity) return;

    const readonly = vector.disabled || score.disabled || severity.disabled;
    const preview = form.querySelector("[data-assessment-preview]");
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
    const labels = {
        CRT: ["Critical", "text-bg-dark"],
        MAJ: ["Major", "text-bg-danger"],
        MIN: ["Minor", "text-bg-warning"],
        OBS: ["Opportunity", "text-bg-info"],
        OTHER: ["Other", "text-bg-light text-dark border"],
        POS: ["Positive", "text-bg-success"],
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
        clearVector.hidden = readonly || !hasVector;
        clearScore.hidden = readonly || !hasScore || hasVector || positive;
        message("vector", positive ? "CVSS is not applicable to positive findings." :
            "Paste a vector to calculate score and severity on save.", positive);
        message("score", hasVector ? "Calculated automatically from the vector." :
            positive ? "No score for positive findings." :
            other ? "Other comments have a score of 0.0." :
            "Enter a manual score if no vector is available.", score.disabled);
        message("manual", hasVector || hasScore ?
            "Severity is derived from CVSS." : "Select severity manually.", severity.disabled);

        preview.className = "small";
        if (readonly) {
            const label = labels[severity.value];
            preview.textContent = label ? label[0] : severity.value;
            return;
        }
        if (hasVector) {
            preview.textContent = "Calculated on save";
        } else if (hasScore && !valid) {
            preview.classList.add("text-danger");
            preview.textContent = "Enter a score from 0.0 to 10.0 with at most one decimal place.";
        } else {
            const code = hasScore ? classify(n) : manualSeverity;
            const label = labels[code];
            if (!label) { preview.textContent = "Select a severity"; return; }
            preview.className = "badge rounded-pill " + label[1];
            preview.textContent = label[0] +
                (hasScore && code !== "OTHER" ? " (" + n.toFixed(1) + ")" : "");
        }
    };

    vector.addEventListener("input", () => {
        // A vector replaces the manual score. Clearing it restores manual entry.
        if (vector.value !== "") score.value = "";
        sync();
    });
    score.addEventListener("input", sync);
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
    sync();
})();
