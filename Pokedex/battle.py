"""Moteur de combat au tour par tour.

L'état complet d'un combat est un simple dictionnaire sérialisable en JSON :
il est stocké dans la session Django entre deux requêtes. La classe `Battle`
manipule cet état ; elle ne dépend pas de la base de données, ce qui la rend
facile à tester.

Règles (inspirées des jeux, simplifiées) :
- tous les Pokémon sont niveau 50, statistiques calculées à partir des stats de base ;
- chaque tour, le joueur choisit une capacité ou change de Pokémon ;
- un changement passe toujours en premier, sinon le plus rapide attaque en premier ;
- dégâts = formule officielle simplifiée × STAB (1,5) × efficacité du type × critique (1,5) × aléa (0,85–1) ;
- une capacité peut rater selon sa précision et consomme des PP ;
- sans PP, le Pokémon utilise « Lutte » (50 de puissance, 1/4 des PV max en contrecoup) ;
- le premier camp dont les 5 Pokémon sont K.O. perd.
"""

import random

LEVEL = 50
CRIT_CHANCE = 1 / 24
STRUGGLE = {
    'name': 'struggle', 'name_fr': 'Lutte', 'type': None, 'type_fr': '???',
    'power': 50, 'accuracy': None, 'damage_class': 'physical', 'pp': 1, 'max_pp': 1,
}
DIFFICULTIES = {'facile': 'Facile', 'normal': 'Normal', 'difficile': 'Difficile'}

PLAYER, AI = 'player', 'ai'


def compute_stat(base, is_hp=False):
    """Statistique au niveau 50 avec IV parfaits (31) et sans EV."""
    value = (2 * base + 31) * LEVEL // 100
    return value + LEVEL + 10 if is_hp else value + 5


def build_fighter(pokemon):
    """Transforme un modèle Pokemon en combattant (dict JSON)."""
    max_hp = compute_stat(pokemon.hp, is_hp=True)
    return {
        'id': pokemon.id,
        'name': pokemon.name_fr,
        'types': pokemon.type_names,
        'type_badges': [[t.name, t.name_fr] for t in pokemon.types],
        'max_hp': max_hp,
        'hp': max_hp,
        'stats': {
            'attack': compute_stat(pokemon.attack),
            'defense': compute_stat(pokemon.defense),
            'sp_attack': compute_stat(pokemon.sp_attack),
            'sp_defense': compute_stat(pokemon.sp_defense),
            'speed': compute_stat(pokemon.speed),
        },
        'moves': [
            {
                'name': m.name, 'name_fr': m.name_fr, 'type': m.type.name, 'type_fr': m.type.name_fr,
                'power': m.power, 'accuracy': m.accuracy, 'damage_class': m.damage_class,
                'pp': m.pp, 'max_pp': m.pp,
            }
            for m in pokemon.moves.select_related('type').order_by('-power')
        ],
        'sprite_front': pokemon.sprite_animated or pokemon.sprite,
        'sprite_back': pokemon.sprite_animated_back or pokemon.sprite_back or pokemon.sprite,
    }


def new_battle_state(player_name, player_pokemons, ai_name, ai_pokemons, difficulty='normal', team_id=None):
    return {
        PLAYER: {'name': player_name, 'team_id': team_id, 'active': 0,
                 'fighters': [build_fighter(p) for p in player_pokemons]},
        AI: {'name': ai_name, 'active': 0, 'fighters': [build_fighter(p) for p in ai_pokemons]},
        'difficulty': difficulty if difficulty in DIFFICULTIES else 'normal',
        'turn': 1,
        'phase': 'choose',   # choose | switch (remplacement forcé) | over
        'winner': None,
        'log': [{'text': f'{ai_name} veut se battre !', 'kind': 'info'}],
        'anim': {},
        'recorded': False,
    }


