# x-reset

Outil Python gratuit, open source et sans API pour remettre un compte X (Twitter) à zéro, en gardant ton pseudo et l'ancienneté du compte.

## Fonctionnalités

- **Posts, réponses et reposts** : supprime tes posts et réponses, annule tes reposts.
- **Likes** : retire tous tes likes.
- **Signets** : vide tous tes signets.
- **Abonnements** : se désabonne de tous les comptes suivis.
- **Abonnés** : retire les abonnés sans les bloquer.
- **Aucun coût d'API** : agit dans ta propre session de navigateur déjà connectée. Aucune clé payante, aucun mot de passe stocké.
- **Sécurisé** : vérifie le compte connecté, contrôle chaque action, plafonds quotidiens, arrêt automatique en cas de restriction.
- **Interface EN / FR** : fonctionne avec X en anglais et en français.

## Installation

```bash
git clone https://github.com/makingapp99/x-reset.git
cd x-reset
pip install -r requirements.txt
```

## Utilisation

1. Ferme toutes les fenêtres Edge, puis ouvre Edge en mode débogage (PowerShell) :

```powershell
Start-Process msedge -ArgumentList "--remote-debugging-port=9222","--user-data-dir=C:\x-reset-edge"
```

2. Connecte-toi à X dans cette fenêtre.
3. Teste d'abord sur quelques éléments, sans rien modifier ou avec une limite :

```bash
python x_reset.py --user ton_pseudo --posts --dry-run --cdp http://localhost:9222
python x_reset.py --user ton_pseudo --posts --limit 3 --cdp http://localhost:9222
```

4. Lance le nettoyage complet :

```bash
python x_reset.py --user ton_pseudo --all --cdp http://localhost:9222
```

Tape ton pseudo pour confirmer, vérifie que la fenêtre est sur ton compte, puis appuie sur Entrée. `Ctrl+C` arrête proprement à tout moment.

### Options

| Option | Description |
| --- | --- |
| `--user` | Ton pseudo X (avec ou sans `@`), obligatoire |
| `--all` | Lance tous les modules |
| `--posts` | Supprime les posts et annule les reposts |
| `--replies` | Supprime les réponses |
| `--likes` | Retire tous les likes |
| `--bookmarks` | Vide les signets |
| `--following` | Se désabonne de tous les comptes |
| `--followers` | Retire tous les abonnés |
| `--cdp` | Adresse du navigateur ouvert en mode débogage (ex. `http://localhost:9222`) |
| `--dry-run` | Compte ce qui serait traité sans rien modifier |
| `--limit N` | Ne traite que N éléments par étape (pour tester) |
| `--max-unfollow` | Plafond quotidien de désabonnements (défaut 150) |
| `--max-followers` | Plafond quotidien d'abonnés retirés (défaut 300) |
| `--max-likes` | Plafond quotidien de likes retirés (défaut 600) |
| `--max-posts` | Plafond quotidien de posts, réponses et reposts (défaut 2000) |
| `--state-file` | Fichier de suivi des compteurs du jour (défaut `x-reset-state.json`) |

Les plafonds se réinitialisent chaque jour : relance la même commande le lendemain pour continuer. Un journal est écrit dans `x-reset.log`.

## Avertissements

- **Irréversible** : les posts supprimés et les abonnés retirés ne reviennent pas. Télécharge d'abord ton archive (Paramètres > Votre compte > Télécharger une archive de vos données).
- **Limites et CGU** : l'automatisation peut déclencher des limitations temporaires ou enfreindre les conditions d'utilisation de X. À utiliser sur ton propre compte, à tes risques.
- **Changements d'interface** : X modifie souvent son site. Si un élément n'est plus trouvé, ouvre une issue ou une PR.
- **Hors périmètre** : messages privés, listes, comptes masqués ou bloqués, bio et photos de profil ne sont pas modifiés.

## Licence

MIT
