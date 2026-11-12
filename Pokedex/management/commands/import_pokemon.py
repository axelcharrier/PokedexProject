import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from Pokedex.services import pokeapi
from Pokedex.services.importer import import_pokemons


class Command(BaseCommand):
    help = 'Importe les Pokémon depuis PokeAPI dans la base de données locale.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--limit', type=int, default=settings.POKEDEX_DEFAULT_LIMIT,
            help='Nombre de Pokémon à importer à partir du n°1 (défaut : %(default)s).',
        )
        parser.add_argument('--start', type=int, default=1, help='Premier numéro à importer (défaut : 1).')
        parser.add_argument('--workers', type=int, default=8, help='Requêtes HTTP en parallèle (défaut : 8).')

    def handle(self, *args, limit, start, workers, **options):
        ids = range(start, start + limit)
        self.stdout.write(f'Import des Pokémon n°{start} à {start + limit - 1} depuis PokeAPI...')
        begin = time.monotonic()
        labels = {'pokemon': 'Pokémon', 'moves': 'Capacités'}

        def progress(step, done, total):
            self.stdout.write(f'\r  {labels[step]:<10} {done:>4}/{total}', ending='')
            if done == total:
                self.stdout.write('')

        try:
            saved, errors = import_pokemons(ids, workers=workers, progress=progress)
        except pokeapi.PokeApiError as exc:
            raise CommandError(str(exc)) from exc

        for error in errors:
            self.stderr.write(self.style.WARNING(error))
        self.stdout.write(self.style.SUCCESS(
            f'{len(saved)} Pokémon importés en {time.monotonic() - begin:.0f} s.'
        ))
