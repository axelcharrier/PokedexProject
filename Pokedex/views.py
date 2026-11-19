import random

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .battle import AI, DIFFICULTIES, PLAYER, Battle, new_battle_state
from .forms import BattleSetupForm, TeamForm
from .models import MAX_POKEMON_ID, TEAM_SIZE, BattleRecord, Pokemon, Team, Type, normalize
from .services.importer import get_or_import_pokemon
from .services.pokeapi import PokeApiError

SESSION_BATTLE = 'battle'
PAGE_SIZE = 48
SORTS = {
    'id': ('N° Pokédex', 'id'),
    'name': ('Nom', 'name_fr'),
    'total': ('Total des stats', '-total'),
    'speed': ('Vitesse', '-speed'),
}


def type_chart():
    return {
        t.name: {'double': t.double_damage_to, 'half': t.half_damage_to, 'none': t.no_damage_to}
        for t in Type.objects.all()
    }


def defensive_matchups(defender_types):
    """Classe les 18 types attaquants selon leur efficacité contre `defender_types`."""
    groups = {4: [], 2: [], 0.5: [], 0.25: [], 0: []}
    for attacking in Type.objects.all():
        multiplier = attacking.multiplier_against(defender_types)
        if multiplier in groups:
            groups[multiplier].append(attacking)
    return [
        ('Très vulnérable (×4)', 'x4', groups[4]),
        ('Vulnérable (×2)', 'x2', groups[2]),
        ('Résistant (×½)', 'half', groups[0.5]),
        ('Très résistant (×¼)', 'quarter', groups[0.25]),
        ('Immunisé (×0)', 'immune', groups[0]),
    ]


# =========================================================================== Pokédex

def pokemon_list(request):
    q = request.GET.get('q', '').strip()
    type_filter = request.GET.get('type', '')
    gen_filter = request.GET.get('gen', '')
    sort = request.GET.get('sort', 'id') if request.GET.get('sort') in SORTS else 'id'

    pokemons = Pokemon.objects.select_related('type1', 'type2').annotate(
        total=F('hp') + F('attack') + F('defense') + F('sp_attack') + F('sp_defense') + F('speed')
    )
    if q:
        number = q.lstrip('#')
        if number.isdigit():
            pokemon_id = int(number)
            if 1 <= pokemon_id <= MAX_POKEMON_ID:
                return redirect('pokemon_detail', pokemon_id)
            pokemons = pokemons.none()
        else:
            pokemons = pokemons.filter(search_text__contains=normalize(q))
    if type_filter:
        pokemons = pokemons.filter(Q(type1__name=type_filter) | Q(type2__name=type_filter))
    if gen_filter.isdigit():
        pokemons = pokemons.filter(generation=int(gen_filter))
    pokemons = pokemons.order_by(SORTS[sort][1], 'id')

    # Recherche par nom avec un seul résultat : on va directement sur la fiche.
    if q and not type_filter and not gen_filter and pokemons.count() == 1:
        return redirect(pokemons.first())

    page = Paginator(pokemons, PAGE_SIZE).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    return render(request, 'pokedex/pokemon_list.html', {
        'page': page,
        'q': q,
        'types': Type.objects.all(),
        'type_filter': type_filter,
        'generations': Pokemon.objects.values_list('generation', flat=True).distinct().order_by('generation'),
        'gen_filter': gen_filter,
        'sorts': [(key, label) for key, (label, _) in SORTS.items()],
        'sort': sort,
        'querystring': params.urlencode(),
        'total_count': Pokemon.objects.count(),
        'filtered': bool(q or type_filter or gen_filter),
    })


def pokemon_detail(request, pokemon_id):
    if not 1 <= pokemon_id <= MAX_POKEMON_ID:
        raise Http404('Ce Pokémon n\'existe pas.')
    try:
        # Les Pokémon non importés sont récupérés à la volée sur PokeAPI puis enregistrés.
        pokemon = get_or_import_pokemon(pokemon_id)
    except PokeApiError as exc:
        messages.error(request, f'Impossible de charger le Pokémon n°{pokemon_id} : {exc}')
        return redirect('pokemon_list')

    teams = Team.objects.annotate(n=Count('members')).order_by('name')
    return render(request, 'pokedex/pokemon_detail.html', {
        'pokemon': pokemon,
        'previous_id': pokemon.id - 1 if pokemon.id > 1 else None,
        'next_id': pokemon.id + 1 if pokemon.id < MAX_POKEMON_ID else None,
        'moves': pokemon.moves.select_related('type').order_by('-power'),
        'matchups': defensive_matchups(pokemon.type_names),
        'teams_available': [t for t in teams if t.n < TEAM_SIZE],
        'teams_with': Team.objects.filter(members__pokemon=pokemon),
    })


