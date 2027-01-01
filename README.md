# Mailo MCP

Reliez une boîte Mailo à ChatGPT ou Mistral Vibe avec une seule intégration Home Assistant.

Prise en charge OAuth : ChatGPT et Mistral Vibe (application web, parcours vérifié par tests automatisés). Le client Vibe CLI et les autres adresses de redirection ne sont pas pris en charge.

## ✨ Fonctionnalités validées

- ✅ Recherche et lecture des mails, sans les marquer comme lus.
- ✅ Mise en favoris (étoile) et recherche des messages favoris.
- ✅ Suppression des mails par déplacement vers la corbeille.
- ✅ Envoi de mails via SMTP.
- ✅ Enregistrement automatique dans les messages envoyés de Mailo après acceptation SMTP.
- ✅ Réception des messages envoyés sur Gmail, vérifiée en conditions réelles.

Les étoiles peuvent aussi être retirées indépendamment de l'état lu/non lu. L'envoi, les réponses, le marquage et le déplacement sont désactivés par défaut.

> ⚠️ **Mode écriture :** un mail piégé peut contenir des instructions destinées à l'IA (envoyer, déplacer…). Gardez les confirmations d'actions activées dans votre assistant IA et relisez le destinataire et le contenu avant de valider. L'intégration ne demande pas de confirmation de son côté.

## Installation

1. [Ajouter Mailo MCP au Marketplace (HACS)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Hydci&repository=mailo-mcp&category=integration), télécharger l’intégration et redémarrer Home Assistant. En installation manuelle, copier uniquement `custom_components/mailo_mcp` dans `config/custom_components/` puis redémarrer.
2. Dans **Paramètres → Appareils et services → Ajouter une intégration**, choisir **Mailo MCP**. Renseigner les accès Mailo et vérifier l’adresse HTTPS publique de Home Assistant.
3. Dans **Mailo MCP → Configurer → Générer un code**, copier le lien se terminant par `/mailoconnect` dans le connecteur ChatGPT ou Mistral Vibe et choisir OAuth. Saisir le code uniquement sur la page d’autorisation de votre domaine. Il est valable 5 minutes.

Home Assistant doit déjà être accessible en HTTPS depuis Internet. L’intégration utilise la même adresse et le même port. Les identifiants sont enregistrés dans Home Assistant. Protégez ses sauvegardes. Pour déconnecter les clients, utiliser **Configurer → Révoquer les accès**.

Projet communautaire indépendant de Mailo et d’OpenAI.
