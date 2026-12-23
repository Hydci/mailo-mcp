# Mailo MCP

Reliez une boîte Mailo à ChatGPT depuis Home Assistant OS. Cherchez et lisez vos messages sans les marquer comme lus. L’envoi, les réponses, le déplacement et le marquage sont facultatifs.

Projet communautaire indépendant de Mailo et d’OpenAI. Version d’essai, une boîte par installation.

## Installation sur Home Assistant OS

1. [Ajouter le dépôt des applications](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHydci%2Fmailo-mcp). Installez puis démarrez **Mailo MCP**. Dans son interface, saisissez les accès Mailo et vérifiez l’adresse publique HTTPS. Cliquez sur **Tester et enregistrer**. Si vous avez déjà configuré cette application, passez à l’étape 2.
2. [Ajouter l’intégration via HACS ou le Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=Hydci&repository=mailo-mcp&category=integration). Téléchargez-la, redémarrez Home Assistant puis choisissez **Paramètres → Appareils et services → Ajouter une intégration → Mailo MCP**. Validez. Cette intégration utilise le nom interne de l’application installée depuis ce dépôt officiel. Elle publie uniquement les chemins MCP et OAuth via Home Assistant, sans recopier le mot de passe.
3. Dans l’application, cliquez sur **Copier le lien**. Dans ChatGPT, ajoutez ce serveur MCP avec OAuth. Générez un code dans le module et saisissez-le sur votre propre page d’autorisation, jamais dans le chat.

L’adresse HTTPS de Home Assistant doit déjà être accessible depuis Internet sans écran de connexion supplémentaire du proxy. Le port 8787 reste interne. Ne publiez pas le port 8099. Si vous utilisez déjà un routage direct vers le module, ne cumulez pas les deux méthodes.

[Configuration, confidentialité et limites](mailo_mcp/DOCS.md)
