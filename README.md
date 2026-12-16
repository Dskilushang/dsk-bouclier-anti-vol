# 🛡️ Bouclier Anti-Vol

Plateforme anti-vol pour téléphone : localisation en direct, photos de la personne qui
détient le téléphone, commandes à distance et effacement immédiat des données.

## 📁 Structure du projet

Tous les fichiers sont à la racine du dépôt (aucun sous-dossier nécessaire) :

| Fichier | Rôle |
|---|---|
| `app.py` | Serveur Flask + base SQLite : toute l'API (localisation, photos, commandes) |
| `dashboard.html` | Tableau de bord web : carte en direct, galerie photos, commandes à distance |
| `app.html` | Appli téléphone (PWA) : GPS, caméra frontale, sirène, verrouillage, effacement |
| `manifest.json` | Configuration « installer sur l'écran d'accueil » (PWA) |
| `sw.js` | Service worker : fonctionnement hors ligne de l'appli |
| `icon-192.png` / `icon-512.png` | Icônes de l'application |
| `make_icon.py` | Script qui régénère les icônes |
| `requirements.txt` | Dépendances Python (flask, pillow) |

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

Projet fonctionnel et testé. Reste à faire :
- Configurer le webhook de notification Gmail (champ prévu dans le tableau de bord)
- Déployer le serveur en production (le serveur Flask actuel est un serveur de développement)
- Projet annexe « bouclier de nuit » (masquage sonore anti-tapage) : jamais construit
- Idées : capture silencieuse au déverrouillage, brouillage local des enceintes (interdit), export PDF du journal
