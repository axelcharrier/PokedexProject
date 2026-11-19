from django.urls import path

from . import views

urlpatterns = [
    path('', views.pokemon_list, name='pokemon_list'),
    path('pokemon/<int:pokemon_id>/', views.pokemon_detail, name='pokemon_detail'),
    path('pokemon/<int:pokemon_id>/ajouter/', views.pokemon_add_to_team, name='pokemon_add_to_team'),
    path('pokemon/aleatoire/', views.pokemon_random, name='pokemon_random'),

    path('equipes/', views.team_list, name='team_list'),
    path('equipes/nouvelle/', views.team_create, name='team_create'),
    path('equipes/<int:team_id>/', views.team_detail, name='team_detail'),
    path('equipes/<int:team_id>/modifier/', views.team_edit, name='team_edit'),
    path('equipes/<int:team_id>/supprimer/', views.team_delete, name='team_delete'),
    path('equipes/<int:team_id>/retirer/<int:pokemon_id>/', views.team_remove_member, name='team_remove_member'),

    path('combat/', views.battle_setup, name='battle_setup'),
    path('combat/arene/', views.battle_arena, name='battle_arena'),
    path('combat/abandon/', views.battle_forfeit, name='battle_forfeit'),
    path('combat/nouveau/', views.battle_reset, name='battle_reset'),
]
