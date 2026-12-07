(() => {
    const data = document.getElementById("cvss-metric-definitions");
    if (!data) return;
    const definitions = JSON.parse(data.textContent);
    const owns = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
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
    // Measure outside the collapsed details so hidden panels also get real widths.
    const equalizeChoices = group => {
        const probe = group.cloneNode(true);
        probe.classList.add("cvss-choice-measure");
        probe.setAttribute("aria-hidden", "true");
        document.body.append(probe);
        const width = Math.ceil(Math.max(...Array.from(probe.children,
            choice => choice.getBoundingClientRect().width)));
        probe.remove();
        if (width > 0) group.style.setProperty("--cvss-choice-width", width + "px");
    };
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
        for (const token of body.split("/")) {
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
        const highlightVersion = version => {
            for (const pill of versionPills) {
                const active = pill.dataset.version === version;
                pill.classList.toggle("btn-primary", active);
                pill.classList.toggle("btn-outline-secondary", !active);
                if (active) pill.setAttribute("aria-current", "true");
                else pill.removeAttribute("aria-current");
            }
        };
        let previousVersion = null;
        let groupStates = new Map();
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
            if (!vector) { status.hidden = false; status.textContent = "No CVSS vector provided."; return; }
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
            for (const group of result.schema.groups) {
                const mandatory = group.keys.some(key => result.schema.metrics[key].required);
                const explicitCount = group.keys.filter(key => owns(result.values, key)).length;
                const section = element(mandatory ? "section" : "details", "mb-3");
                if (mandatory) {
                    section.append(element("h3", "h6 bg-body-tertiary rounded p-2 mb-1", group.name));
                } else {
                    section.dataset.metricGroup = group.name;
                    section.classList.add("border", "rounded");
                    section.open = groupStates.has(group.name) ? groupStates.get(group.name) : explicitCount > 0;
                    const summary = element("summary", "p-2 fw-medium small", group.name);
                    summary.append(element("span", "float-end text-body-secondary fw-normal",
                        explicitCount ? explicitCount + "/" + group.keys.length + " provided" : "Not defined"));
                    section.append(summary);
                }
                const list = element("div", mandatory ? "" : "border-top px-2");
                for (const key of group.keys) {
                    const metric = result.schema.metrics[key];
                    const explicit = owns(result.values, key);
                    const value = result.values[key];
                    const invalid = explicit ? !owns(metric.values, value) : metric.required;
                    const selected = explicit ? key + ":" + value : metric.required ? "Missing" : "Not provided";
                    const row = element("div", "border-bottom py-2");
                    const heading = element("div", "d-flex flex-wrap justify-content-between align-items-baseline gap-2 mb-1");
                    heading.append(element("span", "small fw-medium", metric.name + " (" + key + ")"));
                    heading.append(element("code", "small text-break " + (invalid ? "text-danger" : "text-body-secondary"), selected));
                    row.append(heading);
                    const scroll = element("div", "cvss-choice-scroll");
                    const choices = element("div", "btn-group btn-group-sm cvss-choice-group");
                    choices.setAttribute("role", "group");
                    choices.setAttribute("aria-label", metric.name);
                    for (const [code, name] of Object.entries(metric.values)) {
                        const active = explicit && value === code;
                        const choice = element("span", "btn " +
                            (active ? "btn-primary" : "btn-outline-secondary"));
                        if (active) {
                            const check = element("span", "bi bi-check me-1");
                            check.setAttribute("aria-hidden", "true");
                            choice.append(check);
                            choice.append(element("span", "visually-hidden", "Selected: "));
                        }
                        choice.append(document.createTextNode(name + " (" + code + ")"));
                        choices.append(choice);
                    }
                    equalizeChoices(choices);
                    scroll.append(choices);
                    row.append(scroll);
                    const explanation = key === "S" ? (result.version === "4.0" ? "Potential human safety consequences." : "Whether impact crosses a security authority boundary.") :
                        descriptions[key] || (key.startsWith("M") ? "Environment-specific adjustment of the corresponding base metric." : "");
                    if (explanation) row.append(element("div", "small text-body-secondary mt-1", explanation));
                    if (explicit && (value === "X" || value === "ND")) row.append(element("div", "small text-body-secondary", "Explicitly not defined; standard defaults apply where relevant."));
                    list.append(row);
                }
                section.append(list);
                metrics.append(section);
            }
        };
        // Refresh on input and on programmatic clearing by the existing reset button.
        if (input) {
            input.addEventListener("input", render);
            panel.closest("form").querySelector('[data-clear-assessment="vector"]')?.addEventListener("click", () => queueMicrotask(render));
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