def pokemon_random(request):
    ids = list(Pokemon.objects.values_list('id', flat=True))
    if not ids:
        return redirect('pokemon_list')
    return redirect('pokemon_detail', random.choice(ids))


@require_POST
def pokemon_add_to_team(request, pokemon_id):
    pokemon = get_object_or_404(Pokemon, pk=pokemon_id)
    team_id = request.POST.get('team')
    if team_id == 'new':
        base = f'Équipe de {pokemon.name_fr}'
        name, n = base, 2
        while Team.objects.filter(name=name).exists():
            name, n = f'{base} {n}', n + 1
        team = Team.objects.create(name=name)
    else:
        team = get_object_or_404(Team, pk=team_id)
    try:
        team.add_pokemon(pokemon)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, f'{pokemon.name_fr} a rejoint l\'équipe « {team.name} » !')
    return redirect(pokemon)


# =========================================================================== Équipes

def team_list(request):
    teams = Team.objects.prefetch_related('members__pokemon__type1', 'members__pokemon__type2')
    return render(request, 'pokedex/team_list.html', {
        'teams': teams,
        'team_size': TEAM_SIZE,
        'records': BattleRecord.objects.all()[:10],
    })


def team_detail(request, team_id):
    team = get_object_or_404(Team, pk=team_id)
    pokemons = team.ordered_pokemons()
    all_types = list(Type.objects.all())
    # Pour chaque type attaquant : combien de membres y sont vulnérables / résistants.
    coverage = []
    for attacking in all_types:
        weak = sum(1 for p in pokemons if attacking.multiplier_against(p.type_names) > 1)
        resist = sum(1 for p in pokemons if attacking.multiplier_against(p.type_names) < 1)
        coverage.append({'type': attacking, 'weak': weak, 'resist': resist})
    return render(request, 'pokedex/team_detail.html', {
        'team': team,
        'pokemons': pokemons,
        'empty_slots': range(TEAM_SIZE - len(pokemons)),
        'coverage': coverage,
        'total_stats': sum(p.total_stats for p in pokemons),
    })


def team_create(request):
    form = TeamForm(request.POST or None)
    if form.is_valid():
        team = form.save()
        messages.success(request, f'Équipe « {team.name} » créée !')
        return redirect(team)
    return render(request, 'pokedex/team_form.html', {'form': form, 'pokemons_json': _pokemon_picker_data()})


def team_edit(request, team_id):
    team = get_object_or_404(Team, pk=team_id)
    form = TeamForm(request.POST or None, instance=team)
    if form.is_valid():
        form.save()
        messages.success(request, f'Équipe « {team.name} » mise à jour.')
        return redirect(team)
    return render(request, 'pokedex/team_form.html', {
        'form': form, 'team': team, 'pokemons_json': _pokemon_picker_data(),
    })


def _pokemon_picker_data():
    """Données pour l'aperçu des sprites dans le formulaire d'équipe."""
    return {p.id: p.sprite for p in Pokemon.objects.only('id', 'sprite')}


@require_POST
def team_delete(request, team_id):
    team = get_object_or_404(Team, pk=team_id)
    team.delete()
    messages.success(request, f'Équipe « {team.name} » supprimée.')
    return redirect('team_list')


@require_POST
def team_remove_member(request, team_id, pokemon_id):
    team = get_object_or_404(Team, pk=team_id)
    team.members.filter(pokemon_id=pokemon_id).delete()
    # On recompacte les positions.
    for position, member in enumerate(team.members.all()):
        if member.position != position:
            member.position = position
            member.save(update_fields=['position'])
    return redirect(team)


# =========================================================================== Combat

