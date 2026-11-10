from django.contrib import admin

from .models import BattleRecord, Move, Pokemon, Team, TeamMember, Type


@admin.register(Pokemon)
class PokemonAdmin(admin.ModelAdmin):
    list_display = ('id', 'name_fr', 'name', 'type1', 'type2', 'generation')
    list_filter = ('generation', 'type1', 'is_legendary')
    search_fields = ('name_fr', 'name')
    filter_horizontal = ('moves',)


@admin.register(Move)
class MoveAdmin(admin.ModelAdmin):
    list_display = ('name_fr', 'name', 'type', 'power', 'accuracy', 'pp', 'damage_class')
    list_filter = ('type', 'damage_class')
    search_fields = ('name_fr', 'name')


class TeamMemberInline(admin.TabularInline):
    model = TeamMember
    extra = 0


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at', 'wins', 'losses')
    inlines = [TeamMemberInline]


admin.site.register(Type)
admin.site.register(BattleRecord)
