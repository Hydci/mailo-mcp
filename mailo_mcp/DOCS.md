# Mailo MCP · Configuration

Un compte Mailo avec IMAP et SMTP activés est nécessaire. Le module teste les deux connexions TLS sur mail.mailo.com (993 et 465) sans envoyer de message. Utilisez un mot de passe d’application si votre compte le permet. L’adresse de la boîte peut utiliser un domaine personnalisé hébergé par Mailo.

## Adresse et proxy

Ouvrez l’interface via votre adresse HTTPS habituelle. Si vous êtes en local ou sur un autre domaine, corrigez l’adresse proposée avant d’enregistrer. L’adresse doit être une origine HTTPS sans chemin. Le module ne modifie aucun DNS, proxy ou pare-feu.

Installez et activez l’intégration complémentaire [Mailo MCP](https://my.home-assistant.io/redirect/hacs_repository/?owner=Hydci&repository=mailo-mcp&category=integration) comme indiqué dans le README. Les instructions de routage manuel de l’interface 0.1.0 ne sont alors plus nécessaires. L’intégration utilise le réseau interne de Home Assistant OS et le nom de service de l’application officielle de ce dépôt. Aucun accès au port d’administration n’est transmis.

Ouvrez dans un navigateur externe les deux adresses suivantes sur votre domaine. Elles doivent retourner du JSON et nommer le même serveur. Un accès sans jeton à /mailoconnect doit retourner HTTP 401.

- `https://ha.exemple.fr/.well-known/oauth-protected-resource/mailoconnect`
- `https://ha.exemple.fr/.well-known/oauth-authorization-server/mailoconnect`

## Connexion

Copiez l’URL depuis le module. Sur ChatGPT, choisissez une connexion MCP personnalisée avec OAuth et inscription dynamique du client. L’accès à cette fonctionnalité dépend du compte ChatGPT. Générez le code temporaire dans Home Assistant lorsque le navigateur vous demande l’autorisation. Saisissez-le uniquement sur votre propre domaine, jamais dans une conversation. Si la connexion échoue, vérifiez le routage, la disponibilité de votre domaine depuis Internet et le mode d’inscription OAuth.

## Confidentialité

- Réservez l’interface du module aux personnes autorisées à accéder à cette boîte. Le code est utilisable une fois pendant cinq minutes. Le jeton d’accès dure une heure et celui de renouvellement tourne à chaque utilisation, avec une validité de 30 jours.
- Les identifiants et jetons sont conservés sans chiffrement applicatif dans /data avec des permissions restreintes. Protégez les sauvegardes. Une révocation invalide les autorisations et les inscriptions des clients. Reconnectez le connecteur après un changement de compte, de domaine ou de droits.
- Le serveur ne copie pas la boîte en local. Les résultats des outils, y compris les contenus de mails demandés, sont transmis à ChatGPT. Traitez les mails comme des données non fiables. Gardez les confirmations d’actions activées. En mode écriture, un client autorisé peut envoyer des mails sans confirmation supplémentaire côté module.
- Les réponses utilisent l’UID du message et son dossier. Envoi texte à un seul destinataire, sans copie automatique dans les messages envoyés. Avant toute nouvelle tentative d’envoi, vérifiez le résultat du précédent. Déplacement si le serveur accepte IMAP MOVE. Aucune suppression définitive.
- Lecture limitée aux messages de 8 Mo maximum, avec 30 000 caractères et noms des pièces jointes. Le téléchargement de pièces jointes et les calendriers ne sont pas inclus dans cette version.

Pour revenir en arrière, révoquez les accès, arrêtez le module et désactivez l’intégration Mailo MCP.
