"""Client minimal pour PokeAPI (https://pokeapi.co).

Ce module ne touche jamais à la base de données : il se contente de télécharger
le JSON et de le transformer en dictionnaires simples. Il peut donc être appelé
depuis plusieurs threads en parallèle sans risque.
"""

import re
import threading

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_local = threading.local()
_cache = {}
_cache_lock = threading.Lock()

LANG = 'fr'
# Types "spéciaux" de l'API qu'on ignore (pas de Pokémon qui les possède).
IGNORED_TYPES = {'unknown', 'shadow', 'stellar'}
# Capacités offensives écartées car leur effet ne serait pas représenté (KO du lanceur,
# tour de recharge, charge sur 2 tours, dégâts fixes...).
EXCLUDED_MOVES = {
    'self-destruct', 'explosion', 'hyper-beam', 'giga-impact', 'solar-beam', 'sky-attack',
    'skull-bash', 'razor-wind', 'dream-eater', 'focus-punch', 'future-sight', 'fly', 'dig',
    'dive', 'bounce', 'last-resort', 'blast-burn', 'hydro-cannon', 'frenzy-plant',
    'rock-wrecker', 'roar-of-time', 'outrage', 'thrash', 'petal-dance', 'rollout',
    'ice-ball', 'fake-out', 'belch', 'synchronoise', 'snore', 'sucker-punch', 'false-swipe',
    'struggle', 'solar-blade', 'meteor-beam', 'steel-beam', 'mind-blown', 'shadow-force',
    'phantom-force', 'freeze-shock', 'ice-burn', 'geomancy', 'uproar', 'misty-explosion',
}


class PokeApiError(Exception):
    pass


def _session():
    """Une session HTTP par thread, avec ré-essais automatiques."""
    if not hasattr(_local, 'session'):
        session = requests.Session()
        retry = Retry(total=5, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504))
        session.mount('https://', HTTPAdapter(max_retries=retry, pool_maxsize=20))
        session.headers['User-Agent'] = 'PokedexProject/1.0 (projet etudiant Django)'
        _local.session = session
    return _local.session


def get_json(path_or_url):
    """GET sur l'API avec cache mémoire. Accepte un chemin relatif ('pokemon/25') ou une URL."""
    url = path_or_url if path_or_url.startswith('http') else settings.POKEAPI_BASE_URL + path_or_url
    with _cache_lock:
        if url in _cache:
            return _cache[url]
    try:
        response = _session().get(url, timeout=20)
    except requests.RequestException as exc:
        raise PokeApiError(f'Impossible de joindre PokeAPI ({url}) : {exc}') from exc
    if response.status_code == 404:
        raise PokeApiError(f'Ressource introuvable sur PokeAPI : {url}')
    if not response.ok:
        raise PokeApiError(f'Erreur {response.status_code} sur {url}')
    data = response.json()
    with _cache_lock:
        _cache[url] = data
    return data


def id_from_url(url):
    return int(re.search(r'/(\d+)/?$', url).group(1))


def localized(entries, field='name', fallback=''):
    """Récupère la traduction française d'une liste `names` / `genera`..."""
    for entry in entries:
        if entry['language']['name'] == LANG:
            return entry[field]
    for entry in entries:
        if entry['language']['name'] == 'en':
            return entry[field]
    return fallback


def clean_text(text):
    return ' '.join(text.replace('\x0c', ' ').replace('­', '').split())


# --------------------------------------------------------------------------- types

def fetch_type_list():
    data = get_json('type?limit=100')
    return [r['name'] for r in data['results'] if r['name'] not in IGNORED_TYPES]


def fetch_type(name):
    data = get_json(f'type/{name}')
    rel = data['damage_relations']
    return {
        'name': data['name'],
        'name_fr': localized(data['names'], fallback=data['name'].title()),
        'double_damage_to': [t['name'] for t in rel['double_damage_to']],
        'half_damage_to': [t['name'] for t in rel['half_damage_to']],
        'no_damage_to': [t['name'] for t in rel['no_damage_to']],
    }


# --------------------------------------------------------------------------- capacités

