"""Routes principales du projet : l'application Pokedex est montée à la racine."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('Pokedex.urls')),
]
