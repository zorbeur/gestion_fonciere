// Utilitaires partagés, chargés avant les scripts de page.

/** fetch() vers l'API interne, avec le jeton CSRF attendu par Flask-WTF. */
function apiFetch(url, options = {}) {
    const token = document.querySelector('meta[name="csrf-token"]').content;
    return fetch(url, {
        ...options,
        headers: { ...(options.headers || {}), 'X-CSRFToken': token }
    });
}

/** Échappe une valeur avant insertion dans du HTML (popups Leaflet notamment). */
function escapeHtml(value) {
    const div = document.createElement('div');
    div.textContent = value ?? '';
    return div.innerHTML;
}

// Ouvre l'onglet désigné par l'ancre de l'URL (retour après une action, lien direct)
document.addEventListener('DOMContentLoaded', () => {
    if (!/^#tab-[\w-]+$/.test(location.hash)) return;
    const onglet = document.querySelector(`[data-bs-toggle="tab"][data-bs-target="${location.hash}"]`);
    if (onglet) bootstrap.Tab.getOrCreateInstance(onglet).show();
});
