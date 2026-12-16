# Configuration du webhook Gmail — Bouclier Anti-Vol

Le serveur Bouclier Anti-Vol envoie un événement JSON à chaque photo capturée
(automatique ou à la demande) vers l'URL de webhook configurée dans le tableau
de bord, ou directement par SMTP Gmail en production.

Quatre options sont prêtes à l'emploi.

---

## Option A — Google Apps Script (gratuit, recommandé)

Aucun compte tiers (Make/Zapier) ni mot de passe Gmail requis.

1. Ouvrez <https://script.google.com/> avec votre compte Gmail et cliquez sur **Nouveau projet**.
2. Copiez tout le contenu de [`integrations/google-apps-script-gmail.js`](../integrations/google-apps-script-gmail.js) dans `Code.gs`.
3. Remplacez `DEST_EMAIL` par votre adresse Gmail.
4. *(Recommandé)* Renseignez une clé aléatoire dans `SHARED_KEY`.
5. Cliquez sur **Déployer → Nouveau déploiement** :
   - Type : **Application Web**
   - Exécuter en tant que : **Moi**
   - Qui a accès : **Tout le monde**
6. Autorisez l'envoi Gmail lorsque Google le demande, puis copiez l'URL `https://script.google.com/macros/s/.../exec`.
   - Si vous avez défini `SHARED_KEY`, ajoutez `?key=VOTRE_CLE` à la fin de l'URL.
7. Dans le tableau de bord Bouclier Anti-Vol → **Notifications par e-mail (Gmail)** :
   - Collez l'URL.
   - Laissez cochée l'option **Inclure la photo en base64** (permet la pièce jointe directe).
   - Cliquez sur **Enregistrer**, puis sur **Tester l'envoi**.

> **Note de sécurité** : Google Apps Script n'expose pas les en-têtes HTTP
> personnalisés (`X-Webhook-Secret`) dans `doPost(e)`. Utilisez donc `?key=...`
> dans l'URL plutôt que le champ « Secret HMAC ».

---

## Option B — Make.com (Custom Webhook → Gmail)

1. Créez un nouveau scénario sur Make.com.
2. Module 1 : **Webhooks → Custom webhook** → copiez l'URL `https://hook...`.
3. Collez cette URL dans le tableau de bord, enregistrez et cliquez sur **Tester l'envoi** (cela permet à Make de détecter automatiquement la structure JSON).
4. Module 2 : **Gmail → Send an Email** :
   - **To** : votre adresse Gmail
   - **Subject** : `{{1.subject}}`
   - **Content** :
     ```
     Appareil : {{1.device}}
     Date : {{1.timestamp_local}}
     Position : {{1.maps_url}}
     Lien photo : {{1.url}}
     ```
   - **Attachments** (optionnel) :
     - File name : `{{1.filename}}`
     - Data : `toBinary({{1.image_base64}}; base64)`
5. Activez le scénario.

---

## Option C — Zapier ou n8n

- **Zapier** : `Webhooks by Zapier → Catch Hook` puis `Gmail → Send Email` avec `subject`, `timestamp_local`, `maps_url`, `url`.
- **n8n** : nœud `Webhook` (méthode `POST`), optionnellement nœud de vérification HMAC sur l'en-tête `X-Webhook-Signature`, puis nœud `Gmail` (ou `Send Email`) avec la pièce jointe construite depuis `image_base64`.

> Si n8n tourne dans le même réseau Docker que Bouclier Anti-Vol (ex. `http://n8n:5678/webhook/...`), définissez `ALLOW_LOCAL_WEBHOOK=1` dans `.env`.

---

## Option D — SMTP Gmail direct (production, sans webhook)

Sur un serveur de production (Render, Railway, VPS Docker), vous pouvez aussi
envoyer les photos directement via SMTP Gmail sans service intermédiaire :

1. Activez la validation en 2 étapes sur votre compte Google.
2. Créez un **mot de passe d'application** dans Google Account → Sécurité.
3. Définissez ces variables d'environnement (jamais dans Git !) :
   ```env
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=votre-adresse@gmail.com
   SMTP_PASS=votre-mot-de-passe-application
   SMTP_TO=destinataire@gmail.com
   ```
4. Redémarrez le serveur : le badge affiche **SMTP Gmail actif**. Le bouton
   **Tester l'envoi** teste aussi l'envoi SMTP si aucun webhook n'est renseigné.

---

## Référence du payload JSON

```json
{
  "type": "photo",
  "event": "photo",
  "subject": "[Bouclier Anti-Vol] Photo auto — Téléphone",
  "device": "Téléphone",
  "device_id": "a1b2c3...",
  "url": "https://votre-domaine.example/uploads/....jpg?exp=...&sig=...",
  "filename": "....jpg",
  "ts": 1797396000000,
  "timestamp_iso": "2026-12-16T04:40:00Z",
  "timestamp_local": "16/12/2026 04:40:00 UTC",
  "lat": -8.8383,
  "lng": 13.2344,
  "maps_url": "https://www.google.com/maps?q=-8.838300,13.234400",
  "auto": true,
  "image_base64": "/9j/4AAQ...",
  "image_mime": "image/jpeg"
}
```

### En-têtes HTTP envoyés

- `Content-Type: application/json`
- `User-Agent: BouclierAntiVol/1.1.0`
- Si un secret HMAC est configuré dans le tableau de bord :
  - `X-Webhook-Secret: <secret>`
  - `X-Webhook-Signature: sha256=<HMAC-SHA256 hex du corps brut>`

### Retry et journal

- En cas d'erreur réseau ou HTTP 5xx, le serveur réessaie une fois après 2 secondes.
- Les 50 derniers envois sont conservés dans la table SQLite `webhook_logs` (les 5 plus récents apparaissent directement dans le tableau de bord).
