if (document.getElementById('accordion')){
    // Dirty fix for Date form
    // https://github.com/zostera/django-bootstrap5/issues/445
    // TODO: contribute upstream to django-bootstrap
    document.getElementById('id_control_date').type = 'Date'
    document.getElementById('id_implement_start_date').type = 'Date'
    document.getElementById('id_implement_end_date').type = 'Date'
    document.getElementById('id_plan_start_date').type = 'Date'
    document.getElementById('id_plan_end_date').type = 'Date'

    // Open the good accordion at page load
    if (document.getElementById('id_status').value == '1') {
        document.getElementById('id_status_comment').parentNode.classList.add("d-none");
        document.getElementById('buttonAnalyse').classList.remove("collapsed");
        document.getElementById('collapseAnalyse').classList.add("show");
    } else if (document.getElementById('id_status').value == '2') {
        document.getElementById('id_status_comment').parentNode.classList.add("d-none");
        document.getElementById('buttonPlan').classList.remove("collapsed");
        document.getElementById('collapsePlan').classList.add("show");
    } else if (document.getElementById('id_status').value == '3') {
        document.getElementById('id_status_comment').parentNode.classList.add("d-none");
        document.getElementById('buttonImplement').classList.remove("collapsed");
        document.getElementById('collapseImplement').classList.add("show");
    } else if (document.getElementById('id_status').value == '4') {
        document.getElementById('id_status_comment').parentNode.classList.add("d-none");
        document.getElementById('buttonControl').classList.remove("collapsed");
        document.getElementById('collapseControl').classList.add("show");
    }

    // Display the field id_status_comment for MISC status
    document.getElementById('id_status').onchange = function(){
        if (document.getElementById('id_status').value > '5') {
            document.getElementById('id_status_comment').parentNode.classList.remove("d-none");
            document.getElementById('id_status_comment').required = true;
        } else {
            document.getElementById('id_status_comment').parentNode.classList.add("d-none");
            document.getElementById('id_status_comment').required = false;
        }
    };
}

if (document.getElementById('id_start_date')){
    // Dirty fix for Date form
    // https://github.com/zostera/django-bootstrap5/issues/445
    // TODO: contribute upstream to django-bootstrap
    document.getElementById('id_start_date').type = 'Date'
    document.getElementById('id_end_date').type = 'Date'
    document.getElementById('id_report_date').type = 'Date'
}


document.querySelectorAll('.js-copy-sha256').forEach((button) => {
    button.addEventListener('click', async () => {
        const value = button.dataset.copyValue;
        if (!value) {
            return;
        }

        const originalTitle = button.getAttribute('title') || 'Copy SHA-256';
        try {
            await navigator.clipboard.writeText(value);
            button.setAttribute('title', 'Copied');
            button.classList.remove('btn-outline-secondary');
            button.classList.add('btn-outline-success');
            window.setTimeout(() => {
                button.setAttribute('title', originalTitle);
                button.classList.remove('btn-outline-success');
                button.classList.add('btn-outline-secondary');
            }, 1500);
        } catch (error) {
            button.setAttribute('title', 'Copy failed');
            button.classList.remove('btn-outline-secondary');
            button.classList.add('btn-outline-danger');
            window.setTimeout(() => {
                button.setAttribute('title', originalTitle);
                button.classList.remove('btn-outline-danger');
                button.classList.add('btn-outline-secondary');
            }, 1500);
        }
    });
});



const attachmentInputs = Array.from(document.querySelectorAll('.js-attachment-input'));

function attachmentFileKey(file) {
    return [file.name, file.size, file.type, file.lastModified].join('|');
}

function screenshotFilename(file) {
    const date = new Date();
    const pad = (value) => String(value).padStart(2, '0');
    const extension = file.type && file.type.includes('/')
        ? file.type.split('/')[1].replace('jpeg', 'jpg')
        : 'png';
    return [
        'Screenshot',
        date.getFullYear(),
        pad(date.getMonth() + 1),
        pad(date.getDate()),
        pad(date.getHours()) + pad(date.getMinutes()) + pad(date.getSeconds()),
    ].join('-') + '.' + extension;
}

function isTextEditingTarget(target) {
    if (!target) {
        return false;
    }
    const tagName = target.tagName ? target.tagName.toLowerCase() : '';
    return target.isContentEditable || tagName === 'textarea' ||
        (tagName === 'input' && !['file', 'button', 'submit'].includes(target.type));
}

