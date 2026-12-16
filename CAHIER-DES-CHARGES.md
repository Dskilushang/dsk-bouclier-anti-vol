# 📋 Cahier des charges technique — Bouclier Anti-Vol

> Document de reprise : toute nouvelle session/agent doit lire ce document avant de
> travailler sur le projet. Dernière mise à jour : 16 décembre 2026.

---

## 1. Contexte et objectif

Projet destiné à **aider les victimes de vol de téléphone**. Constat de l'utilisateur :
en cas de vol, les autorités ne réagissent pas toujours, la confrontation directe est
dangereuse, et les outils de brouillage radio sont illégaux (demande initiale refusée
pour ce motif). La solution : une plateforme de suivi et de protection installée AVANT
le vol sur le téléphone de la victime.

**Note légale** : usage strictement réservé aux appareils dont on est propriétaire ou
avec l'accord de leur propriétaire (RGPD / lois sur la surveillance).

## 2. Périmètre fonctionnel (5 besoins initiaux)

| # | Besoin exprimé | Couverture | Limites |
|---|---|---|---|
| 1 | Localisation exacte et suivi | ✅ GPS haute précision, carte, trace, précision, batterie | Suivi arrière-plan limité sur iOS (PWA) |
| 2 | Photo du voleur (caméra frontale) envoyée par Gmail | ✅ Capture auto (2 min) + à la demande, galerie sur tableau de bord ; webhook Make/Zapier prévu pour relais Gmail | Gmail natif non intégré (nécessite un webhook) |
| 3 | Le voleur tente une réinitialisation | ✅ Réponse = FRP de Google (procédure détaillée dans le tableau de bord) | Fonction OS, pas de code applicatif |
| 4 | Téléphone inutilisable après vol, récupérable par le propriétaire | ✅ FRP + compte Google : seul le propriétaire peut réactiver après reset | Idem (fonction OS) |
| 5 | Effacement immédiat des données (images compromettantes) | ✅ Bouton « Effacer les données » : photos + positions supprimées du serveur ; effacement local sur l'appli | Effacement du téléphone entier = Google Find My Device (voir conseils) |

Commandes à distance supplémentaires : sirène 30 s, verrouillage de l'appli (PIN),
ping de position.

## 3. Architecture technique

```
Téléphone (PWA)                     Serveur                      Tableau de bord
app.html  ──── HTTPS/JSON API ───▶ app.py (Flask) ◀── HTTPS ──── dashboard.html
  GPS / caméra / sirène              SQLite (antivol.db)           carte / photos / commandes
  poll commandes (5 s)               uploads/ (photos .jpg)        poll (5 s)
```

- **Serveur** : Flask, fichier unique `app.py`, threadé, stockage SQLite + fichiers.
  Pas de framework front : JavaScript vanilla (zéro dépendance CDN).
- **Carte** : tuile OpenStreetMap, moteur « slippy map » écrit à la main (pas de Leaflet).
- **PWA** : `manifest.json` + `sw.js` (cache shell) → « Ajouter à l'écran d'accueil ».
- **Dépendances** : `flask`, `pillow` (icônes uniquement) — voir `requirements.txt`.

## 4. Modèle de données (SQLite : `antivol.db`)

| Table | Colonnes | Rôle |
|---|---|---|
| `settings` | key, value | code maître (hash PBKDF2-SHA256), webhook, secret HMAC, `webhook_include_image`, `signing_secret` |
| `devices` | device_id (uuid), name, token (uuid), created_at, last_seen | appareils protégés |
| `locations` | id, device_id, lat, lng, acc, battery, ts | positions GPS |
| `photos` | id, device_id, file, lat, lng, ts, auto | photos (fichiers dans `uploads/`, noms uuid) |
| `commands` | id, device_id, command, created_at, done | commandes en attente |
| `webhook_logs` | id, channel, event, device_id, status_code, ok, error, latency_ms, ts | journal des 50 derniers envois webhook/SMTP |
| `reports` | id, full_name, phone, email, brand_model, color, imei, has_sim, stolen_at, place, notes, status, created_at | signalements publics déposés sur `/urgence` |
| `photo_blobs` | file (PK), data (BLOB) | sauvegarde permanente des photos JPEG lorsque Turso est activé |

