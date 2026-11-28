# Pokédex - Mini-projet Python B3

Pokédex en Django basé sur [PokeAPI](https://pokeapi.co/). Il permet de consulter les 251 premiers Pokémon (et les suivants à la demande), de faire une recherche, de créer des équipes de 5 et de les faire combattre contre une IA.

## Installation

Il faut Python 3.12 ou plus et une connexion Internet (pour l'import et les images).

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py import_pokemon  # environ 15 s
```

`import_pokemon` accepte `--limit N` (251 par défaut), `--start N` et `--workers N`. On peut la relancer, les Pokémon existants sont mis à jour.

## Lancement

```bash
python manage.py runserver
```

Puis ouvrir http://127.0.0.1:8000/.

## Utilisation

- **Pokémon** : liste avec filtres (type, génération) et tri.
- **Fiche** : image (normale ou chromatique), cri, description, stats, faiblesses, capacités, évolutions. On passe au précédent ou au suivant avec les boutons ou les flèches du clavier. On peut aussi ajouter le Pokémon à une équipe.
- **Recherche** : par nom français ou anglais, avec ou sans accents (`salameche`, `charizard`), ou par numéro (`25`, `#150`).
- **Équipes** : création, modification, suppression. La page d'une équipe montre ses faiblesses par type et ses victoires et défaites.
- **Combat** : on choisit son équipe, l'adversaire (équipe aléatoire ou une autre de ses équipes) et la difficulté.

Un Pokémon absent de la base est téléchargé quand on ouvre sa fiche.

## Règles du combat

- Tous les Pokémon sont niveau 50. Leurs stats sont calculées à partir des stats de base de l'API.
- Chaque Pokémon a 4 capacités, choisies à l'import parmi celles qu'il apprend par niveau. Les capacités de son propre type passent en priorité.
- À chaque tour, le joueur attaque ou change de Pokémon. Le changement passe en premier, sinon c'est le plus rapide qui attaque en premier.
- Les dégâts suivent la formule des jeux, en simplifié. Une attaque du même type que le lanceur fait ×1,5. L'efficacité du type va de ×0 à ×4. Il y a des coups critiques (1/24, ×1,5) et une part d'aléa.
- Les attaques peuvent rater et ont des PP. Sans PP, le Pokémon utilise Lutte.
- L'équipe qui n'a plus de Pokémon valide perd.
- IA : en facile elle joue au hasard. En normal elle prend la meilleure attaque 3 fois sur 4. En difficile, elle prend toujours la meilleure attaque et le meilleur remplaçant.

## Choix techniques

- **Django** pour avoir une interface web, l'ORM et les formulaires sans dépendance en plus.
- **SQLite** : les données sont importées une fois, ce qui évite d'appeler l'API à chaque page. Les modèles sont `Type`, `Move`, `Pokemon`, `Team`/`TeamMember` (5 Pokémon max, sans doublon) et `BattleRecord`.
- **Import** : commande `import_pokemon` (`Pokedex/services/`). Elle utilise `requests` avec des requêtes en parallèle. Les écritures en base se font dans un seul thread, car SQLite gère mal les écritures concurrentes.
- **Français** : tous les noms et descriptions viennent des traductions de l'API. Pour la recherche, un champ `search_text` contient les noms sans accents.
- **Images** : on stocke seulement les URL, pas les fichiers.
- **Combat** : le moteur (`Pokedex/battle.py`) ne dépend pas de la base. L'état de la partie est gardé dans la session Django.
- **Interface** : CSS écrit à la main, et un peu de JavaScript pour les animations et les raccourcis clavier.

## Structure

```
PokedexProject/        configuration Django
Pokedex/
  models.py            modèles
  views.py, forms.py   pages et formulaires
  battle.py            moteur de combat et IA
  services/            client PokeAPI et import
  management/          commande import_pokemon
  templates/, static/  HTML, CSS, JS
  tests.py
```

## Tests

```bash
python manage.py test Pokedex
```
