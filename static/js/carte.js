// Fond de carte commun, limité à la zone couverte (constante ZONE de base.html, calculée par zone.py).

/**
 * Crée une carte Leaflet bornée à l'Afrique de l'Ouest, le reste du monde étant masqué.
 * `libre` lève les limites, pour les anciennes annonces situées hors de la zone.
 */
function creerCarte(id, { libre = false } = {}) {
    const limites = L.latLngBounds(ZONE.limites);
    const map = L.map(id, libre ? {} : { maxBounds: limites, maxBoundsViscosity: 1 });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '© OpenStreetMap contributors',
        ...(libre ? {} : { bounds: limites })  // aucune tuile demandée hors de la zone
    }).addTo(map);
    if (libre) return map;

    map.fitBounds(limites);
    map.setMinZoom(map.getBoundsZoom(limites));
    fetch(ZONE.masque)
        .then(r => r.ok ? r.json() : Promise.reject(new Error(`masque : HTTP ${r.status}`)))
        .then(masque => L.geoJSON(masque, {
            interactive: false,
            style: { stroke: true, color: '#9aa19a', weight: 1, fillColor: '#e9e9e4', fillOpacity: 1 }
        }).addTo(map).bringToBack())
        .catch(e => console.error(e));  // la carte reste bornée sans le masque
    return map;
}
