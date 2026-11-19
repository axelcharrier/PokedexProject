from django import template

register = template.Library()

SPRITE_URL = 'https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{}.png'


@register.filter
def sprite_url(pokemon_id):
    """Sprite d'un Pokémon à partir de son numéro (utile pour les évolutions non importées)."""
    return SPRITE_URL.format(pokemon_id)


@register.filter
def percent(value, maximum):
    try:
        return max(0, min(100, round(100 * float(value) / float(maximum), 1)))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


@register.filter
def hp_class(value, maximum):
    ratio = percent(value, maximum)
    if ratio > 50:
        return 'hp-high'
    if ratio > 20:
        return 'hp-mid'
    return 'hp-low'


@register.filter
def stat_class(value):
    value = int(value)
    if value >= 120:
        return 'stat-great'
    if value >= 90:
        return 'stat-good'
    if value >= 60:
        return 'stat-ok'
    return 'stat-low'


@register.filter
def pad3(value):
    return f'{int(value):03d}'


@register.simple_tag
def query_with(querystring, **kwargs):
    """Ajoute/remplace des paramètres dans une querystring existante (pagination)."""
    from django.http import QueryDict
    params = QueryDict(querystring, mutable=True)
    for key, val in kwargs.items():
        params[key] = val
    return params.urlencode()
