# Pokédex — Mini-projet Python B3

Application web **Django** qui récupère les Pokémon depuis [PokeAPI](https://pokeapi.co/), les stocke dans une base **SQLite**, et permet de :

- parcourir le Pokédex (les 251 premiers Pokémon, et plus à la demande) ;
- afficher la fiche complète d'un Pokémon et passer au précédent / suivant ;
- rechercher un Pokémon par nom (français ou anglais, avec ou sans accents) ou par numéro, et filtrer par type et génération ;
- créer, modifier et supprimer des **équipes de 5 Pokémon** ;
- faire **combattre** une de ses équipes contre une équipe contrôlée par une IA, au tour par tour.

---

## 1. Installation

### Prérequis

- **Python 3.12 ou plus** (testé avec Python 3.14) ;
- une **connexion Internet** (pour l'import des données et l'affichage des images, hébergées par PokeAPI).

### Étapes

Depuis le dossier du projet (celui qui contient `manage.py`) :

```bash
# 1. Créer et activer un environnement virtuel
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate

# 2. Installer les dépendances (Django et requests)
pip install -r requirements.txt

# 3. Créer la base de données SQLite
python manage.py migrate

# 4. Importer les 251 premiers Pokémon depuis PokeAPI (environ 15 secondes)
python manage.py import_pokemon
```

Options de la commande d'import :

| Option | Effet | Défaut |
|---|---|---|
| `--limit N` | nombre de Pokémon à importer | 251 |
| `--start N` | premier numéro à importer | 1 |
| `--workers N` | requêtes HTTP en parallèle | 8 |

Exemple : `python manage.py import_pokemon --limit 386` importe les 3 premières générations.
La commande peut être relancée sans risque : les Pokémon existants sont mis à jour.

## 2. Lancement

```bash
python manage.py runserver
```

Puis ouvrir <http://127.0.0.1:8000/> dans un navigateur.

L'interface d'administration Django est disponible sur `/admin/` après avoir créé un compte avec `python manage.py createsuperuser` (facultatif).

## 3. Utilisation

| Page | Ce qu'on y fait |
|---|---|
| **Pokémon** (accueil) | Grille de tous les Pokémon, filtres par type et génération, tri (numéro, nom, total des stats, vitesse), bouton « Au hasard ». |
| **Fiche Pokémon** | Illustration (version normale ou chromatique), cri, description, taille, poids, talents, statistiques, faiblesses et résistances, capacités de combat, chaîne d'évolution. Boutons Précédent / Suivant, ou **flèches ← → du clavier**. Ajout direct à une équipe. |
| **Recherche** (barre en haut) | Par nom (`pika`, `salameche`, `Dracaufeu`, `charizard`) ou par numéro (`25`, `#150`). S'il n'y a qu'un résultat, on arrive directement sur la fiche. |
| **Équipes** | Liste des équipes, création avec 5 emplacements (bouton « Remplir au hasard »), modification, suppression, retrait d'un membre. La page d'une équipe affiche ses membres, leurs stats et la **couverture défensive** (combien de membres sont vulnérables / résistants à chaque type). Historique des derniers combats. |
| **Combat** | Choix de son équipe (complète, 5 Pokémon), de l'adversaire (équipe aléatoire ou une autre de ses équipes, jouée par l'IA) et de la difficulté. |

Un Pokémon qui n'est pas encore en base (par exemple le n°387) est **téléchargé à la volée** quand on ouvre sa fiche, puis enregistré.

## 4. Système de combat

Combat au tour par tour, joueur contre IA, inspiré des jeux mais simplifié :

- Tous les Pokémon sont **niveau 50**. Leurs statistiques sont calculées à partir des stats de base de PokeAPI (formule officielle, IV à 31, sans EV).
- Chaque Pokémon possède **4 capacités** choisies automatiquement à l'import parmi celles qu'il apprend par niveau (priorité aux capacités de son propre type, puis variété de types).
- À chaque tour, le joueur choisit **une capacité** ou **change de Pokémon**. Un changement passe en premier mais l'adversaire attaque pendant ce tour. Sinon le Pokémon **le plus rapide** attaque en premier.
- Dégâts : formule officielle simplifiée × **STAB** (×1,5 si la capacité est du type du lanceur) × **efficacité du type** (×0 à ×4, table récupérée depuis PokeAPI) × **coup critique** (1 chance sur 24, ×1,5) × aléa entre 0,85 et 1. Les capacités physiques utilisent Attaque/Défense, les spéciales Att. Spé./Déf. Spé.
- Chaque capacité a une **précision** (elle peut rater) et des **PP** limités. Sans PP, le Pokémon utilise « Lutte » (avec contrecoup).
- Quand un Pokémon est K.O., le joueur choisit son remplaçant. Le premier camp dont les 5 Pokémon sont K.O. perd.
- **IA** : *Facile* joue au hasard ; *Normal* choisit la capacité qui fait le plus de dégâts estimés (75 % du temps) ; *Difficile* choisit toujours la meilleure capacité et envoie le remplaçant le mieux adapté.