> **Stockage permanent gratuit (optionnel)** : si `TURSO_DATABASE_URL` et `TURSO_AUTH_TOKEN`
> sont définies, `turso_db.py` bascule automatiquement sur Turso (HTTP `/v2/pipeline`,
> zéro dépendance externe) pour la base **et** les photos (`photo_blobs`), permettant
> un déploiement 100 % gratuit et persistant sur Render Free.

## 5. API REST

Authentification **admin** : en-tête `X-Pin` (code maître, hashé PBKDF2-SHA256 salé ; migration auto depuis ancien SHA-256).
Authentification **appareil** : `device_id` + `token` (corps JSON ou en-têtes `X-Device`/`X-Token`).

| Méthode | Route | Qui | Rôle |
|---|---|---|---|
| GET | `/` | public | tableau de bord |
| GET | `/app` | public | appli téléphone (avec file hors ligne IndexedDB + Mode Perdu + alerte batterie faible) |
| GET | `/urgence` | public | page d'aide d'urgence (sans SIM, Google/Apple) + formulaire de signalement |
| GET | `/nuit` | public | Bouclier de nuit (bruit brun + journal de décibels local) |
| GET | `/healthz` | public | sonde de santé (version, DB, uptime) |
| GET | `/api/status` | public | première installation ? |
| POST | `/api/setup` | public (1 fois) | crée le code maître (rate limit) |
| POST | `/api/auth` | public | vérifie le code maître (rate limit) |
| POST | `/api/pin` | admin | change le code maître |
| GET/POST | `/api/settings` | admin | webhook Gmail, HMAC, base64, fréquences GPS/photo, seuil batterie, rétention, Mode Perdu |
| GET | `/api/webhook/logs` | admin | journal des 30 derniers envois webhook/SMTP |
| POST | `/api/webhook/test` | admin | test synchrone d'envoi webhook / SMTP (avec image test JPEG) |
| GET/POST | `/api/devices` | admin | liste / enregistre un appareil (jeton jamais exposé en GET, inclut `lost_mode`) |
| PATCH | `/api/devices/<id>` | admin | renomme un appareil |
| DELETE | `/api/devices/<id>` | admin | supprime appareil + données |
| GET | `/api/device-config` | appareil | synchronise fréquences, seuil batterie et état Mode Perdu |
| POST | `/api/alert` | appareil | alerte `low_battery` / `lost_seen` + notification Gmail |
| POST | `/api/report` | public | enregistre un signalement de vol (rate limit + honeypot) + notification Gmail |
| GET | `/api/reports` | admin | liste des 100 derniers signalements |
| PATCH/DELETE | `/api/reports/<id>` | admin | met à jour le statut (`nouveau`/`en_cours`/`clos`) ou supprime |
| GET | `/api/locations/<id>` | admin | 300 dernières positions |
| GET | `/api/export/<id>/pdf` | admin | export PDF du journal positions + photos (preuve plainte) |
| GET | `/api/photos/<id>` | admin | 200 dernières photos (URLs signées si `PROTECT_UPLOADS=1`) |
| DELETE | `/api/data/<id>` | admin | **effacement immédiat** photos + positions |
| POST | `/api/cmd` | admin | envoie `photo`/`siren`/`lock`/`lost`/`unlost`/`wipe`/`ping` |
| GET | `/api/cmds` | appareil | récupère les commandes en attente |
| POST | `/api/cmd-done` | appareil | acquitte une commande (scopée à l'appareil) |
| POST | `/api/loc` | appareil | envoie une position (coordonnées validées) |
| POST | `/api/photo` | appareil | envoie une photo (JPEG validé, taille max) + déclenche webhook / SMTP |

## 6. Frontends

**dashboard.html** — code maître (création au 1er lancement), cartes appareils (statut
GPS/batterie), carte OSM (glisser, zoom, trace, cercle de précision), galerie photos
(lightbox), boutons de commande, journal chronologique, champ webhook, panneau
« Conseils anti-vol » (FRP, Find My Device, IMEI, PIN SIM).

**app.html (PWA)** — écrans : enregistrement (nom + code maître), suivi (statuts GPS et
caméra, batterie, dernière synchro), verrouillage par code, effacement. Fonctions :
`watchPosition` haute précision (envoi dès 10 s), caméra frontale (capture 640 px JPEG
0.72, auto 2 min), sirène Web Audio (30 s), Wake Lock écran, polling commandes 5 s.

## 7. Sécurité

- Code maître : PBKDF2-SHA256 salé (migration auto depuis l'ancien SHA-256), jamais en clair dans la base ; comparaison en temps constant.
- Jeton unique par appareil (uuid) non exposé dans `GET /api/devices` ; noms de photos imprévisibles (uuid) ; validation des octets magiques JPEG et taille max.
- Limitation de débit sur `/api/auth` (10 / 5 min), `/api/setup`, `/api/webhook/test`, `/api/photo`.
- URLs photo signées HMAC (`PROTECT_UPLOADS=1` en production), en-têtes sécurité (`X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `HSTS` en HTTPS, `X-Frame-Options` avec `STRICT_FRAME_HEADERS=1`), CORS restreint par défaut.
- Protection XSS sur l'affichage des appareils ; `cmd-done` scopé par `device_id`.
- Rétention automatique des photos (`PHOTO_RETENTION_DAYS=30`).
- `.gitignore` exclut `antivol.db*`, `uploads/`, `backups/`, `.venv/`, `.env`.
- Production : `gunicorn.conf.py` (`gthread`, 1 worker / 8 threads pour SQLite) + `Dockerfile` + `docker-compose.yml` + `render.yaml` + `deploy/Caddyfile` + `deploy/nginx-antivol.conf` + `scripts/backup.py`.

## 8. État d'avancement

✅ Fonctionnel et testé de bout en bout (y compris webhook Gmail local, signatures HMAC, URLs signées, rate limiting, santé `/healthz`, Gunicorn et sauvegarde à chaud).
✅ Relais Gmail prêt (`integrations/google-apps-script-gmail.js`, `docs/WEBHOOK-GMAIL.md`, SMTP Gmail optionnel via env, bouton **Tester l'envoi** et journal dans le tableau de bord).
✅ Déploiement production préparé (`gunicorn.conf.py`, `Procfile`, `Dockerfile`, `docker-compose.yml`, `render.yaml`, `.env.example`, `deploy/Caddyfile`, `deploy/nginx-antivol.conf`, `scripts/backup.py`, `docs/DEPLOIEMENT.md`).

⚠️ Limites connues / action utilisateur restante :
- Renseigner sa propre URL Gmail (Apps Script / Make / Zapier / n8n) ou variables `SMTP_*` et déployer sur Render / VPS HTTPS.
- Pas de suivi en arrière-plan profond (PWA ; iOS très restrictif), sirène soumise à la politique audio du navigateur.

## 9. Feuille de route

1. ✅ Intégration webhook Gmail complète (Apps Script gratuit, Make/Zapier/n8n, SMTP optionnel, test + journal) — reste à coller son URL personnelle
2. ✅ Préparation déploiement production (gunicorn, Docker, Render, Caddy/Nginx HTTPS, durcissement sécurité, sauvegardes) — reste à choisir l'hébergeur
3. ✅ Export PDF du journal des positions et photos (`report_pdf.py`, `GET /api/export/<id>/pdf`, preuve pour plainte)
4. Capture silencieuse au déverrouillage (nécessitera une vraie appli Android)
5. ✅ Projet annexe **« Bouclier de nuit »** (`nuit.html`, route `/nuit` : bruit brun/rose/vent doux + minuteur + mesure dB locale + graphique + export CSV)
6. ❌ Refusé : brouilleur Bluetooth / attaques contre les appareils du voisin (illégal)

## 10. Procédure de reprise (nouvelle session)

1. Cloner le dépôt : `git clone https://github.com/Dskilushang/dsk-bouclier-anti-vol.git`
2. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
3. `.venv/bin/python app.py` → port 8000
4. Tester : créer le code maître sur `/`, enregistrer un appareil sur `/app`
5. Message de reprise conseillé à l'utilisateur :

> « Reprends le projet Bouclier Anti-Vol. Lis CAHIER-DES-CHARGES.md dans le dépôt
> dsk-bouclier-anti-vol, puis continuons la feuille de route. »
