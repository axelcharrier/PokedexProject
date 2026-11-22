import random

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .battle import AI, PLAYER, Battle, compute_stat, new_battle_state
from .models import Move, Pokemon, Team, Type, normalize
from .services.importer import select_moves
from .services.pokeapi import is_usable_move

CHART = {
    'fire': {'double': ['grass'], 'half': ['water', 'fire'], 'none': []},
    'water': {'double': ['fire'], 'half': ['grass', 'water'], 'none': []},
    'grass': {'double': ['water'], 'half': ['fire', 'grass'], 'none': []},
    'normal': {'double': [], 'half': [], 'none': ['ghost']},
}


def make_types():
    types = {}
    for name, fr in [('fire', 'Feu'), ('water', 'Eau'), ('grass', 'Plante'), ('normal', 'Normal'), ('ghost', 'Spectre')]:
        rel = CHART.get(name, {'double': [], 'half': [], 'none': []})
        types[name] = Type.objects.create(
            name=name, name_fr=fr, double_damage_to=rel['double'], half_damage_to=rel['half'], no_damage_to=rel['none'],
        )
    return types


def make_pokemon(pid, name_fr, type1, moves, speed=50, **stats):
    defaults = dict(hp=60, attack=60, defense=60, sp_attack=60, sp_defense=60, speed=speed)
    defaults.update(stats)
    pokemon = Pokemon.objects.create(
        id=pid, name=f'poke{pid}', name_fr=name_fr, type1=type1, height=10, weight=100, **defaults,
    )
    pokemon.moves.set(moves)
    return pokemon


class DataMixin:
    def setUp(self):
        self.types = make_types()
        t = self.types
        self.ember = Move.objects.create(name='ember', name_fr='Flammèche', type=t['fire'], power=40, accuracy=100, pp=25, damage_class='special')
        self.bubble = Move.objects.create(name='bubble', name_fr='Écume', type=t['water'], power=40, accuracy=100, pp=30, damage_class='special')
        self.tackle = Move.objects.create(name='tackle', name_fr='Charge', type=t['normal'], power=40, accuracy=100, pp=35, damage_class='physical')
        self.pokemons = [
            make_pokemon(4, 'Salamèche', t['fire'], [self.ember, self.tackle], speed=65),
            make_pokemon(7, 'Carapuce', t['water'], [self.bubble, self.tackle], speed=43),
            make_pokemon(1, 'Bulbizarre', t['grass'], [self.tackle], speed=45),
            make_pokemon(25, 'Pikachu', t['normal'], [self.tackle], speed=90),
            make_pokemon(92, 'Fantominus', t['ghost'], [self.tackle], speed=80),
            make_pokemon(133, 'Évoli', t['normal'], [self.tackle], speed=55),
        ]


class HelpersTests(TestCase):
    def test_normalize_removes_accents(self):
        self.assertEqual(normalize('Salamèche'), 'salameche')
        self.assertEqual(normalize('  ÉVOLI '), 'evoli')

    def test_compute_stat_level_50(self):
        self.assertEqual(compute_stat(100, is_hp=True), 175)
        self.assertEqual(compute_stat(100), 120)

    def test_usable_move_filter(self):
        base = {'name': 'x', 'power': 80, 'accuracy': 100, 'damage_class': 'physical', 'type': 'fire'}
        self.assertTrue(is_usable_move(base))
        self.assertFalse(is_usable_move({**base, 'power': None}))
        self.assertFalse(is_usable_move({**base, 'damage_class': 'status'}))
        self.assertFalse(is_usable_move({**base, 'name': 'explosion'}))
        self.assertFalse(is_usable_move({**base, 'accuracy': 50}))


