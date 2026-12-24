# Mailo MCP

Reliez une boîte Mailo à ChatGPT avec une seule intégration Home Assistant, sans dépendre d'un connecteur tiers.

## ✨ Fonctionnalités validées

- ✅ Recherche et lecture des mails, sans les marquer comme lus.
- ✅ Mise en favoris (étoile) et recherche des messages favoris.
- ✅ Suppression des mails par déplacement vers la corbeille.
- ✅ Envoi de mails via SMTP.
- ✅ Enregistrement automatique dans les messages envoyés de Mailo après acceptation SMTP.
- ✅ Réception des messages envoyés sur Gmail, vérifiée en conditions réelles.

Les étoiles peuvent aussi être retirées indépendamment de l'état lu/non lu. L'envoi, les réponses, le marquage et le déplacement sont désactivés par défaut.

## Installation

1. [Ajouter Mailo MCP au Marketplace (HACS)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Hydci&repository=mailo-mcp&category=integration), télécharger l’intégration et redémarrer Home Assistant. En installation manuelle, copier uniquement `custom_components/mailo_mcp` dans `config/custom_components/` puis redémarrer.
2. Dans **Paramètres → Appareils et services → Ajouter une intégration**, choisir **Mailo MCP**. Renseigner les accès Mailo et vérifier l’adresse HTTPS publique de Home Assistant.
3. Dans **Mailo MCP → Configurer → Générer un code**, copier le lien se terminant par `/mailoconnect` dans le connecteur ChatGPT et choisir OAuth. Saisir le code uniquement sur la page d’autorisation de votre domaine. Il est valable 5 minutes.

Home Assistant doit déjà être accessible en HTTPS depuis Internet. L’intégration utilise la même adresse et le même port. Les identifiants sont enregistrés dans Home Assistant. Protégez ses sauvegardes. Pour déconnecter les clients, utiliser **Configurer → Révoquer les accès**.

## Mise à jour depuis le module 0.1.3

Mettre à jour l’intégration existante, redémarrer puis ouvrir **Mailo MCP → Configurer**. L’ancien relais reste actif jusqu’à la validation des identifiants dans l’intégration. Reconnecter ChatGPT avec un nouveau code. Après un test de lecture réussi, arrêter puis désinstaller l’ancien module. Aucune application supplémentaire à installer.

Projet communautaire indépendant de Mailo et d’OpenAI.
