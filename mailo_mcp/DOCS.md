# Mailo MCP · Configuration

Un compte Mailo avec IMAP et SMTP activés est nécessaire. Le module teste les deux connexions TLS sur mail.mailo.com (993 et 465) sans envoyer de message. Utilisez un mot de passe d’application si votre compte le permet. L’adresse de la boîte peut utiliser un domaine personnalisé hébergé par Mailo.

## Adresse et proxy

Ouvrez l’interface via votre adresse HTTPS habituelle. Si vous êtes en local ou sur un autre domaine, corrigez l’adresse proposée avant d’enregistrer. L’adresse doit être une origine HTTPS sans chemin. Le module ne modifie aucun DNS, proxy ou pare-feu.

Dans **Routage à configurer une fois**, copiez la cible interne affichée. Pour un proxy sur le même réseau d’applications, utilisez ce nom de service sur le port 8787. Ne publiez jamais le port 8099, réservé à l’interface Home Assistant. Pour un proxy externe, le port 8787 peut être associé à un port local limité au proxy par votre pare-feu. Ne redirigez pas directement le port depuis Internet.

Sur votre nom d’hôte existant, ajoutez ces règles avant la règle générale Home Assistant. Conservez les chemins, requêtes, méthodes, Host, Authorization et en-têtes MCP. Ne mettez pas de page de connexion intermédiaire ni de cache sur ces routes. Le module réalise lui-même l’autorisation. Ne changez pas la protection des autres chemins.

Exemple pour la section ingress d’un tunnel cloudflared géré par fichier. Remplacez le domaine et la cible par les vôtres. Conservez les règles existantes après celle-ci. Cet extrait ne se colle pas dans configuration.yaml de Home Assistant. Si votre application de tunnel ne propose pas de règles par chemin, un proxy compatible est nécessaire.

```yaml
- hostname: ha.exemple.fr
  path: '^/(mailoconnect(/.*)?|[.]well-known/oauth-(protected-resource|authorization-server)/mailoconnect)$'
  service: http://nom-interne-du-module:8787
```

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

Pour revenir en arrière, révoquez les accès, arrêtez le module et retirez seulement ses règles de proxy.
