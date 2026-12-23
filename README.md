# Mailo MCP

Reliez une boîte Mailo à ChatGPT depuis Home Assistant OS. Cherchez et lisez vos messages sans les marquer comme lus. L’envoi, les réponses, le déplacement et le marquage sont facultatifs.

Projet communautaire indépendant de Mailo et d’OpenAI. Version d’essai, une boîte par installation.

## Installation

[![Ajouter le dépôt dans Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHydci%2Fmailo-mcp)

1. Ajoutez le dépôt avec le bouton. Dans la boutique des applications de Home Assistant, installez **Mailo MCP**, démarrez-le et ouvrez son interface.
2. Saisissez les accès Mailo et vérifiez l’adresse HTTPS proposée. Cliquez sur **Tester et enregistrer**.
3. Configurez une fois le [routage sur votre domaine existant](mailo_mcp/DOCS.md). Cette étape nécessite un proxy qui sait répartir les requêtes selon leur chemin.
4. Cliquez sur **Copier le lien** et collez-le dans votre connecteur personnalisé ChatGPT avec OAuth. Pour autoriser la connexion, générez un code dans le module et saisissez-le sur votre page d’autorisation.

Le module utilise le chemin `/mailoconnect`. Aucun sous-domaine supplémentaire. Laissez la lecture seule activée pour le premier essai. Les mises à jour passent par la boutique des applications Home Assistant.

[Configuration, confidentialité et limites](mailo_mcp/DOCS.md)
