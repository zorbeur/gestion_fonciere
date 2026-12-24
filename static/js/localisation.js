// Localisation d'un bien dans les formulaires : position simple, ou contour dessiné ou importé.
document.addEventListener('DOMContentLoaded', () => {
    const $ = id => document.getElementById(id);
    const latInput = $('latitude'), lngInput = $('longitude'), champ = $('contour');
    const info = $('infoContour'), btnTracer = $('btnTracer'), btnEffacer = $('btnEffacer'), btnSurface = $('btnSurface');
    const STYLE = { color: '#0b4f44', weight: 3, fillOpacity: 0.2 };
    const position = () => [parseFloat(latInput.value), parseFloat(lngInput.value)];
    const connue = position().every(Number.isFinite);

    const map = creerCarte('map');
    if (connue) map.setView(position(), 15);

    let marker = null, contour = null, surface = null, demande = 0;

    // --- Position simple
    const placer = () => {
        const p = position();
        if (contour || !p.every(Number.isFinite)) return;
        marker = marker ? marker.setLatLng(p) : L.marker(p).addTo(map);
    };
    map.on('click', e => {
        if (contour || map.pm?.globalDrawModeEnabled()) return;
        const { lat, lng } = e.latlng.wrap();
        latInput.value = lat.toFixed(6);
        lngInput.value = lng.toFixed(6);
        placer();
    });
    // Sans position, le choix du pays recentre la carte. Sans animation : Leaflet ignore
    // tout cadrage demandé pendant un zoom animé, dont celui d'un contour importé aussitôt
    const cadrerPays = () => {
        const limites = ZONE.pays[$('pays').value];
        if (limites && !contour && !marker) map.fitBounds(limites, { animate: false });
    };
    $('pays').addEventListener('change', cadrerPays);
    [latInput, lngInput].forEach(input => input.addEventListener('change', placer));

    // --- Contour
    const dire = (message, erreur = false) => {
        info.textContent = message;
        info.classList.toggle('text-danger', erreur);
    };

    function effacer() {
        demande++;  // ignore la réponse d'une analyse encore en cours
        contour?.remove();
        contour = null;
        champ.value = '';
        latInput.readOnly = lngInput.readOnly = false;
        btnEffacer.hidden = btnSurface.hidden = true;
        btnTracer.hidden = !map.pm;
    }

    /** Fait contrôler le contour par le serveur, seule référence pour la surface et la validité. */
    async function analyser(corps) {
        const numero = ++demande;
        try {
            const data = await (await apiFetch('/api/contour', { method: 'POST', body: corps })).json();
            if (numero !== demande) return null;
            if (!data.success) {
                btnSurface.hidden = true;
                dire(data.message, true);
                return null;
            }
            latInput.value = data.latitude;
            lngInput.value = data.longitude;
            surface = data.surface;
            if (!$('pays').value) $('pays').value = data.pays;
            const lisible = surface.toLocaleString('fr-FR');
            dire(`Surface du contour : ${lisible} m². Déplacez un sommet pour corriger.`);
            btnSurface.textContent = `Utiliser ${lisible} m² comme superficie`;
            btnSurface.hidden = false;
            return data;
        } catch (e) {
            console.error(e);
            if (numero === demande) dire('Contour non vérifié : connexion impossible.', true);
            return null;
        }
    }

    const verifier = () => {
        // Rempli tout de suite : un envoi du formulaire pendant l'analyse ne perd pas le tracé
        champ.value = JSON.stringify(contour.toGeoJSON(7).geometry);
        const corps = new FormData();
        corps.append('contour', champ.value);
        return analyser(corps);
    };

    function adopter(calque) {
        marker?.remove();
        marker = null;
        contour = calque;
        latInput.readOnly = lngInput.readOnly = true;
        btnTracer.hidden = true;
        btnEffacer.hidden = false;
        if (contour.pm) {
            contour.pm.enable({ allowSelfIntersection: false, snappable: false });
            contour.on('pm:edit', verifier);
        }
    }

    const afficher = geometrie => {
        adopter(L.geoJSON(geometrie, { style: STYLE }).getLayers()[0].addTo(map));
        map.fitBounds(contour.getBounds(), { padding: [30, 30], maxZoom: 18, animate: false });
    };

    if (map.pm) {
        map.pm.setLang('fr');
        map.on('pm:create', ({ layer }) => {
            adopter(layer);
            verifier();
        });
        map.on('pm:drawend', () => { btnTracer.textContent = 'Tracer le contour'; });
    }
    btnTracer.hidden = !map.pm;  // bibliothèque de tracé indisponible : l'import reste possible

    btnTracer.addEventListener('click', () => {
        if (map.pm.globalDrawModeEnabled()) {
            map.pm.disableDraw();
            dire('');
            return;
        }
        map.pm.enableDraw('Polygon', { allowSelfIntersection: false, snappable: false, pathOptions: STYLE,
                                       templineStyle: STYLE, hintlineStyle: { ...STYLE, dashArray: '5,5' } });
        btnTracer.textContent = 'Annuler le tracé';
        dire('Touchez chaque borne dans l\'ordre, puis revenez sur la première pour fermer.');
    });

    btnEffacer.addEventListener('click', () => {
        effacer();
        placer();
        dire('Contour effacé. Il sera retiré à l\'enregistrement.');
    });

    btnSurface.addEventListener('click', () => { $('superficie').value = surface; });

    $('fichierContour').addEventListener('change', async e => {
        const fichier = e.target.files[0];
        if (!fichier) return;
        const corps = new FormData();
        corps.append('fichier', fichier);
        e.target.value = '';  // permet de réimporter le même fichier après correction
        const data = await analyser(corps);
        if (!data) return;
        if (map.pm) map.pm.disableDraw();
        contour?.remove();
        champ.value = JSON.stringify(data.contour);
        afficher(data.contour);
    });

    if (champ.value) {
        try {
            afficher(JSON.parse(champ.value));
            verifier();
        } catch {
            effacer();
        }
    }
    placer();
    cadrerPays();
});
