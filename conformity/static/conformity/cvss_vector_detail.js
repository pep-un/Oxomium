// Shared read-only decoder and interactive editor. Scoring is handled by Django.
(() => {
    const data = document.getElementById("cvss-metric-definitions");
    if (!data) return;
    const definitions = JSON.parse(data.textContent);
    const owns = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
    // The CVSS 4.0 group headings already identify the impacted system.
    const impactLabels = {
        VC: "Confidentiality", VI: "Integrity", VA: "Availability",
        SC: "Confidentiality", SI: "Integrity", SA: "Availability",
        MVC: "Confidentiality", MVI: "Integrity", MVA: "Availability",
        MSC: "Confidentiality", MSI: "Integrity", MSA: "Availability",
    };
    const descriptions = {
        AV: "Access needed to reach the vulnerable component.",
        AC: "Conditions that make exploitation more difficult.",
        AT: "Deployment or execution conditions required for exploitation.",
        Au: "Number of authentications needed before exploitation.",
        PR: "Privileges the attacker needs before exploitation.",
        UI: "Interaction required from someone other than the attacker.",
        S: "Security authority affected by exploitation (v3); safety consequences (v4).",
        C: "Loss of confidentiality.", I: "Loss of integrity.", A: "Loss of availability.",
        VC: "Disclosure of information in the vulnerable system.",
        VI: "Modification of information in the vulnerable system.",
        VA: "Disruption of the vulnerable system.",
        SC: "Disclosure of information in subsequent systems.",
        SI: "Modification of information in subsequent systems.",
        SA: "Disruption of subsequent systems.",
        E: "Availability or maturity of exploitation techniques.",
        RL: "Availability of a fix or workaround.",
        RC: "Confidence in the vulnerability report.",
        CR: "Importance of confidentiality in the assessed environment.",
        IR: "Importance of integrity in the assessed environment.",
        AR: "Importance of availability in the assessed environment.",
        CDP: "Potential collateral damage from exploitation.",
        TD: "Proportion of the environment exposed to the vulnerability.",
        AU: "Whether exploitation steps can be automated.",
        R: "Ability to recover after exploitation.",
        V: "Value of resources accessible through exploitation.",
        RE: "Effort required to respond to the vulnerability.",
        U: "Urgency communicated by the provider.",
    };
    const element = (tag, cls, text) => {
        const node = document.createElement(tag);
        node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    };
    // Parse partial vectors too, so users can build an assessment one metric at a time.
    const decode = raw => {
        const match = /^CVSS:(2\.0|3\.0|3\.1|4\.0)\//.exec(raw);
        const version = match ? match[1] :
            (!raw.startsWith("CVSS:") && /(?:^|\/)Au:/.test(raw.replace(/^\(/, "")) ? "2.0" : null);
        if (!version) return {version: null, errors: ["Unrecognized CVSS version."]};
        const schema = definitions[version];
        let body = match ? raw.slice(match[0].length) : raw;
        if (version === "2.0" && body.startsWith("(") && body.endsWith(")")) body = body.slice(1, -1);
        const values = Object.create(null);
        const errors = [];
        const order = schema.groups.flatMap(group => group.keys);
        let previous = -1;
        for (const token of body ? body.split("/") : []) {
            const parts = token.split(":");
            const [key, value] = parts;
            if (parts.length !== 2 || !owns(schema.metrics, key)) {
                errors.push("Unknown or incomplete metric: " + token);
                continue;
            }
            if (owns(values, key)) {
                errors.push("Duplicate metric: " + key);
                continue;
            }
            values[key] = value;
            if (!owns(schema.metrics[key].values, value)) errors.push("Unknown value for " + key + ": " + value);
            const index = order.indexOf(key);
            if (version === "4.0" && index < previous) errors.push("CVSS 4.0 metrics must follow specification order.");
            previous = index;
        }
        const missing = order.filter(key => schema.metrics[key].required && !owns(values, key));
        if (missing.length) errors.push("Missing required metrics: " + missing.join(", "));
        return {version, schema, values, errors};
    };

    for (const panel of document.querySelectorAll("[data-cvss-decoder]")) {
        const input = panel.closest("form")?.elements.cvss_descriptor;
        const raw = () => input ? input.value : panel.dataset.storedVector || "";
        const status = panel.querySelector("[data-cvss-status]");
        const metrics = panel.querySelector("[data-cvss-metrics]");
        const versionLabel = panel.querySelector("[data-cvss-version]");
        const reference = panel.querySelector("[data-cvss-reference]");
        const versionPills = Array.from(versionLabel.querySelectorAll("[data-version]"));
        versionPills.sort((a, b) => a.dataset.version.localeCompare(b.dataset.version));
        versionLabel.replaceChildren(...versionPills);
        const canEdit = () => Boolean(input && !input.disabled);
        // Only explicit edits serialize the vector; merely opening the panel preserves it.
        const writeVector = (version, values) => {
            if (!canEdit()) return;
            const schema = definitions[version];
            const tokens = schema.groups.flatMap(group => group.keys)
                .filter(key => owns(values, key) && owns(schema.metrics[key].values, values[key]))
                .map(key => key + ":" + values[key]);
            input.value = "CVSS:" + version + "/" + tokens.join("/");
            input.dispatchEvent(new Event("input", {bubbles: true}));
        };
        for (const pill of versionPills) {
            if (pill.tagName !== "BUTTON") continue;
            pill.addEventListener("click", event => {
                event.preventDefault();
                event.stopPropagation();
                if (!canEdit()) return;
                const current = decode(raw());
                const version = pill.dataset.version;
                if (current.version === version) { panel.open = true; return; }
                if (raw() && !window.confirm("Change CVSS version? The current vector will be cleared.")) return;
                panel.open = true;
                writeVector(version, Object.create(null));
            });
        }
        const highlightVersion = version => {
            for (const pill of versionPills) {
                const active = pill.dataset.version === version;
                if (pill.tagName === "BUTTON") {
                    pill.disabled = !canEdit();
                    pill.setAttribute("aria-pressed", String(active));
                }
                pill.classList.toggle("btn-light", active);
                pill.classList.toggle("btn-outline-light", !active);
                if (active) pill.setAttribute("aria-current", "true");
                else pill.removeAttribute("aria-current");
            }
        };
        let previousVersion = null;
        let groupStates = new Map();
        // Render a value as a button in forms, or as a static label in detail views.
        const renderChoice = (result, key, metric, code, name, active) => {
            const choice = element(input ? "button" : "span", "btn text-nowrap " + (!input ? "pe-none " : "") +
                (active ? "btn-primary" : "btn-outline-secondary"));
            choice.dataset.cvssValue = code;
            if (input) {
                choice.type = "button";
                choice.disabled = !canEdit();
                choice.setAttribute("aria-pressed", String(active));
                choice.addEventListener("click", () => {
                    if (!canEdit()) return;
                    const current = decode(raw());
                    if (current.version !== result.version) return;
                    const updated = Object.assign(Object.create(null), current.values);
                    if (!metric.required && (code === "X" || code === "ND")) delete updated[key];
                    else updated[key] = code;
                    writeVector(current.version, updated);
                    // Restore keyboard focus after replacing the rendered groups.
                    const replacement = Array.from(metrics.querySelectorAll("button[data-cvss-value]"))
                        .find(button => button.dataset.cvssValue === code &&
                            button.closest("[data-metric-key]")?.dataset.metricKey === key);
                    replacement?.focus({preventScroll: true});
                });
            }
            if (active) {
                const check = element("span", "bi bi-check me-1");
                check.setAttribute("aria-hidden", "true");
                choice.append(check);
                choice.append(element("span", "visually-hidden", "Selected: "));
            }
            choice.append(document.createTextNode(name + " (" + code + ")"));
            return choice;
        };

        // A metric row contains its label, possible values and explanation.
        const renderMetric = (result, key) => {
            const metric = result.schema.metrics[key];
            const explicit = owns(result.values, key);
            const value = result.values[key];
            const invalid = explicit ? !owns(metric.values, value) : metric.required;
            const row = element("div", "border-bottom py-2");
            const scroll = element("div", "overflow-x-auto");
            const choices = element("div", "btn-group btn-group-sm");
            const label = result.version === "4.0" ? impactLabels[key] || metric.name : metric.name;
            choices.append(element("span", "btn btn-secondary fw-semibold pe-none text-nowrap", label + " (" + key + ")"));
            choices.dataset.metricKey = key;
            choices.setAttribute("role", "group");
            choices.setAttribute("aria-label", metric.name);
            for (const [code, name] of Object.entries(metric.values)) {
                choices.append(renderChoice(result, key, metric, code, name, explicit && value === code));
            }
            scroll.append(choices);
            row.append(scroll);
            if (invalid) row.append(element("div", "small text-danger mt-1", explicit ? "Invalid value: " + value : "Missing required metric"));
            const explanation = key === "S" ? (result.version === "4.0" ? "Potential human safety consequences." : "Whether impact crosses a security authority boundary.") :
                descriptions[key] || (key.startsWith("M") ? "Environment-specific adjustment of the corresponding base metric." : "");
            if (explanation) row.append(element("div", "small text-body-secondary mt-1", explanation));
            if (explicit && (value === "X" || value === "ND")) row.append(element("div", "small text-body-secondary", "Explicitly not defined; standard defaults apply where relevant."));
            return row;
        };

        // Presentation order is independent of the canonical vector order in the schema.
        const renderSections = result => {
            const groups = result.schema.groups;
            if (result.version !== "4.0") {
                const base = groups.filter(group => group.keys.some(key => result.schema.metrics[key].required));
                metrics.append(renderSection(result, "Base Metrics", base, false));
                for (const group of groups.filter(group => !base.includes(group))) {
                    metrics.append(renderSection(result, group.name, [group], true));
                }
                return;
            }
            const base = groups.filter(group => group.keys.some(key => result.schema.metrics[key].required));
            const environmental = groups.find(group => group.keys.includes("MAV"));
            const supplemental = groups.find(group => group.keys.includes("AU"));
            const threat = groups.find(group => group.keys.includes("E"));
            const subset = (name, keys) => ({name, keys: keys.split(" ")});
            metrics.append(renderSection(result, "Base Metrics", base, false));
            metrics.append(renderSection(result, "Supplemental Metrics", [supplemental], true));
            metrics.append(renderSection(result, "Environmental - Modified Base Metrics", [
                subset("Exploitability", "MAV MAC MAT MPR MUI"),
                subset("Vulnerable System Impact (VSI)", "MVC MVI MVA"),
                subset("Subsequent System Impact (SSI)", "MSC MSI MSA"),
            ], true));
            metrics.append(renderSection(result, "Environmental - Security Requirements", [
                {name: "Security Requirements", keys: environmental.keys.filter(key => ["CR", "IR", "AR"].includes(key))},
            ], true));
            metrics.append(renderSection(result, "Threat Metrics", [threat], true));
        };

        // Secondary section headers contain tertiary subgroup headings where needed.
        const renderSection = (result, name, groups, collapsible) => {
            const section = element(collapsible ? "details" : "section", "border rounded mb-3");
            const keys = groups.flatMap(group => group.keys);
            const count = keys.filter(key => owns(result.values, key)).length;
            const header = element(collapsible ? "summary" : "h3",
                "h6 text-bg-secondary rounded-top p-2 mb-0", name);
            if (collapsible) {
                section.dataset.metricGroup = name;
                section.open = groupStates.has(name) ? groupStates.get(name) : count > 0;
                header.append(element("span", "float-end fw-normal small",
                    count ? count + "/" + keys.length + " provided" : "Not defined"));
            }
            section.append(header);
            const body = element("div", "p-2");
            for (const group of groups) {
                if (groups.length > 1) {
                    const title = group.name.replace(/^Base metrics — /, "");
                    const label = title === "Vulnerable system impact" ? "Vulnerable System Impact (VSI)" :
                        title === "Subsequent system impact" ? "Subsequent System Impact (SSI)" : title;
                    body.append(element("h4", "h6 bg-body-tertiary rounded p-2 mb-1", label));
                }
                for (const key of group.keys) body.append(renderMetric(result, key));
            }
            section.append(body);
            return section;
        };

        const render = () => {
            const vector = raw();
            for (const group of metrics.querySelectorAll("details[data-metric-group]")) {
                groupStates.set(group.dataset.metricGroup, group.open);
            }
            metrics.replaceChildren();
            highlightVersion(null);
            status.hidden = true;
            status.textContent = "";
            status.className = "small text-body-secondary";
            reference.href = "https://www.first.org/cvss/";
            if (!vector) { status.hidden = false; status.textContent = canEdit() ? "Select a CVSS version to start, or paste a vector." : "No CVSS vector provided."; return; }
            const result = decode(vector);
            if (result.errors.length) {
                status.hidden = false;
                status.className = "small text-danger";
                status.textContent = result.errors.join(" ");
            }
            if (!result.version) return;
            if (previousVersion !== result.version) groupStates.clear();
            previousVersion = result.version;
            highlightVersion(result.version);
            reference.href = result.version === "2.0" ? "https://www.first.org/cvss/v2/guide" :
                "https://www.first.org/cvss/v" + result.version + "/specification-document";
            renderSections(result);
        };
        // Both typing and editor actions (including clearing) emit the same input event.
        if (input) {
            input.addEventListener("input", render);
            // Positive findings and archived forms can lock the source input.
            let wasDisabled = input.disabled;
            new MutationObserver(() => {
                if (wasDisabled === input.disabled) return;
                wasDisabled = input.disabled;
                render();
            }).observe(input, {attributes: true, attributeFilter: ["disabled"]});
        }
        panel.querySelector("[data-cvss-copy]")?.addEventListener("click", async event => {
            const button = event.currentTarget;
            try {
                await navigator.clipboard.writeText(raw());
                button.textContent = "Copied";
            } catch {
                button.textContent = "Copy unavailable";
            }
        });
        render();
    }
})();
