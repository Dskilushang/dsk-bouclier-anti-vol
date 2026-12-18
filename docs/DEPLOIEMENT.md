# Guide de déploiement en production — Bouclier Anti-Vol

En production, **HTTPS est obligatoire** : sans HTTPS, les navigateurs mobiles
bloquent la géolocalisation GPS et la caméra frontale (`getUserMedia`).

Le serveur de développement Flask est remplacé par **Gunicorn** (`gunicorn.conf.py`,
mode `gthread` avec 1 worker et 8 threads pour respecter la concurrence SQLite).

---

## Option 0 — Render Free + Turso (100 % gratuit, SANS carte bancaire, persistant)

Recommandé si vous n'avez pas de carte bancaire internationale :
- **Render Web Service (Free)** : HTTPS automatique, **ne passez pas par Blueprint**.
  - Build : `pip install -r requirements.txt`
  - Start : `gunicorn -c gunicorn.conf.py app:app`
- **Turso (Free)** : 5 Go SQLite gratuits sans carte. Créez une base `bouclier-anti-vol`,
  générez un token puis ajoutez dans Render → **Environment** :
  - `TURSO_DATABASE_URL` (`libsql://...turso.io`)
  - `TURSO_AUTH_TOKEN` (votre token secret)
- Vérifiez sur `/healthz` : `"storage": "turso"` confirme que la base et les photos
  (`photo_blobs`) survivent aux redémarrages et redéploiements Render.
- Pour la v1.4, configurez aussi `PUBLIC_BASE_URL=https://votre-service.onrender.com` si vous voulez que les QR des PDF pointent toujours vers l'URL publique attendue (à défaut, l'application utilise l'hôte HTTPS reçu).

### Vérification IMEI et dossiers PDF (v1.4)

Après déploiement, ouvrez `/verifier` pour tester un IMEI valide. Le registre est celui des
signalements déposés auprès de DSK uniquement, pas une liste mondiale/GSMA ni une interface
de blocage opérateur. Une réponse « aucun signalement » ne certifie pas qu'un appareil est
légitime. Le formulaire ne permet pas de joindre de fichiers : l'administrateur peut changer
l'état après avoir examiné des justificatifs obtenus séparément; « documents examinés par DSK » ne vaut pas validation
par la Police, le S.I.C. ou un opérateur.

Depuis un signalement dans le tableau de bord, utilisez **Dossier + demande opérateur**.
Le PDF est un modèle à compléter et à remettre directement à l'opérateur/aux autorités.
Le QR permet de contrôler les empreintes SHA-256 stockées par DSK et d'afficher le hash du
PDF original; ce n'est ni une signature électronique qualifiée ni une preuve officielle.
Si vous supprimez le signalement ou effacez les données de l'appareil, les enregistrements
QR liés sont supprimés aussi : les copies PDF déjà téléchargées ne seront alors plus
vérifiables en ligne. Téléchargez et conservez le dossier avant tout effacement nécessaire.

---

## Option 1 — Render.com (la plus simple, avec disque payant)

Le dépôt inclut un fichier [`render.yaml`](../render.yaml) prêt à l'emploi :

1. Créez un compte sur <https://render.com> et connectez le dépôt GitHub `Dskilushang/dsk-bouclier-anti-vol`.
2. Choisissez **New → Blueprint** : Render détecte `render.yaml`.
   - HTTPS automatique inclus.
   - Disque persistant de 1 Go monté sur `/data` (conserve `antivol.db` et `uploads/`).
   - `SECRET_KEY` généré automatiquement.
   - Santé vérifiée sur `/healthz`.
3. *(Optionnel)* Ajoutez les variables `SMTP_*` pour l'envoi direct Gmail, ou configurez le webhook depuis le tableau de bord.
4. Ouvrez l'URL HTTPS générée, créez votre code maître sur `/`, puis ouvrez `/app` sur le téléphone.

---

## Option 2 — VPS Ubuntu + Docker Compose + Caddy (HTTPS automatique)

Idéal sur un VPS pas cher (Hetzner, OVH, DigitalOcean, Scaleway…).

```bash
# 1. Cloner et configurer
git clone https://github.com/Dskilushang/dsk-bouclier-anti-vol.git
cd dsk-bouclier-anti-vol
cp .env.example .env
# Générez une vraie SECRET_KEY et éditez PUBLIC_BASE_URL :
python3 -c "import secrets; print(secrets.token_hex(32))"
nano .env

# 2. Adapter deploy/Caddyfile avec votre domaine, puis décommenter le service caddy dans docker-compose.yml

# 3. Démarrer
docker compose up -d --build
docker compose ps
```

Caddy obtient et renouvelle automatiquement le certificat HTTPS Let's Encrypt.

---

## Option 3 — VPS Ubuntu + Gunicorn + Nginx + Certbot

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export ANTIVOL_DATA_DIR=/var/lib/bouclier-anti-vol
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export PROTECT_UPLOADS=1
export STRICT_FRAME_HEADERS=1
export TRUST_PROXY=1
.venv/bin/gunicorn -c gunicorn.conf.py app:app
```

Installez [`deploy/nginx-antivol.conf`](../deploy/nginx-antivol.conf) dans
`/etc/nginx/sites-available/antivol`, puis lancez :

```bash
sudo ln -s /etc/nginx/sites-available/antivol /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d antivol.votre-domaine.com
```

---

## Sauvegardes et restauration

Un script de sauvegarde à chaud (SQLite online backup + dossier `uploads/`) est fourni :

```bash
# Sauvegarde manuelle (conserve les 7 dernières archives par défaut)
ANTIVOL_DATA_DIR=/data BACKUP_DIR=/backups python3 scripts/backup.py

# Avec Docker Compose (exemple crontab quotidien à 03h00)
0 3 * * * docker exec bouclier-anti-vol python scripts/backup.py
```

**Restauration** : arrêtez le service, extrayez l'archive `.tar.gz` dans
`ANTIVOL_DATA_DIR` (`antivol.db` + `uploads/`), supprimez d'éventuels anciens
fichiers `antivol.db-wal` / `antivol.db-shm`, puis redémarrez le service.

---

## Checklist sécurité pré-production

- [x] Serveur WSGI **Gunicorn** (plus de serveur dev Flask)
- [x] Hashage du code maître avec **PBKDF2-SHA256 salé** (migration auto depuis l'ancien SHA-256)
- [x] Limitation de débit sur `/api/auth` (10 essais / 5 min) et `/api/photo`
- [x] Validation JPEG + taille maximale sur `/api/photo`
- [x] URLs photo signées HMAC (`PROTECT_UPLOADS=1`)
- [x] Protection XSS et correction du badge d'état hors ligne dans le tableau de bord
- [x] CORS restreint par défaut à la même origine
- [x] Rétention automatique des photos (`PHOTO_RETENTION_DAYS=30`)
- [x] En-têtes de sécurité (`X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `HSTS` en HTTPS, `X-Frame-Options` avec `STRICT_FRAME_HEADERS=1`)
- [ ] Nom de domaine HTTPS actif (requis par iOS/Android pour GPS et caméra)
- [ ] Code maître fort (6+ chiffres) choisi au premier lancement
- [ ] Webhook Gmail (ou SMTP) testé depuis le bouton **Tester l'envoi**
- [ ] Sauvegardes automatiques chiffrées/hors-serveur activées

> **Évolution multi-utilisateurs** : si le projet doit un jour protéger plusieurs
> comptes utilisateurs indépendants, migrer SQLite vers PostgreSQL (ex. Supabase)
> et les fichiers `uploads/` vers un stockage objet privé.
