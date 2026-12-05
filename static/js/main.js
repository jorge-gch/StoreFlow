/**
 * StoreFlow — JavaScript Base
 * Sidebar persistente, notificaciones toast, modal de confirmación global
 * y protección contra envíos duplicados en formularios.
 */

(function () {
    'use strict';

    /**
     * Muestra una notificación Toast de Bootstrap sin bloquear la interfaz.
     * @param {string} message
     * @param {'success'|'danger'|'warning'|'info'} type
     */
    window.StoreFlowToast = function (message, type = 'info') {
        const container = document.getElementById('sfToastContainer');
        if (!container || typeof bootstrap === 'undefined') return;

        const iconMap = {
            success: 'bi-check-circle-fill text-success',
            danger: 'bi-exclamation-octagon-fill text-danger',
            warning: 'bi-exclamation-triangle-fill text-warning',
            info: 'bi-info-circle-fill text-primary',
        };
        const iconClass = iconMap[type] || iconMap.info;

        const toastEl = document.createElement('div');
        toastEl.className = 'toast align-items-center bg-white border shadow-sm';
        toastEl.setAttribute('role', 'alert');
        toastEl.setAttribute('aria-live', 'assertive');
        toastEl.setAttribute('aria-atomic', 'true');

        const bodyWrap = document.createElement('div');
        bodyWrap.className = 'd-flex align-items-center px-3 py-2';

        const icon = document.createElement('i');
        icon.className = `bi ${iconClass} fs-5 me-2`;

        const text = document.createElement('div');
        text.className = 'toast-body p-1 small fw-medium text-dark flex-grow-1';
        text.textContent = message;

        const closeBtn = document.createElement('button');
        closeBtn.type = 'button';
        closeBtn.className = 'btn-close ms-2';
        closeBtn.setAttribute('data-bs-dismiss', 'toast');
        closeBtn.setAttribute('aria-label', 'Cerrar');

        bodyWrap.appendChild(icon);
        bodyWrap.appendChild(text);
        bodyWrap.appendChild(closeBtn);
        toastEl.appendChild(bodyWrap);
        container.appendChild(toastEl);

        const bsToast = new bootstrap.Toast(toastEl, { delay: 4500 });
        toastEl.addEventListener('hidden.bs.toast', () => toastEl.remove());
        bsToast.show();
    };

    document.addEventListener('DOMContentLoaded', function () {
        // 1. Sidebar Toggle con persistencia en escritorio y overlay en móvil
        const sidebarToggle = document.getElementById('sidebarToggle');
        const appLayout = document.getElementById('appLayout');

        if (appLayout && window.innerWidth >= 992) {
            if (localStorage.getItem('sf_sidebar_collapsed') === '1') {
                appLayout.classList.add('sidebar-collapsed');
            }
        }

        let overlay = document.querySelector('.sidebar-overlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.className = 'sidebar-overlay';
            document.body.appendChild(overlay);
        }

        if (sidebarToggle && appLayout) {
            sidebarToggle.addEventListener('click', function (e) {
                e.preventDefault();
                if (window.innerWidth < 992) {
                    document.body.classList.toggle('sidebar-open');
                } else {
                    appLayout.classList.toggle('sidebar-collapsed');
                    const isCollapsed = appLayout.classList.contains('sidebar-collapsed');
                    localStorage.setItem('sf_sidebar_collapsed', isCollapsed ? '1' : '0');
                }
            });

            overlay.addEventListener('click', function () {
                document.body.classList.remove('sidebar-open');
            });
        }

        // 2. Auto-cierre de alertas informativas tras 6 segundos
        document.querySelectorAll('.alert-dismissible[data-auto-dismiss="true"]').forEach(function (alertEl) {
            setTimeout(function () {
                try {
                    const bsAlert = bootstrap.Alert.getOrCreateInstance(alertEl);
                    bsAlert.close();
                } catch (err) {
                    // Ignorar si ya fue cerrada
                }
            }, 6000);
        });

        // 3. Modal de Confirmación Global (data-confirm en formularios o enlaces)
        const confirmModalEl = document.getElementById('sfConfirmModal');
        const confirmMessageEl = document.getElementById('sfConfirmModalMessage');
        const confirmTitleEl = document.getElementById('sfConfirmModalTitle');
        const confirmAcceptBtn = document.getElementById('sfConfirmModalAccept');
        let pendingConfirmAction = null;

        if (confirmModalEl && confirmAcceptBtn && typeof bootstrap !== 'undefined') {
            const bsConfirmModal = new bootstrap.Modal(confirmModalEl);

            function openConfirm(message, title, variant, onConfirm) {
                confirmTitleEl.textContent = title || 'Confirmar acción';
                confirmMessageEl.textContent = message || '¿Está seguro de continuar con esta acción?';
                confirmAcceptBtn.className = `btn btn-${variant || 'danger'} fw-semibold`;
                pendingConfirmAction = onConfirm;
                bsConfirmModal.show();
            }

            confirmAcceptBtn.addEventListener('click', function () {
                const action = pendingConfirmAction;
                pendingConfirmAction = null;
                bsConfirmModal.hide();
                if (typeof action === 'function') {
                    action();
                }
            });

            // Interceptar formularios con data-confirm
            document.addEventListener('submit', function (e) {
                const form = e.target;
                if (form.dataset && form.dataset.confirm && !form.dataset.confirmed) {
                    e.preventDefault();
                    openConfirm(
                        form.dataset.confirm,
                        form.dataset.confirmTitle,
                        form.dataset.confirmVariant || 'danger',
                        function () {
                            form.dataset.confirmed = 'true';
                            form.requestSubmit ? form.requestSubmit() : form.submit();
                        }
                    );
                }
            });

            // Interceptar enlaces/botones con data-confirm-href
            document.addEventListener('click', function (e) {
                const trigger = e.target.closest('[data-confirm-href]');
                if (!trigger) return;
                e.preventDefault();
                openConfirm(
                    trigger.dataset.confirm,
                    trigger.dataset.confirmTitle,
                    trigger.dataset.confirmVariant || 'danger',
                    function () {
                        window.location.href = trigger.dataset.confirmHref;
                    }
                );
            });
        }

        // 4. Prevención de doble envío y spinner en formularios POST
        document.querySelectorAll('form[method="post"], form[method="POST"]').forEach(function (form) {
            if (form.hasAttribute('data-no-loading')) return;

            form.addEventListener('submit', function (e) {
                // Si el formulario requiere confirmación y aún no fue confirmado, no bloquear aún
                if (form.dataset.confirm && !form.dataset.confirmed) return;
                if (e.defaultPrevented) return;
                if (form.dataset.submitting === 'true') {
                    e.preventDefault();
                    return;
                }

                form.dataset.submitting = 'true';
                const submitBtn = form.querySelector('button[type="submit"]:not(:disabled)');
                if (submitBtn) {
                    submitBtn.disabled = true;
                    const loadingText = submitBtn.dataset.loadingText || 'Procesando...';
                    submitBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${loadingText}`;
                }
            });
        });
    });
})();
