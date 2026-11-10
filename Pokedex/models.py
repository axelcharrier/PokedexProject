import unicodedata

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

TEAM_SIZE = 5
MAX_POKEMON_ID = 1025  # dernier Pokémon connu de l'API (navigation au-delà des 251 importés)


def normalize(text):
    """Minuscules sans accents : « Salamèche » -> « salameche »."""
    decomposed = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).lower().strip()


class Type(models.Model):
    """Type élémentaire (Feu, Eau...) et sa table d'efficacité offensive."""

    name = models.CharField(max_length=20, unique=True)  # nom anglais (clé PokeAPI)
    name_fr = models.CharField(max_length=30)
    double_damage_to = models.JSONField(default=list)
    half_damage_to = models.JSONField(default=list)
    no_damage_to = models.JSONField(default=list)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.name_fr

    def multiplier_against(self, defender_type_names):
        """Multiplicateur de dégâts de ce type contre une liste de types défenseurs."""
        multiplier = 1.0
        for defender in defender_type_names:
            if defender in self.no_damage_to:
                multiplier *= 0
            elif defender in self.double_damage_to:
                multiplier *= 2
            elif defender in self.half_damage_to:
                multiplier *= 0.5
        return multiplier


class Move(models.Model):
    """Capacité offensive utilisable en combat."""

    PHYSICAL, SPECIAL = 'physical', 'special'

    name = models.CharField(max_length=50, unique=True)
    name_fr = models.CharField(max_length=60)
    type = models.ForeignKey(Type, on_delete=models.PROTECT, related_name='moves')
    power = models.PositiveIntegerField()
    accuracy = models.PositiveIntegerField(null=True, blank=True)  # None = ne rate jamais
    pp = models.PositiveIntegerField(default=10)
    damage_class = models.CharField(max_length=10)

    def __str__(self):
        return self.name_fr


class Pokemon(models.Model):
    """Un Pokémon importé depuis PokeAPI. La clé primaire est son numéro de Pokédex."""

    id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=50, unique=True)
    name_fr = models.CharField(max_length=50)
    search_text = models.CharField(max_length=120, db_index=True, editable=False)
    genus_fr = models.CharField(max_length=80, blank=True)
    description_fr = models.TextField(blank=True)
    generation = models.PositiveSmallIntegerField(default=1)
    is_legendary = models.BooleanField(default=False)
    is_mythical = models.BooleanField(default=False)

    height = models.PositiveIntegerField(help_text='en décimètres')
    weight = models.PositiveIntegerField(help_text='en hectogrammes')
    base_experience = models.PositiveIntegerField(null=True, blank=True)

    type1 = models.ForeignKey(Type, on_delete=models.PROTECT, related_name='+')
    type2 = models.ForeignKey(Type, on_delete=models.PROTECT, related_name='+', null=True, blank=True)

    hp = models.PositiveIntegerField()
    attack = models.PositiveIntegerField()
    defense = models.PositiveIntegerField()
    sp_attack = models.PositiveIntegerField()
    sp_defense = models.PositiveIntegerField()
    speed = models.PositiveIntegerField()

    sprite = models.URLField(blank=True)
    sprite_back = models.URLField(blank=True)
    sprite_shiny = models.URLField(blank=True)
    sprite_animated = models.URLField(blank=True)
    sprite_animated_back = models.URLField(blank=True)
    artwork = models.URLField(blank=True)
    artwork_shiny = models.URLField(blank=True)
    cry = models.URLField(blank=True)

    abilities = models.JSONField(default=list)   # [{"name_fr": ..., "hidden": bool}]
    evolutions = models.JSONField(default=list)  # [{"id": .., "name": .., "name_fr": ..}]
    moves = models.ManyToManyField(Move, blank=True, related_name='pokemons')

    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'#{self.id:03d} {self.name_fr}'

    def save(self, *args, **kwargs):
        self.search_text = normalize(f'{self.name_fr} {self.name}')
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('pokemon_detail', args=[self.id])

    @property
    def number(self):
        return f'{self.id:03d}'

    @property
    def types(self):
        return [t for t in (self.type1, self.type2) if t is not None]

    @property
    def type_names(self):
        return [t.name for t in self.types]

    @property
    def total_stats(self):
        return self.hp + self.attack + self.defense + self.sp_attack + self.sp_defense + self.speed

    @property
    def stats(self):
        return [
            ('PV', self.hp),
            ('Attaque', self.attack),
            ('Défense', self.defense),
            ('Att. Spé.', self.sp_attack),
            ('Déf. Spé.', self.sp_defense),
            ('Vitesse', self.speed),
        ]

    @property
    def height_m(self):
        return self.height / 10

    @property
    def weight_kg(self):
        return self.weight / 10


class Team(models.Model):
    """Équipe de 5 Pokémon créée par l'utilisateur."""

    name = models.CharField('nom', max_length=40, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    wins = models.PositiveIntegerField(default=0)
    losses = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('team_detail', args=[self.id])

    def ordered_pokemons(self):
        return [m.pokemon for m in self.members.select_related('pokemon__type1', 'pokemon__type2')]

    @property
    def is_complete(self):
        return self.members.count() == TEAM_SIZE

    def add_pokemon(self, pokemon):
        """Ajoute un Pokémon à la première place libre. Lève ValidationError si impossible."""
        used = set(self.members.values_list('position', flat=True))
        if len(used) >= TEAM_SIZE:
            raise ValidationError(f"L'équipe « {self.name} » est déjà complète.")
        if self.members.filter(pokemon=pokemon).exists():
            raise ValidationError(f'{pokemon.name_fr} fait déjà partie de « {self.name} ».')
        position = min(set(range(TEAM_SIZE)) - used)
        return TeamMember.objects.create(team=self, pokemon=pokemon, position=position)


class TeamMember(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='members')
    pokemon = models.ForeignKey(Pokemon, on_delete=models.CASCADE, related_name='memberships')
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ['position']
        constraints = [
            models.UniqueConstraint(fields=['team', 'position'], name='unique_team_position'),
            models.UniqueConstraint(fields=['team', 'pokemon'], name='unique_team_pokemon'),
        ]

    def __str__(self):
        return f'{self.team} – {self.pokemon}'


class BattleRecord(models.Model):
    """Historique des combats terminés."""

    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, related_name='battles')
    team_name = models.CharField(max_length=40)
    opponent_name = models.CharField(max_length=60)
    won = models.BooleanField()
    turns = models.PositiveIntegerField()
    played_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-played_at']
