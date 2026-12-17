# 🛡️ Bouclier Anti-Vol

Plateforme anti-vol pour téléphone : localisation en direct, photos de la personne qui
détient le téléphone, commandes à distance et effacement immédiat des données.

## 📁 Structure du projet

Tous les fichiers sont à la racine du dépôt (aucun sous-dossier nécessaire) :

| Fichier | Rôle |
|---|---|
| `app.py` | Serveur Flask et API (SQLite local ou Turso selon configuration) |
| `dashboard.html` | Tableau de bord web : carte en direct, galerie photos, commandes à distance |
| `app.html` | Appli téléphone (PWA) : GPS, caméra frontale, sirène, verrouillage, effacement |
| `manifest.json` | Configuration « installer sur l'écran d'accueil » (PWA) |
| `sw.js` | Service worker : fonctionnement hors ligne de l'appli |
| `icon-192.png` / `icon-512.png` | Icônes de l'application |
| `make_icon.py` | Script qui régénère les icônes |
| `turso_db.py` | Client HTTP léger Turso (SQLite persistant gratuit sur Render Free) |
| `report_pdf.py` | Génération de rapports PDF (positions + photos) pour dépôt de plainte |
| `urgence.html` | Page publique d'urgence (`/urgence`) : aide sans SIM (Google/Apple) + signalement |
| `nuit.html` | Bouclier de nuit (`/nuit`) : bruit brun/rose/vent + mesure et journal dB (local) |
| `requirements.txt` | Dépendances Python (flask, pillow, gunicorn, fpdf2) |
| `integrations/google-apps-script-gmail.js` | Relais Gmail gratuit prêt à copier dans Google Apps Script |
| `docs/WEBHOOK-GMAIL.md` | Guide de configuration Gmail (Apps Script, Make, Zapier, n8n, SMTP) |
| `gunicorn.conf.py`, `Procfile`, `Dockerfile`, `docker-compose.yml`, `render.yaml` | Déploiement production |
| `deploy/Caddyfile`, `deploy/nginx-antivol.conf` | Reverse proxy HTTPS de production |
| `scripts/backup.py` | Sauvegarde SQLite locale uniquement (refuse explicitement le mode Turso) |
| `docs/DEPLOIEMENT.md` | Guide de déploiement, sauvegardes et checklist sécurité |
| `.env.example` | Modèle des variables d'environnement de production |

## 🚀 Installation

```bash
pip install -r requirements.txt
python app.py
```

- Tableau de bord : `http://localhost:8000`
- Appli téléphone : `http://localhost:8000/app`

Au premier lancement, créez votre **code maître** sur le tableau de bord, puis activez
le téléphone depuis l'appli avec ce même code.

## ✅ Fonctionnalités

1. **Localisation exacte et suivi** — GPS haute précision, carte avec trace et cercle de précision
2. **Photos** — caméra frontale : capture automatique toutes les 2 min + capture à la demande
3. **Anti-reset** — protégé par la fonction FRP de Google (voir « Conseils anti-vol » du tableau de bord)
4. **Téléphone inutilisable après vol** — FRP + compte Google : seul le propriétaire peut le réactiver
5. **Effacement immédiat** — suppression en un clic des photos et positions stockées (images compromettantes)

Commandes à distance : photo, sirène 30 s, verrouillage de l'appli, actualisation de position, effacement.

## 🔐 Sécurité

- Code maître requis pour le tableau de bord (jamais stocké en clair)
- Jeton unique par appareil pour l'envoi des données
- Webhook optionnel (Make/Zapier) pour relayer les photos vers Gmail
- **À utiliser uniquement sur votre propre téléphone ou avec l'accord de son propriétaire**

## 🧭 Reprise de développement (pour une nouvelle session)

**Lire d'abord [`CAHIER-DES-CHARGES.md`](CAHIER-DES-CHARGES.md)** : spécifications
complètes, modèle de données, API, sécurité et feuille de route.

État de validation : les contrôles automatisés et la sécurité doivent être vérifiés sur la branche et l'environnement de déploiement avant toute mise en production.
- Relais Gmail prêt : voir [`docs/WEBHOOK-GMAIL.md`](docs/WEBHOOK-GMAIL.md) et [`integrations/google-apps-script-gmail.js`](integrations/google-apps-script-gmail.js) (ou SMTP Gmail direct via variables d'environnement)
- Déploiement production prêt : voir [`docs/DEPLOIEMENT.md`](docs/DEPLOIEMENT.md) (`gunicorn.conf.py`, `Dockerfile`, `docker-compose.yml`, `render.yaml`, `scripts/backup.py`)
- Export PDF du journal (positions + photos) : bouton **« Export PDF du journal »** dans le tableau de bord (`GET /api/export/<id>/pdf`)
- Bouclier de nuit (masquage sonore anti-tapage + journal de décibels local) : accessible sur `/nuit`
- Reste à faire côté utilisateur : coller votre URL Gmail personnelle et choisir l'hébergeur HTTPS


## Stockage et sauvegardes

- Configurez **les deux** variables `TURSO_DATABASE_URL` et `TURSO_AUTH_TOKEN`, ou aucune. Une configuration partielle arrête maintenant le démarrage au lieu de basculer silencieusement vers SQLite.
- Le script `scripts/backup.py` ne sauvegarde que SQLite local. En mode Turso, il s'arrête volontairement avec un code d'erreur : il ne produit pas une archive incomplète présentée comme une sauvegarde valide.
- Avant production, définissez et testez une procédure d'export/restauration Turso couvrant les tables et les blobs `photo_blobs`. La sauvegarde Turso automatisée n'est pas fournie par ce script.
- Les écritures Turso ne sont plus automatiquement répétées après une erreur réseau ambiguë. L'appelant doit vérifier l'état avant de relancer une opération.

## Webhooks sortants

Les cibles webhook sont refusées si une adresse DNS résolue n'est pas globalement routable, si la résolution DNS échoue, ou si l'URL contient des identifiants. Les redirections HTTP sont désactivées. `ALLOW_LOCAL_WEBHOOK=1` désactive volontairement cette restriction et ne doit pas être activé sur un service public. Une protection complète contre le DNS rebinding exige également des règles de sortie réseau (egress) au niveau de l'hébergeur.

## Tests de développement

```bash
python -m pip install -r requirements-dev.txt
ruff check --select E9,F63,F7,F82 app.py turso_db.py scripts tests
pytest -q
```
