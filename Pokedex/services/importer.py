"""Import des données PokeAPI vers la base SQLite.

Les téléchargements sont faits en parallèle (threads) mais toutes les écritures
en base se font dans le thread principal : SQLite n'aime pas les écritures concurrentes.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed

from django.db import transaction

from ..models import Move, Pokemon, Type
from . import pokeapi

MOVES_PER_POKEMON = 4
FALLBACK_MOVE = 'tackle'  # « Charge », pour les Pokémon sans capacité offensive (Abra, Métamorph...)


def _noop(*args, **kwargs):
    pass


def _parallel(func, items, workers, on_done=_noop):
    """Applique func à chaque item en parallèle. Renvoie {item: résultat} et la liste des erreurs."""
    results, errors = {}, []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(func, item): item for item in items}
        for future in as_completed(futures):
            item = futures[future]
            try:
                results[item] = future.result()
            except pokeapi.PokeApiError as exc:
                errors.append(str(exc))
            on_done(item)
    return results, errors


def import_types(workers=8):
    """Importe les 18 types et leurs tables d'efficacité (ne fait rien s'ils sont déjà là)."""
    names = pokeapi.fetch_type_list()
    missing = [n for n in names if not Type.objects.filter(name=n).exists()]
    if not missing:
        return 0
    results, errors = _parallel(pokeapi.fetch_type, missing, workers)
    if errors:
        raise pokeapi.PokeApiError('; '.join(errors))
    for name in names:  # on garde l'ordre officiel de l'API
        if name in results:
            Type.objects.update_or_create(name=name, defaults=results[name])
    return len(results)


def _ensure_moves(names, workers, progress=_noop):
    """Télécharge les capacités pas encore connues. Renvoie {nom: Move} pour toutes les capacités utilisables."""
    known = {m.name: m for m in Move.objects.select_related('type').filter(name__in=names)}
    missing = [n for n in names if n not in known]
    done = [0]

    def on_done(_item):
        done[0] += 1
        progress('moves', done[0], len(missing))

    fetched, _errors = _parallel(pokeapi.fetch_move, missing, workers, on_done)
    types = {t.name: t for t in Type.objects.all()}
    for name, data in fetched.items():
        if pokeapi.is_usable_move(data):
            known[name] = Move.objects.create(
                name=data['name'], name_fr=data['name_fr'], type=types[data['type']],
                power=data['power'], accuracy=data['accuracy'], pp=data['pp'],
                damage_class=data['damage_class'],
            )
    return known


def select_moves(pokemon_types, candidates, count=MOVES_PER_POKEMON):
    """Choisit les meilleures capacités : d'abord une par type du Pokémon (bonus STAB),
    puis on complète en privilégiant la variété de types pour la couverture."""

    def score(move):
        stab = 1.5 if move.type.name in pokemon_types else 1.0
        return move.power * (move.accuracy or 100) / 100 * stab

    ranked = sorted(candidates, key=score, reverse=True)
    chosen = []
    for type_name in pokemon_types:
        best = next((m for m in ranked if m.type.name == type_name and m not in chosen), None)
        if best:
            chosen.append(best)
    for move in ranked:  # variété de types
        if len(chosen) >= count:
            break
        if move not in chosen and move.type.name not in {m.type.name for m in chosen}:
            chosen.append(move)
    for move in ranked:  # on complète si besoin
        if len(chosen) >= count:
            break
        if move not in chosen:
            chosen.append(move)
    return chosen[:count]


def _fetch_full(identifier):
    data = pokeapi.fetch_pokemon(identifier)
    data['evolutions'] = [
        {'id': evo['id'], 'name': evo['name'], 'name_fr': pokeapi.fetch_species_name_fr(evo['id'])}
        for evo in data.pop('evolution_chain')
    ]
    return data


def _save_pokemon(data, moves_by_name):
    types = {t.name: t for t in Type.objects.all()}
    type_names = data.pop('types')
    level_up_moves = data.pop('level_up_moves')
    pokemon, _ = Pokemon.objects.update_or_create(
        id=data.pop('id'),
        defaults={
            **data,
            'type1': types[type_names[0]],
            'type2': types[type_names[1]] if len(type_names) > 1 else None,
        },
    )
    candidates = [moves_by_name[n] for n in level_up_moves if n in moves_by_name]
    chosen = select_moves(type_names, candidates) or [moves_by_name[FALLBACK_MOVE]]
    pokemon.moves.set(chosen)
    return pokemon


def import_pokemons(ids, workers=8, progress=_noop):
    """Importe une liste de Pokémon (par numéro). `progress(étape, fait, total)` est appelé au fil de l'eau."""
    import_types(workers)

    ids = list(ids)
    done = [0]

    def on_done(_item):
        done[0] += 1
        progress('pokemon', done[0], len(ids))

    pokemon_data, errors = _parallel(_fetch_full, ids, workers, on_done)

    move_names = {FALLBACK_MOVE}
    for data in pokemon_data.values():
        move_names.update(data['level_up_moves'])
    with transaction.atomic():
        moves = _ensure_moves(sorted(move_names), workers, progress)
        saved = [_save_pokemon(pokemon_data[i], moves) for i in sorted(pokemon_data)]
    return saved, errors


def get_or_import_pokemon(pokemon_id):
    """Renvoie le Pokémon depuis la base, ou l'importe à la volée depuis l'API s'il n'y est pas."""
    pokemon = Pokemon.objects.filter(id=pokemon_id).first()
    if pokemon:
        return pokemon
    saved, errors = import_pokemons([pokemon_id], workers=4)
    if not saved:
        raise pokeapi.PokeApiError(errors[0] if errors else f'Pokémon n°{pokemon_id} introuvable')
    return saved[0]