def fetch_move(name):
    data = get_json(f'move/{name}')
    return {
        'name': data['name'],
        'name_fr': localized(data['names'], fallback=data['name'].replace('-', ' ').title()),
        'type': data['type']['name'],
        'power': data['power'],
        'accuracy': data['accuracy'],
        'pp': data['pp'] or 10,
        'damage_class': data['damage_class']['name'],
    }


def is_usable_move(move):
    """Une capacité est retenue pour le combat si elle inflige des dégâts « normaux »."""
    return (
        move['power'] is not None
        and 20 <= move['power'] <= 120
        and move['damage_class'] in ('physical', 'special')
        and (move['accuracy'] is None or move['accuracy'] >= 70)
        and move['type'] not in IGNORED_TYPES
        and move['name'] not in EXCLUDED_MOVES
    )


# --------------------------------------------------------------------------- pokémon

def _ability_name_fr(url):
    try:
        return localized(get_json(url)['names'])
    except PokeApiError:
        return ''


def _evolution_chain(url):
    """Aplatit la chaîne d'évolution en liste ordonnée [{id, name}]."""
    chain = get_json(url)['chain']
    result, queue = [], [chain]
    while queue:
        node = queue.pop(0)
        result.append({'id': id_from_url(node['species']['url']), 'name': node['species']['name']})
        queue.extend(node['evolves_to'])
    return result


def _level_up_moves(pokemon_json):
    """Noms des capacités apprises par montée de niveau, avec le niveau max d'apprentissage."""
    moves = {}
    for entry in pokemon_json['moves']:
        levels = [
            d['level_learned_at'] for d in entry['version_group_details']
            if d['move_learn_method']['name'] == 'level-up'
        ]
        if levels:
            moves[entry['move']['name']] = max(levels)
    return moves


def fetch_pokemon(identifier):
    """Télécharge toutes les infos d'un Pokémon (fiche + espèce + talents + évolutions)."""
    data = get_json(f'pokemon/{identifier}')
    species = get_json(data['species']['url'])

    stats = {s['stat']['name']: s['base_stat'] for s in data['stats']}
    sprites = data['sprites']
    animated = sprites.get('versions', {}).get('generation-v', {}).get('black-white', {}).get('animated', {})
    artwork = sprites.get('other', {}).get('official-artwork', {})

    flavor = [f for f in species['flavor_text_entries'] if f['language']['name'] == LANG]
    if not flavor:
        flavor = [f for f in species['flavor_text_entries'] if f['language']['name'] == 'en']
    description = clean_text(flavor[-1]['flavor_text']) if flavor else ''

    types = [t['type']['name'] for t in sorted(data['types'], key=lambda t: t['slot'])]

    return {
        'id': data['id'],
        'name': data['name'],
        'name_fr': localized(species['names'], fallback=data['name'].title()),
        'genus_fr': localized(species['genera'], field='genus'),
        'description_fr': description,
        'generation': id_from_url(species['generation']['url']),
        'is_legendary': species['is_legendary'],
        'is_mythical': species['is_mythical'],
        'height': data['height'],
        'weight': data['weight'],
        'base_experience': data['base_experience'],
        'types': types,
        'hp': stats['hp'],
        'attack': stats['attack'],
        'defense': stats['defense'],
        'sp_attack': stats['special-attack'],
        'sp_defense': stats['special-defense'],
        'speed': stats['speed'],
        'sprite': sprites.get('front_default') or '',
        'sprite_back': sprites.get('back_default') or '',
        'sprite_shiny': sprites.get('front_shiny') or '',
        'sprite_animated': animated.get('front_default') or '',
        'sprite_animated_back': animated.get('back_default') or '',
        'artwork': artwork.get('front_default') or sprites.get('front_default') or '',
        'artwork_shiny': artwork.get('front_shiny') or '',
        'cry': (data.get('cries') or {}).get('latest') or '',
        'abilities': [
            {'name_fr': _ability_name_fr(a['ability']['url']) or a['ability']['name'], 'hidden': a['is_hidden']}
            for a in sorted(data['abilities'], key=lambda a: a['slot'])
        ],
        'evolution_chain': _evolution_chain(species['evolution_chain']['url']) if species.get('evolution_chain') else [],
        'level_up_moves': _level_up_moves(data),
    }


def fetch_species_name_fr(species_id):
    return localized(get_json(f'pokemon-species/{species_id}')['names'])