class SelectMovesTests(DataMixin, TestCase):
    def test_prefers_stab_then_variety(self):
        flamethrower = Move.objects.create(name='flamethrower', name_fr='Lance-Flammes', type=self.types['fire'], power=90, accuracy=100, pp=15, damage_class='special')
        chosen = select_moves(['fire'], [self.ember, self.tackle, flamethrower, self.bubble], count=3)
        self.assertEqual(chosen[0], flamethrower)  # meilleure capacité STAB
        self.assertEqual({m.type.name for m in chosen}, {'fire', 'water', 'normal'})


class BattleEngineTests(DataMixin, TestCase):
    def battle(self, player, ai, difficulty='difficile', seed=1):
        state = new_battle_state('Moi', player, 'IA', ai, difficulty=difficulty)
        return Battle(state, CHART, rng=random.Random(seed))

    def test_type_effectiveness(self):
        b = self.battle(self.pokemons[:1], self.pokemons[1:2])
        self.assertEqual(b.effectiveness('fire', ['grass']), 2)
        self.assertEqual(b.effectiveness('fire', ['water']), 0.5)
        self.assertEqual(b.effectiveness('normal', ['ghost']), 0)
        self.assertEqual(b.effectiveness(None, ['ghost']), 1)

    def test_super_effective_hits_harder(self):
        b = self.battle(self.pokemons[:1], self.pokemons[1:3])
        fire = b.active(PLAYER)
        ember = fire['moves'][[m['name'] for m in fire['moves']].index('ember')]
        vs_water = b.base_damage(fire, b.state[AI]['fighters'][0], ember)
        vs_grass = b.base_damage(fire, b.state[AI]['fighters'][1], ember)
        self.assertEqual(vs_grass, vs_water * 4)

    def test_faster_pokemon_attacks_first(self):
        b = self.battle([self.pokemons[3]], [self.pokemons[1]])  # Pikachu (90) vs Carapuce (43)
        self.assertEqual(b.turn_order(), [PLAYER, AI])

    def test_turn_consumes_pp_and_deals_damage(self):
        b = self.battle([self.pokemons[0]], [self.pokemons[2]])
        ai_hp = b.active(AI)['hp']
        b.play('move', 0)
        self.assertLess(b.active(AI)['hp'], ai_hp)
        self.assertEqual(b.active(PLAYER)['moves'][0]['pp'], b.active(PLAYER)['moves'][0]['max_pp'] - 1)
        self.assertEqual(b.state['turn'], 2)

    def test_immune_target_takes_no_damage(self):
        b = self.battle([self.pokemons[3]], [self.pokemons[4]])  # Charge (Normal) contre Spectre
        hp = b.active(AI)['hp']
        b.play('move', 0)
        self.assertEqual(b.active(AI)['hp'], hp)

    def test_switch_and_forced_replacement(self):
        b = self.battle(self.pokemons[:2], self.pokemons[2:4])
        b.play('switch', 1)
        self.assertEqual(b.state[PLAYER]['active'], 1)
        b.active(PLAYER)['hp'] = 1
        b.state[AI]['fighters'][b.state[AI]['active']]['hp'] = 999  # l'IA survit
        b.play('move', 0)
        if b.active(PLAYER)['hp'] == 0:
            self.assertEqual(b.state['phase'], 'switch')
            with self.assertRaises(ValueError):
                b.play('move', 0)
            b.play('switch', 0)
            self.assertEqual(b.state['phase'], 'choose')

    def test_cannot_switch_to_fainted(self):
        b = self.battle(self.pokemons[:2], self.pokemons[2:4])
        b.state[PLAYER]['fighters'][1]['hp'] = 0
        with self.assertRaises(ValueError):
            b.play('switch', 1)

    def test_battle_ends_when_team_is_ko(self):
        b = self.battle([self.pokemons[0]], [self.pokemons[2]])
        for _ in range(100):
            if b.is_over:
                break
            b.play('move', 0)
        self.assertTrue(b.is_over)
        self.assertIn(b.state['winner'], (PLAYER, AI))

    def test_struggle_when_no_pp(self):
        b = self.battle([self.pokemons[2]], [self.pokemons[1]])
        for move in b.active(PLAYER)['moves']:
            move['pp'] = 0
        hp = b.active(PLAYER)['hp']
        b.play('move', 0)
        self.assertTrue(any('Lutte' in e['text'] for e in b.state['log']))
        self.assertLess(b.active(PLAYER)['hp'], hp)  # contrecoup (+ attaque adverse)


