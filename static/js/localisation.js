// Carte de sélection de position des formulaires de dépôt et de modification.
document.addEventListener('DOMContentLoaded', () => {
    const latInput = document.getElementById('latitude');
    const lngInput = document.getElementById('longitude');
    const position = () => [parseFloat(latInput.value), parseFloat(lngInput.value)];
    const connue = position().every(Number.isFinite);

    // Sans position connue, vue d'ensemble de l'Afrique de l'Ouest et centrale
    const map = L.map('map').setView(connue ? position() : [7, 2], connue ? 15 : 4);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '© OpenStreetMap contributors'
    }).addTo(map);

    let marker = null;
    const placer = () => {
        const p = position();
        if (!p.every(Number.isFinite)) return;
        marker = marker ? marker.setLatLng(p) : L.marker(p).addTo(map);
    };
    placer();

    map.on('click', e => {
        const { lat, lng } = e.latlng.wrap();
        latInput.value = lat.toFixed(6);
        lngInput.value = lng.toFixed(6);
        placer();
    });
    [latInput, lngInput].forEach(input => input.addEventListener('change', placer));
});