attachmentInputs.forEach((input) => {
    const panel = input.closest('.js-attachment-panel');
    const dropzone = panel ? panel.querySelector('.js-attachment-dropzone') : null;
    const pending = panel ? panel.querySelector('.js-attachment-pending') : null;
    const transfer = new DataTransfer();

    if (!dropzone || !pending) {
        return;
    }

    const renderPending = () => {
        pending.replaceChildren();
        const files = Array.from(transfer.files);
        pending.classList.toggle('d-none', files.length === 0);

        files.forEach((file, index) => {
            const row = document.createElement('div');
            row.className = 'd-flex align-items-center justify-content-between gap-3 py-1';

            const label = document.createElement('span');
            label.className = 'small text-truncate';
            label.innerHTML = '<i class="bi bi-file-earmark-plus me-1" aria-hidden="true"></i>';
            label.append(document.createTextNode(file.name));

            const remove = document.createElement('button');
            remove.type = 'button';
            remove.className = 'btn btn-sm btn-outline-secondary flex-shrink-0';
            remove.setAttribute('aria-label', 'Remove pending file ' + file.name);
            remove.setAttribute('title', 'Remove pending file');
            remove.innerHTML = '<i class="bi bi-x-lg" aria-hidden="true"></i>';
            remove.addEventListener('click', () => {
                const next = new DataTransfer();
                Array.from(transfer.files).forEach((current, currentIndex) => {
                    if (currentIndex !== index) {
                        next.items.add(current);
                    }
                });
                transfer.items.clear();
                Array.from(next.files).forEach((current) => transfer.items.add(current));
                input.files = transfer.files;
                renderPending();
            });

            row.append(label, remove);
            pending.append(row);
        });
    };

    const addFiles = (files) => {
        const known = new Set(Array.from(transfer.files).map(attachmentFileKey));
        Array.from(files).forEach((file) => {
            const key = attachmentFileKey(file);
            if (!known.has(key)) {
                transfer.items.add(file);
                known.add(key);
            }
        });
        input.files = transfer.files;
        renderPending();
    };

    input.addEventListener('change', () => {
        addFiles(Array.from(input.files));
    });

    const hasDraggedFiles = (event) => (
        event.dataTransfer &&
        Array.from(event.dataTransfer.types || []).includes('Files')
    );

    let dragFocusActive = false;
    let dragVisibilityObserver = null;

    const scrollToPageBottom = (behavior = 'smooth') => {
        window.scrollTo({
            top: document.documentElement.scrollHeight,
            behavior,
        });
    };

    const activateDropzone = () => {
        if (!dragFocusActive || dropzone.classList.contains('is-dragging')) {
            return;
        }

        dropzone.classList.add('is-dragging');
        window.requestAnimationFrame(() => {
            scrollToPageBottom('smooth');
        });
    };

    const resetDragFocus = () => {
        dropzone.classList.remove('is-dragging');
        dragFocusActive = false;
        if (dragVisibilityObserver) {
            dragVisibilityObserver.disconnect();
            dragVisibilityObserver = null;
        }
    };

    const isDropzoneVisible = () => {
        const rect = dropzone.getBoundingClientRect();
        const visibleHeight = Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0);
        const requiredHeight = Math.min(rect.height * 0.85, window.innerHeight * 0.7);
        return visibleHeight > 0 && visibleHeight >= requiredHeight;
    };

    const focusDropzoneForDrag = () => {
        if (dragFocusActive) {
            return;
        }

        dragFocusActive = true;

        if ('IntersectionObserver' in window) {
            dragVisibilityObserver = new IntersectionObserver((entries) => {
                const visible = entries.some(
                    (entry) => entry.isIntersecting && entry.intersectionRatio >= 0.85
                );
                if (visible) {
                    activateDropzone();
                    dragVisibilityObserver.disconnect();
                    dragVisibilityObserver = null;
                }
            }, {threshold: [0.85]});
            dragVisibilityObserver.observe(dropzone);
        }

        scrollToPageBottom('smooth');

        if (!('IntersectionObserver' in window) && isDropzoneVisible()) {
            activateDropzone();
        }
    };

    document.addEventListener('dragenter', (event) => {
        if (hasDraggedFiles(event)) {
            focusDropzoneForDrag();
        }
    });

    document.addEventListener('dragover', (event) => {
        if (hasDraggedFiles(event)) {
            event.preventDefault();
            if (dragFocusActive && isDropzoneVisible()) {
                activateDropzone();
            }
        }
    });

    document.addEventListener('dragleave', (event) => {
        if (!event.relatedTarget) {
            resetDragFocus();
        }
    });

    document.addEventListener('drop', (event) => {
        if (hasDraggedFiles(event)) {
            event.preventDefault();
        }
        resetDragFocus();
    });

    panel.addEventListener('dragover', (event) => {
        if (hasDraggedFiles(event)) {
            event.preventDefault();
            event.dataTransfer.dropEffect = 'copy';
        }
    });

    panel.addEventListener('drop', (event) => {
        if (!hasDraggedFiles(event)) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        resetDragFocus();
        addFiles(event.dataTransfer.files);
    });

    input._addAttachmentFiles = addFiles;
});