def battle_setup(request):
    if request.session.get(SESSION_BATTLE) and request.session[SESSION_BATTLE]['phase'] != 'over':
        return redirect('battle_arena')
    form = BattleSetupForm(request.POST or None, initial={'team': request.GET.get('team')})
    if form.is_valid():
        team = form.cleaned_data['team']
        opponent = form.cleaned_data['opponent']
        if opponent == 'random':
            ids = random.sample(list(Pokemon.objects.values_list('id', flat=True)), TEAM_SIZE)
            ai_pokemons = list(Pokemon.objects.filter(id__in=ids))
            random.shuffle(ai_pokemons)
            ai_name = random.choice(['Rival Régis', 'Dresseuse Ondine', 'Champion Pierre', 'Rival Silver', 'Topdresseur Peter'])
        else:
            ai_team = get_object_or_404(Team, pk=opponent)
            ai_pokemons = ai_team.ordered_pokemons()
            ai_name = f'Équipe « {ai_team.name} »'
        request.session[SESSION_BATTLE] = new_battle_state(
            team.name, team.ordered_pokemons(), ai_name, ai_pokemons,
            difficulty=form.cleaned_data['difficulty'], team_id=team.pk,
        )
        return redirect('battle_arena')
    return render(request, 'pokedex/battle_setup.html', {'form': form, 'has_teams': form.fields['team'].queryset.exists()})


def battle_arena(request):
    state = request.session.get(SESSION_BATTLE)
    if not state:
        return redirect('battle_setup')
    battle = Battle(state, type_chart())

    if request.method == 'POST':
        before = {side: [f['hp'] for f in state[side]['fighters']] for side in (PLAYER, AI)}
        active_before = {side: state[side]['active'] for side in (PLAYER, AI)}
        try:
            battle.play(request.POST.get('action'), int(request.POST.get('index', -1)))
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            state['hp_before'] = before
            state['active_before'] = active_before
            if battle.is_over:
                _record_battle(state)
        request.session.modified = True
        return redirect('battle_arena')  # Post/Redirect/Get : un F5 ne rejoue pas le tour

    # Les PV « avant » servent à animer la barre de vie côté navigateur.
    hp_before = state.pop('hp_before', None)
    active_before = state.pop('active_before', None)
    request.session.modified = True

    def view_side(side):
        data = state[side]
        active = data['active']
        fighter = data['fighters'][active]
        from_hp = fighter['hp']
        if hp_before and active_before and active_before[side] == active:
            from_hp = hp_before[side][active]
        return {
            'name': data['name'],
            'fighter': fighter,
            'from_hp': from_hp,
            'fighters': [dict(f, index=i, is_active=(i == active)) for i, f in enumerate(data['fighters'])],
            'alive': sum(1 for f in data['fighters'] if f['hp'] > 0),
        }

    player = view_side(PLAYER)
    target_types = battle.active(AI)['types']
    moves = [
        dict(move, index=i, effectiveness=battle.effectiveness(move['type'], target_types))
        for i, move in enumerate(player['fighter']['moves'])
    ]
    return render(request, 'pokedex/battle_arena.html', {
        'state': state,
        'player': player,
        'moves': moves,
        'ai': view_side(AI),
        'difficulty_label': DIFFICULTIES[state['difficulty']],
        'no_pp': not battle.usable_moves(player['fighter']),
    })


def _record_battle(state):
    if state.get('recorded'):
        return
    state['recorded'] = True
    won = state['winner'] == PLAYER
    team = Team.objects.filter(pk=state[PLAYER].get('team_id')).first()
    if team:
        if won:
            team.wins = F('wins') + 1
        else:
            team.losses = F('losses') + 1
        team.save(update_fields=['wins' if won else 'losses'])
    BattleRecord.objects.create(
        team=team, team_name=state[PLAYER]['name'], opponent_name=state[AI]['name'],
        won=won, turns=state['turn'] - 1,
    )


@require_POST
def battle_forfeit(request):
    state = request.session.get(SESSION_BATTLE)
    if state and state['phase'] != 'over':
        Battle(state, {}).forfeit()
        _record_battle(state)
        request.session.modified = True
    return redirect('battle_arena')


@require_POST
def battle_reset(request):
    request.session.pop(SESSION_BATTLE, None)
    return redirect('battle_setup')
