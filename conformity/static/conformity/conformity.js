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


// Server-rendered audit history: keep filters in place, append only the next batch.
document.querySelectorAll('[data-audit-timeline]').forEach((timeline) => {
    const content = timeline.querySelector('[data-audit-content]');
    let controller;
    let requestId = 0;
    let activeParams = new URLSearchParams();
    const load = async (cursor = '') => {
        if (controller) controller.abort();
        controller = new AbortController();
        const current = ++requestId;
        const form = content.querySelector('[data-audit-filters]');
        // A cursor is bound to the exact filters of the first batch, including
        // the distinction between omitted filters and explicit all selections.
        const params = cursor ? new URLSearchParams(activeParams) : new URLSearchParams(form ? new FormData(form) : undefined);
        if (cursor) params.set('cursor', cursor);
        const more = content.querySelector('[data-audit-more]');
        if (more) more.disabled = true;
        const status = content.querySelector('[data-audit-status]');
        if (status) status.textContent = 'Loading history…';
        content.setAttribute('aria-busy', 'true');
        try {
            const response = await fetch(timeline.dataset.url + '?' + params.toString(), {
                credentials: 'same-origin', signal: controller.signal,
                headers: {'X-Requested-With': 'XMLHttpRequest'},
            });
            if (!response.ok || response.redirected) throw new Error('History unavailable');
            const fragment = document.createElement('template');
            fragment.innerHTML = await response.text();
            if (current !== requestId) return;
            if (cursor) {
                const batch = fragment.content.querySelector('[data-audit-batch]');
                const next = fragment.content.querySelector('[data-audit-next]');
                if (!batch || !next) throw new Error('Invalid history response');
                content.querySelector('[data-audit-events]').append(batch.content);
                more.dataset.cursor = next.dataset.cursor;
                more.disabled = !next.dataset.cursor;
                status.textContent = next.dataset.cursor ? 'More events loaded.' : 'End of history.';
            } else {
                activeParams = new URLSearchParams(params);
                const incomingForm = fragment.content.querySelector('[data-audit-filters]');
                if (!incomingForm) throw new Error('Invalid history response');
                if (form) {
                    incomingForm.remove();
                    Array.from(content.children).filter(node => node !== form).forEach(node => node.remove());
                    content.append(fragment.content);
                } else {
                    content.replaceChildren(fragment.content);
                }
            }
        } catch (error) {
            if (error.name === 'AbortError' || current !== requestId) return;
            if (status) {
                status.textContent = 'Unable to load history.';
                if (cursor) {
                    if (more) more.disabled = !more.dataset.cursor;
                } else {
                    content.querySelector('[data-audit-events]')?.replaceChildren();
                    content.querySelector('[data-audit-empty]')?.remove();
                    if (more) more.disabled = true;
                    content.querySelector('[data-audit-full]')?.removeAttribute('href');
                    const retry = document.createElement('button');
                    retry.type = 'button';
                    retry.className = 'btn btn-sm btn-outline-secondary ms-2';
                    retry.dataset.auditRetry = '';
                    retry.textContent = 'Retry';
                    status.append(retry);
                }
            } else {
                content.innerHTML = '<p class="text-danger">Unable to load history.</p><button type="button" class="btn btn-sm btn-outline-secondary" data-audit-retry>Retry</button>';
            }
        } finally {
            if (current === requestId) content.setAttribute('aria-busy', 'false');
        }
    };
    content.addEventListener('change', event => {
        if (event.target.matches('[data-audit-filters] input[type="checkbox"]')) load();
    });
    content.addEventListener('input', event => {
        if (!event.target.matches('[data-audit-author-search]')) return;
        const term = event.target.value.toLowerCase();
        content.querySelectorAll('[data-audit-author]').forEach(label => {
            label.hidden = !label.textContent.toLowerCase().includes(term);
        });
    });
    content.addEventListener('click', event => {
        const button = event.target.closest('[data-audit-more], [data-audit-retry]');
        if (button && !button.disabled) load(button.dataset.cursor || '');
    });
    load();
});
