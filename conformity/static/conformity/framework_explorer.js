/* Progressive enhancement: the complete document remains readable without JavaScript. */
(() => {
    const explorer = document.getElementById('framework-explorer');
    if (!explorer) return;
    const sections = Array.from(explorer.querySelectorAll('[data-section]'));
    if (!sections.length) return;

    const normalize = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const search = explorer.querySelector('#framework-search');
    const status = explorer.querySelector('[data-search-status]');
    const noResults = explorer.querySelector('[data-no-results]');
    const copyStatus = explorer.querySelector('[data-copy-status]');
    const links = new Map(Array.from(explorer.querySelectorAll('[data-section-link]'),
        link => [link.dataset.sectionLink, link]));
    const entries = sections.map(section => ({
        section,
        text: normalize(section.querySelector('.framework-section-heading').textContent + ' ' +
            section.querySelector('[data-section-description]').textContent),
        rows: Array.from(section.querySelectorAll('[data-requirement-row]'), element => ({
            element,
            id: element.dataset.requirementRow,
            parent: element.dataset.parent,
            text: normalize(element.querySelector('.framework-requirement-body').textContent)
        }))
    }));
    let previousOpen = null;
    let activeSection = null;
    let scrollUpdatePending = false;

    function setActiveSection(section) {
        if (section === activeSection) return;
        if (activeSection) links.get(activeSection.dataset.section).removeAttribute('aria-current');
        activeSection = section;
        if (section) links.get(section.dataset.section).setAttribute('aria-current', 'location');
    }

    function updateActiveSection() {
        scrollUpdatePending = false;
        const visible = sections.filter(section => !section.classList.contains('d-none'));
        const offset = (document.querySelector('header.navbar')?.getBoundingClientRect().bottom || 0) + 32;
        let current = visible[0] || null;
        for (const section of visible) {
            if (section.getBoundingClientRect().top > offset) break;
            current = section;
        }
        setActiveSection(current);
    }

    function scheduleActiveSection() {
        if (scrollUpdatePending) return;
        scrollUpdatePending = true;
        window.requestAnimationFrame(updateActiveSection);
    }

    function show(element, visible) {
        element.classList.toggle('d-none', !visible);
    }

    function filter() {
        const words = normalize(search.value).trim().split(/\s+/).filter(Boolean);
        if (!words.length) {
            for (const [index, entry] of entries.entries()) {
                show(entry.section, true);
                show(links.get(entry.section.dataset.section), true);
                entry.rows.forEach(row => show(row.element, true));
                if (previousOpen) entry.section.open = previousOpen[index];
            }
            previousOpen = null;
            status.textContent = '';
            show(noResults, false);
            scheduleActiveSection();
            return;
        }
        if (!previousOpen) previousOpen = sections.map(section => section.open);
        const matches = text => words.every(word => text.includes(word));
        let count = 0;
        for (const entry of entries) {
            const sectionMatch = matches(entry.text);
            const visible = new Set();
            const byId = new Map(entry.rows.map(row => [row.id, row]));
            if (sectionMatch) count++;
            for (const row of entry.rows) {
                if (!matches(row.text)) continue;
                count++;
                let current = row;
                while (current && !visible.has(current.id)) {
                    visible.add(current.id);
                    current = byId.get(current.parent);
                }
            }
            for (const row of entry.rows) show(row.element, visible.has(row.id));
            const sectionVisible = sectionMatch || visible.size > 0;
            show(entry.section, sectionVisible);
            show(links.get(entry.section.dataset.section), sectionVisible);
            if (sectionVisible) entry.section.open = true;
        }
        status.textContent = count + (count === 1 ? ' matching entry' : ' matching entries');
        show(noResults, count === 0);
        scheduleActiveSection();
    }

    function revealHash() {
        const id = window.location.hash.slice(1);
        const target = document.getElementById(id);
        if (!target || !explorer.contains(target)) return;
        if (search.value) {
            search.value = '';
            filter();
        }
        const section = target.closest('details[data-section]');
        if (section) section.open = true;
        target.scrollIntoView({block: 'start'});
    }

    function setAll(open) {
        sections.forEach(section => {
            if (!section.classList.contains('d-none')) section.open = open;
        });
    }

    sections.forEach((section, index) => { section.open = index === 0; });
    explorer.querySelector('[data-explorer-tools]').classList.remove('d-none');
    search.addEventListener('input', filter);
    explorer.querySelector('[data-expand-all]').addEventListener('click', () => setAll(true));
    explorer.querySelector('[data-collapse-all]').addEventListener('click', () => setAll(false));
    explorer.addEventListener('click', event => {
        const contents = event.target.closest('[data-section-link]');
        if (contents) {
            const section = document.getElementById('requirement-' + contents.dataset.sectionLink);
            if (section) section.open = true;
        }
        const link = event.target.closest('[data-copy-link]');
        if (!link || !navigator.clipboard || !navigator.clipboard.writeText) return;
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigator.clipboard.writeText(link.href).then(() => {
            copyStatus.textContent = 'Direct link copied.';
            link.title = 'Link copied';
        }).catch(() => {
            window.location.hash = link.hash;
        });
    });
    window.addEventListener('hashchange', revealHash);
    window.addEventListener('scroll', scheduleActiveSection, {passive: true});
    window.addEventListener('resize', scheduleActiveSection);
    sections.forEach(section => section.addEventListener('toggle', scheduleActiveSection));
    if (window.location.hash) revealHash();
    scheduleActiveSection();
})();
