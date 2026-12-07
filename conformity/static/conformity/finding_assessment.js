(() => {
    const form = document.querySelector("[data-finding-assessment]");
    if (!form) return;
    const mode = form.querySelector('[name="assessment_mode"]');
    if (!mode) return;
    const groups = form.querySelectorAll("[data-assessment-field]");
    const sync = () => {
        for (const group of groups) {
            const active = group.dataset.assessmentField === mode.value;
            group.hidden = !active;
            for (const input of group.querySelectorAll("input, select, textarea")) {
                input.disabled = mode.disabled || !active;
                input.required = !mode.disabled && active;
            }
        }
    };
    mode.addEventListener("change", sync);
    sync();
})();
