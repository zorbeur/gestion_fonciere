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
