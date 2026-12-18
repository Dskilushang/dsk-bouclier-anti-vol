# 🛡️ Bouclier Anti-Vol

Plateforme d'aide au propriétaire d'un téléphone : tableau de bord, commandes de la PWA activée avant un incident, journal de positions/photos, alertes e-mail et outils de signalement. Elle ne remplace pas les services Google/Apple, les opérateurs, la Police ou le S.I.C.

## 📁 Structure du projet

| Fichier | Rôle |
|---|---|
| `app.py` | Serveur Flask, API, migrations SQLite/Turso et vérification IMEI |
| `dashboard.html` | Tableau de bord, appareils, signalements, journal des recherches IMEI et exports PDF |
| `app.html` | PWA du téléphone (GPS/caméra selon permissions et fonctionnement du navigateur) |
| `urgence.html` | Actions immédiates, liens Google/Apple et formulaire de signalement |
| `verifier.html` | Page publique `/verifier` : vérification Luhn et recherche indicative dans le registre DSK |
| `report_pdf.py` | Rapports d'appareil, dossier de signalement et page QR/empreintes SHA-256 |
| `turso_db.py` | Client HTTP Turso/libSQL sans dépendance externe |
| `manifest.json`, `sw.js` | Configuration et cache de la PWA |
| `nuit.html` | Bouclier de nuit (bruit et journal local) |
| `integrations/google-apps-script-gmail.js` | Relais Gmail optionnel via Apps Script |
| `requirements.txt` | Dépendances Python (Flask, Pillow, Gunicorn, fpdf2, qrcode) |
| `docs/WEBHOOK-GMAIL.md`, `docs/DEPLOIEMENT.md` | Guides Gmail et déploiement |

## 🚀 Installation

```bash
pip install -r requirements.txt
python app.py
```

- Tableau de bord : `http://localhost:8000`
- Appli téléphone : `http://localhost:8000/app`
- Aide d'urgence : `http://localhost:8000/urgence`
- Vérificateur indicatif IMEI : `http://localhost:8000/verifier`

En production, utilisez HTTPS. Au premier lancement, créez votre code maître, puis activez la PWA `/app` sur le téléphone avec le consentement de son propriétaire.

## ✅ Fonctionnalités

- **Protection par PWA activée au préalable** : commandes, positions et photos reçues lorsque l'application fonctionne, que le téléphone est connecté et que les permissions sont accordées. Le navigateur ne garantit pas le suivi écran éteint ou après fermeture, retrait SIM, perte de réseau ou réinitialisation.
- **Alertes Gmail** : webhook Apps Script ou SMTP si configuré.
- **Stockage** : SQLite local ou Turso/libSQL distant, dont la persistance des photos JPEG.
- **Signalements publics** : `/urgence` enregistre les informations privées côté serveur et notifie l'administrateur si le relais est actif.
- **Contrôle IMEI (`/verifier`)** : vérifie le format 15 chiffres et le chiffre de contrôle Luhn, puis indique seulement si un signalement est présent dans le registre DSK. Une recherche d'un IMEI signalé est journalisée et une alerte e-mail est envoyée (avec temporisation anti-spam d'une heure si le webhook/SMTP fonctionne).
- **PDF de dossier** : le tableau de bord peut produire un dossier de signalement avec une demande à compléter pour l'opérateur/les autorités, ainsi que le journal d'appareil. Le QR ouvre une vérification en ligne des empreintes du snapshot et du PDF.

### Limites à connaître

- Le registre DSK est **un registre privé de signalements**, pas une base mondiale GSMA/opérateur et pas une décision officielle. Un résultat positif peut être contesté; « aucun signalement » ne garantit pas qu'un appareil est propre.
- DSK ne localise pas un téléphone à partir de son IMEI, d'un numéro de téléphone ou d'un compte Gmail, et ne bloque pas l'IMEI sur les réseaux.
- Le PDF est un document d'aide généré par DSK, pas un procès-verbal, une plainte officielle ni une signature électronique qualifiée. L'empreinte SHA-256 contrôle techniquement le contenu archivé; elle ne prouve pas que le vol a eu lieu ou que les déclarations sont vraies. La demande de blocage doit être déposée directement auprès de l'opérateur ou de l'autorité compétente. Supprimer le signalement ou effacer les données d'un appareil supprime aussi les enregistrements QR associés.
- Le contrôle des signalements IMEI est conservateur : un nouveau signalement est marqué **non vérifié**. Le formulaire ne téléverse pas de justificatifs; l'administrateur peut marquer les documents examinés après les avoir obtenus séparément. Cela ne vaut pas validation par la Police, le S.I.C. ou un opérateur.
- N'utilisez la localisation et la caméra que sur votre propre appareil ou avec le consentement explicite du propriétaire. Ne confrontez pas un suspect seul.

## 🔐 Sécurité et données

- Code maître hashé, jeton d'appareil, limitation de débit et en-têtes de sécurité.
- Les recherches IMEI et leur résultat sont visibles uniquement dans le tableau de bord protégé. L'adresse IP sert temporairement au rate limit, mais n'est pas ajoutée au journal IMEI ni à l'e-mail; les journaux techniques de l'hébergeur peuvent suivre leurs propres règles.
- La page publique ne révèle ni le nom ni les coordonnées de la personne ayant soumis un signalement.
- Les URL de webhook, mots de passe, tokens et informations personnelles ne doivent jamais être ajoutés au dépôt Git.

## Déploiement

Consultez [`docs/DEPLOIEMENT.md`](docs/DEPLOIEMENT.md) pour Render + Turso sans carte bancaire, Docker ou VPS. Après déploiement, vérifiez `/healthz` et configurez le webhook Gmail depuis le tableau de bord.