document.addEventListener('paste', (event) => {
    if (isTextEditingTarget(event.target)) {
        return;
    }

    const pastedFiles = Array.from(event.clipboardData?.files || []);
    if (!pastedFiles.length) {
        return;
    }

    const input = attachmentInputs.find((candidate) => candidate.offsetParent !== null);
    if (!input || typeof input._addAttachmentFiles !== 'function') {
        return;
    }

    const normalized = pastedFiles.map((file) => {
        if (!file.type.startsWith('image/')) {
            return file;
        }
        try {
            return new File(
                [file],
                screenshotFilename(file),
                {type: file.type, lastModified: Date.now()},
            );
        } catch (error) {
            return file;
        }
    });

    event.preventDefault();
    input._addAttachmentFiles(normalized);
});

// Relative-depth expansion for the conformity tree. All rows are loaded in one query.
document.querySelectorAll('[data-conformity-tree]').forEach((tree) => {
    const rows = Array.from(tree.querySelectorAll('[data-tree-id]'));
    const controls = Array.from(tree.querySelectorAll('[data-tree-level]'));
    const maxDepth = rows.reduce((depth, row) => Math.max(depth, Number(row.dataset.treeDepth)), 0);
    const expanded = new Set();
    const refresh = () => {
        const visible = new Set();
        rows.forEach((row) => {
            const parent = row.dataset.treeParent;
            row.hidden = Boolean(parent && (!visible.has(parent) || !expanded.has(parent)));
            if (!row.hidden) visible.add(row.dataset.treeId);
            const toggle = row.querySelector('[data-tree-toggle]');
            if (toggle) {
                const open = expanded.has(row.dataset.treeId);
                toggle.setAttribute('aria-expanded', String(open));
                toggle.querySelector('i').className = open ? 'bi bi-chevron-down' : 'bi bi-chevron-right';
            }
        });
        // A preset is selected only when every row matches its visibility rule.
        const fullyExpanded = rows.every((row) => !row.hidden);
        const fullyCollapsed = rows.every((row) => row.hidden === (Number(row.dataset.treeDepth) > 1));
        controls.forEach((button) => {
            const value = button.dataset.treeLevel;
            if (value === 'all' || value === 'collapse') {
                button.disabled = value === 'all' ? fullyExpanded : fullyCollapsed;
                return;
            }
            const depth = Number(value);
            button.disabled = depth > maxDepth;
            const selected = !button.disabled && rows.every((row) => row.hidden === (Number(row.dataset.treeDepth) > depth));
            button.classList.toggle('btn-primary', selected);
            button.classList.toggle('btn-outline-secondary', !selected);
            button.setAttribute('aria-pressed', String(selected));
        });
    };
    tree.addEventListener('click', (event) => {
        const level = event.target.closest('[data-tree-level]');
        const toggle = event.target.closest('[data-tree-toggle]');
        if (level) {
            if (level.disabled) return;
            expanded.clear();
            rows.forEach((row) => {
                const value = level.dataset.treeLevel;
                if (value === 'all' || (value !== 'collapse' && Number(row.dataset.treeDepth) < Number(value))) {
                    expanded.add(row.dataset.treeId);
                }
            });
        } else if (toggle) {
            const id = toggle.closest('[data-tree-id]').dataset.treeId;
            if (expanded.has(id)) expanded.delete(id);
            else expanded.add(id);
        } else {
            return;
        }
        refresh();
    });
    refresh();
});


// Delegated Bootstrap tooltips for association icons, including disabled wrappers.
// Text-only content preserves line breaks without interpreting object names as HTML.
if (document.querySelector('[data-association-tooltip]') && typeof bootstrap !== 'undefined') {
    new bootstrap.Tooltip(document.body, {
        selector: '[data-association-tooltip]',
        container: 'body',
        customClass: 'association-tooltip',
        html: false,
        trigger: 'hover focus',
    });
}


// Applicability follows the tree automatically; comment propagation is independent.
document.querySelectorAll('[data-conformity-applicability]').forEach(form => {
    const applicable = form.querySelector('#id_applicable');
    const sync = () => {
        form.querySelector('#id_responsible').disabled = !applicable.checked;
        form.querySelector('#id_status').disabled = !applicable.checked || form.dataset.isLeaf !== 'true';
        form.querySelector('#id_comment').required = !applicable.checked;
        applicable.setAttribute('aria-checked', String(applicable.checked));
    };
    applicable.addEventListener('change', sync);
    form.addEventListener('submit', event => {
        const messages = [];
        const affectsOthers = applicable.checked ? form.dataset.confirmActivation : form.dataset.confirmExclusion;
        if (String(applicable.checked) !== form.dataset.originalApplicable && affectsOthers === 'true') {
            messages.push(applicable.checked
                ? 'Mark this requirement, its descendants and ancestors as applicable? Other branches are unchanged.'
                : 'Mark this requirement and all its descendants as not applicable?');
        }
        const responsible = form.querySelector('#id_responsible');
        if (!responsible.disabled && responsible.value !== form.dataset.originalResponsible
                && form.dataset.hasDescendants === 'true') {
            messages.push('Apply the responsible assignment (or removal) to all descendants? Ancestors and other branches are unchanged.');
        }
        if (messages.length && !window.confirm(messages.join('\n\n'))) event.preventDefault();
    });
    sync();
});
