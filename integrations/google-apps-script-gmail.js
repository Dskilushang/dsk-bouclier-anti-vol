/**
 * Bouclier Anti-Vol — Relais Gmail gratuit via Google Apps Script
 * ----------------------------------------------------------------
 * Déploiement (3 minutes, 100 % gratuit, sans Make ni Zapier) :
 *   1. Rendez-vous sur https://script.google.com/ -> « Nouveau projet »
 *   2. Remplacez tout le contenu de Code.gs par ce fichier.
 *   3. Modifiez DEST_EMAIL (votre adresse Gmail) et optionnellement SHARED_KEY.
 *   4. Cliquez sur « Déployer » -> « Nouveau déploiement »
 *        - Type : Application Web
 *        - Exécuter en tant que : Moi
 *        - Qui a accès : Tout le monde
 *   5. Copiez l'URL « /exec » obtenue.
 *      (Si SHARED_KEY est renseigné, ajoutez ?key=VOTRE_CLE à la fin de l'URL.)
 *   6. Collez cette URL dans le tableau de bord Bouclier Anti-Vol
 *      (section « Notifications par e-mail (Gmail) »), enregistrez, puis cliquez
 *      sur « Tester l'envoi ».
 *
 * Note technique : Google Apps Script ne permet pas de lire les en-têtes HTTP
 * personnalisés (ex. X-Webhook-Secret) dans doPost(e). Pour authentifier
 * l'appelant, utilisez donc le paramètre de requête ?key=... ci-dessous.
 */

const DEST_EMAIL = "VOTRE_ADRESSE@gmail.com"; // <-- À remplacer
const SHARED_KEY = ""; // <-- Optionnel : si rempli, ajoutez ?key=CE_SECRET à l'URL /exec

function doPost(e) {
  try {
    if (SHARED_KEY && (!e || !e.parameter || e.parameter.key !== SHARED_KEY)) {
      return jsonResponse({ ok: false, error: "unauthorized" });
    }

    if (!e || !e.postData || !e.postData.contents) {
      return jsonResponse({ ok: false, error: "empty body" });
    }

    const data = JSON.parse(e.postData.contents);
    const subject = data.subject || "[Bouclier Anti-Vol] Nouvelle capture";
    const lines = [
      "Alerte Bouclier Anti-Vol",
      "-----------------------",
      "Appareil / Dossier : " + (data.device || "Inconnu"),
      "Événement : " + (data.event || data.type || "photo"),
      "Type : " + (data.auto ? "Automatique" : "Manuel / test"),
      "Date : " + (data.timestamp_local || data.timestamp_iso || new Date().toISOString()),
    ];

    if (data.message) {
      lines.push("");
      lines.push(data.message);
    }

    if (data.maps_url) {
      lines.push("Position : " + data.lat + ", " + data.lng);
      lines.push("Google Maps : " + data.maps_url);
    } else {
      lines.push("Position : non disponible");
    }

    if (data.url) {
      lines.push("Lien serveur : " + data.url);
    }

    const options = {
      name: "Bouclier Anti-Vol",
    };

    // Pièce jointe JPEG si image_base64 est activée dans le tableau de bord
    if (data.image_base64) {
      const rawBytes = Utilities.base64Decode(data.image_base64);
      const filename = data.filename || "capture.jpg";
      const blob = Utilities.newBlob(rawBytes, data.image_mime || "image/jpeg", filename);
      options.attachments = [blob];
    }

    GmailApp.sendEmail(DEST_EMAIL, subject, lines.join("\n"), options);
    return jsonResponse({ ok: true });
  } catch (err) {
    return jsonResponse({ ok: false, error: String(err) });
  }
}

function jsonResponse(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
