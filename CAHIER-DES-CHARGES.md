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
| `settings` | key, value | code maître (hash), webhook |
| `devices` | device_id (uuid), name, token (uuid), created_at, last_seen | appareils protégés |
| `locations` | id, device_id, lat, lng, acc, battery, ts | positions GPS |
| `photos` | id, device_id, file, lat, lng, ts, auto | photos (fichiers dans `uploads/`, noms uuid) |
| `commands` | id, device_id, command, created_at, done | commandes en attente |

## 5. API REST

Authentification **admin** : en-tête `X-Pin` (code maître, hashé SHA-256 + sel).
Authentification **appareil** : `device_id` + `token` (corps JSON ou en-têtes `X-Device`/`X-Token`).

| Méthode | Route | Qui | Rôle |
|---|---|---|---|
| GET | `/` | public | tableau de bord |
| GET | `/app` | public | appli téléphone |
| GET | `/api/status` | public | première installation ? |
| POST | `/api/setup` | public (1 fois) | crée le code maître |
| POST | `/api/auth` | public | vérifie le code maître |
| GET/POST | `/api/settings` | admin | webhook de notification |
| GET/POST | `/api/devices` | admin | liste / enregistre un appareil |
| DELETE | `/api/devices/<id>` | admin | supprime appareil + données |
| GET | `/api/locations/<id>` | admin | 300 dernières positions |
| GET | `/api/photos/<id>` | admin | 200 dernières photos |
| DELETE | `/api/data/<id>` | admin | **effacement immédiat** photos + positions |
| POST | `/api/cmd` | admin | envoie `photo`/`siren`/`lock`/`wipe`/`ping` |
| GET | `/api/cmds` | appareil | récupère les commandes en attente |
| POST | `/api/cmd-done` | appareil | acquitte une commande |
| POST | `/api/loc` | appareil | envoie une position |
| POST | `/api/photo` | appareil | envoie une photo (base64 JPEG) + déclenche le webhook |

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

- Code maître : SHA-256 salé, jamais en clair dans la base.
- Jeton unique par appareil (uuid) ; noms de photos imprévisibles (uuid).
- `.gitignore` exclut `antivol.db`, `uploads/`, `.venv/`.
- **À durcir en production** : CORS actuellement ouvert (`*`), serveur de développement
  Flask → mettre gunicorn + HTTPS (obligatoire pour caméra/GPS), limite de débit,
  expiration des photos.

## 8. État d'avancement

✅ Fonctionnel et testé de bout en bout (scénario curl complet) : installation, code
maître (bon/mauvais code), enregistrement appareil, position, photo, liste avec
statistiques, commande sirène + polling, rejet de mauvais jeton, effacement des données,
toutes les pages servies (200).

⚠️ Limites connues : pas de suivi en arrière-plan profond (PWA ; iOS très restrictif),
sirène soumise à la politique audio du navigateur, serveur de développement, données
stockées dans le sandbox (faire un vrai déploiement pour la production).

## 9. Feuille de route

1. Configurer un scénario Make/Zapier → relais Gmail des photos (champ prévu dans le tableau de bord)
2. Déploiement production (gunicorn, HTTPS, hébergement durable) + sauvegardes
3. Export PDF du journal des positions (preuve pour plainte)
4. Capture silencieuse au déverrouillage (nécessitera une vraie applie Android)
5. Projet annexe **« Bouclier de nuit »** (masquage sonore anti-tapage, bruit brun + journal de décibels) : demandé par l'utilisateur mais jamais construit
6. ❌ Refusé : brouilleur Bluetooth / attaques contre les appareils du voisin (illégal)

## 10. Procédure de reprise (nouvelle session)

1. Cloner le dépôt : `git clone https://github.com/Dskilushang/dsk-bouclier-anti-vol.git`
2. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
3. `.venv/bin/python app.py` → port 8000
4. Tester : créer le code maître sur `/`, enregistrer un appareil sur `/app`
5. Message de reprise conseillé à l'utilisateur :

> « Reprends le projet Bouclier Anti-Vol. Lis CAHIER-DES-CHARGES.md dans le dépôt
> dsk-bouclier-anti-vol, puis continuons la feuille de route. »