class Battle:
    def __init__(self, state, type_chart, rng=None):
        """`type_chart` : {type: {'double': [...], 'half': [...], 'none': [...]}}"""
        self.state = state
        self.chart = type_chart
        self.rng = rng or random.Random()

    # ------------------------------------------------------------------ accès pratiques

    def side(self, who):
        return self.state[who]

    def active(self, who):
        side = self.state[who]
        return side['fighters'][side['active']]

    @staticmethod
    def other(who):
        return AI if who == PLAYER else PLAYER

    def alive_indexes(self, who):
        return [i for i, f in enumerate(self.state[who]['fighters']) if f['hp'] > 0]

    @property
    def is_over(self):
        return self.state['phase'] == 'over'

    def log(self, text, kind='info'):
        self.state['log'].append({'text': text, 'kind': kind})

    # ------------------------------------------------------------------ calculs

    def effectiveness(self, move_type, defender_types):
        if move_type is None:
            return 1.0
        relations = self.chart.get(move_type, {})
        multiplier = 1.0
        for t in defender_types:
            if t in relations.get('none', []):
                multiplier *= 0
            elif t in relations.get('double', []):
                multiplier *= 2
            elif t in relations.get('half', []):
                multiplier *= 0.5
        return multiplier

    def base_damage(self, attacker, defender, move):
        """Dégâts sans aléa ni critique (utilisé aussi par l'IA pour estimer)."""
        if move['damage_class'] == 'special':
            atk, dfn = attacker['stats']['sp_attack'], defender['stats']['sp_defense']
        else:
            atk, dfn = attacker['stats']['attack'], defender['stats']['defense']
        damage = ((2 * LEVEL // 5 + 2) * move['power'] * atk // dfn) // 50 + 2
        stab = 1.5 if move['type'] in attacker['types'] else 1.0
        return damage * stab * self.effectiveness(move['type'], defender['types'])

    def usable_moves(self, fighter):
        moves = [i for i, m in enumerate(fighter['moves']) if m['pp'] > 0]
        return moves

    # ------------------------------------------------------------------ actions

    def attack(self, who, move_index):
        attacker, defender = self.active(who), self.active(self.other(who))
        if attacker['hp'] <= 0:
            return
        if move_index is None:
            move = STRUGGLE
            self.log(f"{attacker['name']} n'a plus de PP !", who)
        else:
            move = attacker['moves'][move_index]
            move['pp'] -= 1
        owner = '' if who == PLAYER else ' adverse'
        self.log(f"{attacker['name']}{owner} utilise {move['name_fr']} !", who)

        if move['accuracy'] is not None and self.rng.randint(1, 100) > move['accuracy']:
            self.log(f"Mais l'attaque de {attacker['name']} échoue !", 'miss')
            return

        multiplier = self.effectiveness(move['type'], defender['types'])
        if multiplier == 0:
            self.log(f"Ça n'affecte pas {defender['name']}…", 'weak')
            return

        damage = self.base_damage(attacker, defender, move)
        crit = self.rng.random() < CRIT_CHANCE
        if crit:
            damage *= 1.5
        damage = max(1, int(damage * self.rng.uniform(0.85, 1.0)))
        damage = min(damage, defender['hp'])
        defender['hp'] -= damage
        self.state['anim'][self.other(who)] = 'hit'

        if crit:
            self.log('Coup critique !', 'crit')
        if multiplier > 1:
            self.log("C'est super efficace !", 'super')
        elif multiplier < 1:
            self.log("Ce n'est pas très efficace…", 'weak')
        target = '' if who == AI else ' adverse'
        self.log(f"{defender['name']}{target} perd {damage} PV.", 'damage')

        if move is STRUGGLE:
            recoil = min(attacker['hp'], max(1, attacker['max_hp'] // 4))
            attacker['hp'] -= recoil
            self.log(f"{attacker['name']} subit {recoil} PV de contrecoup.", 'damage')

        for fighter, side in ((defender, self.other(who)), (attacker, who)):
            if fighter['hp'] <= 0:
                self.log(f"{fighter['name']}{'' if side == PLAYER else ' adverse'} est K.O. !", 'ko')
                self.state['anim'][side] = 'ko'

    def switch(self, who, index):
        side = self.side(who)
        previous = self.active(who)
        side['active'] = index
        fighter = self.active(who)
        if who == PLAYER:
            if previous['hp'] > 0:
                self.log(f"Reviens, {previous['name']} !", PLAYER)
            self.log(f"En avant, {fighter['name']} !", PLAYER)
        else:
            self.log(f"{side['name']} envoie {fighter['name']} !", AI)
        self.state['anim'][who] = 'enter'

    # ------------------------------------------------------------------ IA

    def ai_choose_move(self):
        fighter, target = self.active(AI), self.active(PLAYER)
        usable = self.usable_moves(fighter)
        if not usable:
            return None
        difficulty = self.state['difficulty']
        if difficulty == 'facile' or (difficulty == 'normal' and self.rng.random() < 0.25):
            return self.rng.choice(usable)

        def expected(i):
            move = fighter['moves'][i]
            return self.base_damage(fighter, target, move) * (move['accuracy'] or 100) / 100

        return max(usable, key=expected)

    def ai_choose_replacement(self):
        candidates = self.alive_indexes(AI)
        if self.state['difficulty'] != 'difficile':
            return candidates[0]
        target = self.active(PLAYER)

        def matchup(i):
            fighter = self.side(AI)['fighters'][i]
            best = max((self.base_damage(fighter, target, m) for m in fighter['moves']), default=0)
            return best / max(1, target['hp'])

        return max(candidates, key=matchup)

    # ------------------------------------------------------------------ déroulement d'un tour

    def play(self, action, index):
        """Joue l'action du joueur. `action` vaut 'move' ou 'switch'. Lève ValueError si invalide."""
        if self.is_over:
            raise ValueError('Le combat est terminé.')
        self.state['log'] = []
        self.state['anim'] = {}
        phase = self.state['phase']

        if action == 'switch':
            if index not in self.alive_indexes(PLAYER) or index == self.side(PLAYER)['active']:
                raise ValueError('Ce Pokémon ne peut pas entrer au combat.')
            self.switch(PLAYER, index)
            if phase == 'switch':  # remplacement après un K.O. : pas d'attaque adverse
                self.state['phase'] = 'choose'
                return
            self.attack(AI, self.ai_choose_move())
        elif action == 'move':
            if phase != 'choose':
                raise ValueError('Vous devez d\'abord envoyer un nouveau Pokémon.')
            fighter = self.active(PLAYER)
            if self.usable_moves(fighter):
                if index not in self.usable_moves(fighter):
                    raise ValueError('Capacité indisponible.')
                player_move = index
            else:
                player_move = None  # Lutte
            ai_move = self.ai_choose_move()
            order = self.turn_order()
            for who in order:
                if self.active(PLAYER)['hp'] <= 0 or self.active(AI)['hp'] <= 0:
                    break
                self.attack(who, player_move if who == PLAYER else ai_move)
        else:
            raise ValueError('Action inconnue.')

        self.state['turn'] += 1
        self.end_of_turn()

    def turn_order(self):
        player_speed = self.active(PLAYER)['stats']['speed']
        ai_speed = self.active(AI)['stats']['speed']
        if player_speed == ai_speed:
            return [PLAYER, AI] if self.rng.random() < 0.5 else [AI, PLAYER]
        return [PLAYER, AI] if player_speed > ai_speed else [AI, PLAYER]

    def end_of_turn(self):
        player_ko = self.active(PLAYER)['hp'] <= 0
        ai_ko = self.active(AI)['hp'] <= 0
        player_left = self.alive_indexes(PLAYER)
        ai_left = self.alive_indexes(AI)

        if not player_left or not ai_left:
            self.state['phase'] = 'over'
            self.state['winner'] = PLAYER if ai_left == [] and player_left else AI
            if self.state['winner'] == PLAYER:
                self.log(f"Vous avez vaincu {self.side(AI)['name']} !", 'win')
            else:
                self.log('Tous vos Pokémon sont K.O.… Vous avez perdu.', 'lose')
            return
        if ai_ko:
            self.switch(AI, self.ai_choose_replacement())
        if player_ko:
            self.state['phase'] = 'switch'
            self.log('Choisissez le prochain Pokémon à envoyer.', 'info')

    def forfeit(self):
        self.state['phase'] = 'over'
        self.state['winner'] = AI
        self.state['log'] = [{'text': 'Vous avez abandonné le combat.', 'kind': 'lose'}]
