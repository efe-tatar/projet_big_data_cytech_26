# Exercice 3 : Data Warehouse (modèle en flocon)

Crée les tables du Data Warehouse PostgreSQL et insère les données de référence.

- `creation.sql` : table de faits `fact_trip` (une ligne par course) et dimensions `dim_vendor`, `dim_rate_code`, `dim_payment_type`, `dim_location` → `dim_borough`, `dim_date`
- `insertion.sql` : codes du dictionnaire de données de la TLC, 265 zones de `taxi_zone_lookup.csv`, calendrier 2020-2030

## Lancement

`docker compose up -d` à la racine du repo lance PostgreSQL (`localhost:5432`, base `nyc_taxi_dw`, `postgres` / `postgres`). Au premier démarrage, les deux scripts sont exécutés automatiquement.

Pour les relancer à la main (ils suppriment et recréent les tables) :

```
docker exec -i postgres psql -U postgres -d nyc_taxi_dw -f /docker-entrypoint-initdb.d/creation.sql
docker exec -i postgres psql -U postgres -d nyc_taxi_dw -f /docker-entrypoint-initdb.d/insertion.sql
```

## État

- Fait : `creation.sql`, `insertion.sql`, service PostgreSQL dans `docker-compose.yml`
- À faire : justification du modèle dans le rapport
