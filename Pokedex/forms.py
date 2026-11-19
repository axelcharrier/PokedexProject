from django import forms
from django.db.models import Count

from .battle import DIFFICULTIES
from .models import TEAM_SIZE, Pokemon, Team


class PokemonChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'#{obj.number} {obj.name_fr}'


class TeamForm(forms.ModelForm):
    """Nom de l'équipe + 5 emplacements (au moins un rempli, pas de doublon)."""

    class Meta:
        model = Team
        fields = ['name']
        widgets = {'name': forms.TextInput(attrs={'placeholder': 'Ex. : Les Invincibles', 'autofocus': True})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = Pokemon.objects.all()
        current = self.instance.ordered_pokemons() if self.instance.pk else []
        for i in range(TEAM_SIZE):
            self.fields[f'slot{i}'] = PokemonChoiceField(
                queryset=queryset, required=False, label=f'Pokémon {i + 1}',
                empty_label='— Libre —',
                initial=current[i].pk if i < len(current) else None,
            )

    @property
    def slot_fields(self):
        return [self[f'slot{i}'] for i in range(TEAM_SIZE)]

    def clean(self):
        cleaned = super().clean()
        chosen = [cleaned.get(f'slot{i}') for i in range(TEAM_SIZE)]
        chosen = [p for p in chosen if p is not None]
        if not chosen:
            raise forms.ValidationError('Choisissez au moins un Pokémon.')
        if len({p.pk for p in chosen}) != len(chosen):
            raise forms.ValidationError('Un même Pokémon ne peut apparaître qu\'une fois dans une équipe.')
        cleaned['pokemons'] = chosen
        return cleaned

    def save(self, commit=True):
        team = super().save(commit=True)
        team.members.all().delete()
        for position, pokemon in enumerate(self.cleaned_data['pokemons']):
            team.members.create(pokemon=pokemon, position=position)
        return team


def complete_teams():
    return Team.objects.annotate(n=Count('members')).filter(n=TEAM_SIZE).order_by('name')


class BattleSetupForm(forms.Form):
    team = forms.ModelChoiceField(queryset=Team.objects.none(), label='Votre équipe', empty_label=None)
    opponent = forms.ChoiceField(label='Adversaire (contrôlé par l\'IA)')
    difficulty = forms.ChoiceField(
        label='Difficulté', choices=list(DIFFICULTIES.items()), initial='normal', widget=forms.RadioSelect,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        teams = complete_teams()
        self.fields['team'].queryset = teams
        self.fields['opponent'].choices = [('random', '🎲 Équipe aléatoire')] + [
            (str(t.pk), f'Équipe « {t.name} »') for t in teams
        ]
