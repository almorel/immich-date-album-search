# immich_photos

CLI Python 3 pour interroger l'API d'un serveur [Immich](https://immich.app/) et :

1. rechercher des photos/vidéos selon une plage de dates et leur appartenance (ou non) à un album,
2. ajouter les photos trouvées à un album (existant ou à créer).

## Installation

```bash
pip install -r requirements.txt
```

Seule dépendance : `requests`.

## Configuration

Le script a besoin de l'URL de votre serveur Immich et d'une clé API.

```bash
export IMMICH_URL="https://immich.example.com"
export IMMICH_API_KEY="votre-clé-api"
```

Ces valeurs peuvent aussi être passées en ligne de commande avec `--url` et `--api-key`,
qui prennent le dessus sur les variables d'environnement.

### Récupérer une clé API Immich

Dans l'interface web Immich : **Account Settings > API Keys**, puis créer une nouvelle clé
et la copier (elle n'est affichée qu'une seule fois).

## Utilisation

### Rechercher des assets

Recherche simple sur une plage de dates, parmi les assets non présents dans un album :

```bash
python3 immich_photos.py search --after 2024-01-01 --before 2024-01-31 --not-in-album
```

Recherche restreinte à un album précis :

```bash
python3 immich_photos.py search --after 2024-01-01 --before 2024-01-31 --album "Vacances 2023"
```

Au moins un filtre (`--after`, `--before`, `--not-in-album` ou `--album`) est obligatoire,
afin d'éviter de récupérer toute la photothèque par erreur.

### Ajouter des assets à un album

Ajout avec création automatique de l'album cible s'il n'existe pas encore :

```bash
python3 immich_photos.py add-to-album \
  --after 2024-01-01 --before 2024-01-31 --not-in-album \
  --target-album "Vacances 2024" --create
```

Par défaut, une confirmation interactive est demandée avant l'ajout. Pour l'éviter
(scripts, automatisation) :

```bash
python3 immich_photos.py add-to-album \
  --after 2024-01-01 --before 2024-01-31 --not-in-album \
  --target-album "Vacances 2024" --create --yes
```

Simulation sans rien modifier (`--dry-run`) :

```bash
python3 immich_photos.py add-to-album \
  --after 2024-01-01 --before 2024-01-31 --not-in-album \
  --target-album "Vacances 2024" --create --dry-run
```

## Options de filtrage communes

- `--after DATE` : date/heure de début (`YYYY-MM-DD` ou ISO 8601 complet)
- `--before DATE` : date/heure de fin
- `--not-in-album` : ne garder que les assets n'appartenant à aucun album
- `--album NOM` : restreindre la recherche aux assets de cet album
- `--type IMAGE|VIDEO` : filtrer par type d'asset

`--not-in-album` et `--album` sont mutuellement exclusifs.