Les boutons de capacités indiquent à l'avance si l'attaque sera *super efficace*, *peu efficace* ou *sans effet*. Les tours sont animés (journal qui défile, barres de vie, Pokémon qui clignote quand il est touché).

## 5. Choix techniques

- **Django** plutôt qu'une bibliothèque graphique de bureau : interface web, modèles et ORM pour le stockage, formulaires avec validation, système de templates. Une seule application `Pokedex` dans le projet `PokedexProject`.
- **Stockage en base SQLite** (ORM Django). On importe une fois pour toutes plutôt que d'interroger l'API à chaque page : l'application est rapide et on ne surcharge pas PokeAPI. Modèles :
  - `Type` : les 18 types, nom français et table d'efficacité ;
  - `Move` : capacités (type, puissance, précision, PP, catégorie physique/spéciale) ;
  - `Pokemon` : numéro (clé primaire), noms FR/EN, description, stats, types, URL des images et du cri, talents, évolutions, capacités ;
  - `Team` / `TeamMember` : équipes de 5 Pokémon ordonnés, contraintes d'unicité (pas de doublon, pas plus de 5) ;
  - `BattleRecord` : historique des combats (victoires / défaites par équipe).
- **Import avec `requests`** dans une commande de gestion Django (`import_pokemon`). Les requêtes HTTP sont faites **en parallèle** (threads) avec ré-essais automatiques et un cache mémoire. Toutes les écritures en base sont faites ensuite dans le thread principal, dans une transaction (SQLite gère mal les écritures concurrentes). Code dans `Pokedex/services/`.
- **Données en français** : noms des Pokémon, des types, des capacités, des talents, catégories et descriptions viennent des traductions de PokeAPI.
- **Recherche insensible aux accents** : un champ `search_text` (nom FR + nom EN, en minuscules sans accents) est calculé à l'enregistrement.
- **Images** : on stocke les URL (illustration officielle, sprites, sprites animés pour le combat, version chromatique, cri) plutôt que les fichiers, pour garder un projet léger.
- **Combat** : le moteur (`Pokedex/battle.py`) est indépendant de la base. L'état du combat est un dictionnaire JSON stocké dans la **session** Django, ce qui permet de jouer tour après tour. Le moteur est testé unitairement. Chaque action est un formulaire POST suivi d'une redirection, pour qu'un rafraîchissement de la page ne rejoue pas le tour.
- **Interface** : CSS fait main (pas de framework), couleurs par type, responsive. Un peu de JavaScript pour le confort (flèches du clavier, version chromatique, cri, animations de combat). Le site reste utilisable sans JavaScript.

## 6. Structure du projet

```
PokedexProject/
├── manage.py
├── requirements.txt
├── PokedexProject/          # configuration Django (settings, urls)
└── Pokedex/                 # l'application
    ├── models.py            # Type, Move, Pokemon, Team, TeamMember, BattleRecord
    ├── views.py             # pages Pokédex, équipes, combat
    ├── forms.py             # formulaire d'équipe et de préparation au combat
    ├── battle.py            # moteur de combat (règles, IA)
    ├── urls.py
    ├── services/
    │   ├── pokeapi.py       # client HTTP PokeAPI
    │   └── importer.py      # import en base + choix des capacités
    ├── management/commands/import_pokemon.py
    ├── templates/pokedex/   # pages HTML
    ├── static/pokedex/      # CSS et JavaScript
    ├── templatetags/        # filtres de template
    └── tests.py
```

## 7. Tests

```bash
python manage.py test Pokedex
```

21 tests couvrent la recherche, la gestion des équipes (limite de 5, doublons), le choix des capacités, le moteur de combat (types, ordre d'attaque, PP, Lutte, changements, fin de combat) et un combat complet de bout en bout via les vues.