class TeamTests(DataMixin, TestCase):
    def test_team_limited_to_five_without_duplicates(self):
        team = Team.objects.create(name='Test')
        for p in self.pokemons[:5]:
            team.add_pokemon(p)
        self.assertTrue(team.is_complete)
        with self.assertRaises(ValidationError):
            team.add_pokemon(self.pokemons[5])
        team2 = Team.objects.create(name='Test 2')
        team2.add_pokemon(self.pokemons[0])
        with self.assertRaises(ValidationError):
            team2.add_pokemon(self.pokemons[0])

    def test_create_team_via_form(self):
        data = {'name': 'Les Starters', 'slot0': 4, 'slot1': 7, 'slot2': 1, 'slot3': 25, 'slot4': 92}
        response = self.client.post(reverse('team_create'), data)
        team = Team.objects.get(name='Les Starters')
        self.assertRedirects(response, team.get_absolute_url())
        self.assertEqual([p.id for p in team.ordered_pokemons()], [4, 7, 1, 25, 92])

    def test_form_rejects_duplicates(self):
        data = {'name': 'Doublons', 'slot0': 4, 'slot1': 4}
        response = self.client.post(reverse('team_create'), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Team.objects.filter(name='Doublons').exists())


class ViewTests(DataMixin, TestCase):
    def test_list_and_detail(self):
        self.assertContains(self.client.get(reverse('pokemon_list')), 'Salamèche')
        response = self.client.get(reverse('pokemon_detail', args=[4]))
        self.assertContains(response, 'Flammèche')
        self.assertContains(response, 'id="next-link"')

    def test_search_without_accent_redirects_to_single_result(self):
        response = self.client.get(reverse('pokemon_list'), {'q': 'salameche'})
        self.assertRedirects(response, reverse('pokemon_detail', args=[4]))

    def test_search_by_number(self):
        response = self.client.get(reverse('pokemon_list'), {'q': '#007'})
        self.assertRedirects(response, reverse('pokemon_detail', args=[7]))

    def test_search_several_results(self):
        response = self.client.get(reverse('pokemon_list'), {'q': 'a'})
        self.assertEqual(response.status_code, 200)

    def test_full_battle_flow(self):
        team = Team.objects.create(name='Équipe A')
        for p in self.pokemons[:5]:
            team.add_pokemon(p)
        response = self.client.post(reverse('battle_setup'), {'team': team.id, 'opponent': 'random', 'difficulty': 'normal'})
        self.assertRedirects(response, reverse('battle_arena'))
        self.assertEqual(self.client.get(reverse('battle_arena')).status_code, 200)

        for _ in range(300):
            state = self.client.session['battle']
            if state['phase'] == 'over':
                break
            if state['phase'] == 'switch':
                alive = [i for i, f in enumerate(state['player']['fighters']) if f['hp'] > 0]
                self.client.post(reverse('battle_arena'), {'action': 'switch', 'index': alive[0]})
            else:
                fighter = state['player']['fighters'][state['player']['active']]
                usable = [i for i, m in enumerate(fighter['moves']) if m['pp'] > 0] or [0]
                self.client.post(reverse('battle_arena'), {'action': 'move', 'index': usable[0]})
            self.assertEqual(self.client.get(reverse('battle_arena')).status_code, 200)

        self.assertEqual(self.client.session['battle']['phase'], 'over')
        team.refresh_from_db()
        self.assertEqual(team.wins + team.losses, 1)
        self.assertContains(self.client.get(reverse('team_list')), 'Équipe A')
