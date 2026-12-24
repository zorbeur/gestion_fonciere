// Copie de node_modules vers static/vendor les seuls fichiers servis au navigateur.
import { cpSync, mkdirSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';

const CIBLE = join('static', 'vendor');
const FICHIERS = {
    'bootstrap/bootstrap.min.css': 'bootstrap/dist/css/bootstrap.min.css',
    'bootstrap/bootstrap.bundle.min.js': 'bootstrap/dist/js/bootstrap.bundle.min.js',
    'leaflet/leaflet.css': 'leaflet/dist/leaflet.css',
    'leaflet/leaflet.js': 'leaflet/dist/leaflet.js',
    'leaflet/images': 'leaflet/dist/images',
    'markercluster/MarkerCluster.css': 'leaflet.markercluster/dist/MarkerCluster.css',
    'markercluster/MarkerCluster.Default.css': 'leaflet.markercluster/dist/MarkerCluster.Default.css',
    'markercluster/leaflet.markercluster.js': 'leaflet.markercluster/dist/leaflet.markercluster.js',
    'geoman/leaflet-geoman.css': '@geoman-io/leaflet-geoman-free/dist/leaflet-geoman.css',
    'geoman/leaflet-geoman.min.js': '@geoman-io/leaflet-geoman-free/dist/leaflet-geoman.min.js',
    'chart/chart.umd.js': 'chart.js/dist/chart.umd.js',
    'fontawesome/css/all.min.css': '@fortawesome/fontawesome-free/css/all.min.css',
    'fontawesome/webfonts': '@fortawesome/fontawesome-free/webfonts',
    'dm-sans/opsz.css': '@fontsource-variable/dm-sans/opsz.css',
    'dm-sans/files': '@fontsource-variable/dm-sans/files',
    'syne/700.css': '@fontsource/syne/700.css',
    'syne/files': '@fontsource/syne/files',
};

rmSync(CIBLE, { recursive: true, force: true });
for (const [cible, source] of Object.entries(FICHIERS)) {
    const chemin = join(CIBLE, cible);
    mkdirSync(dirname(chemin), { recursive: true });
    cpSync(join('node_modules', source), chemin, { recursive: true });
}
console.log(`${Object.keys(FICHIERS).length} éléments copiés dans ${CIBLE}`);
