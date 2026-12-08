# Exercice 3 : Data Warehouse (modèle en flocon)

Crée les tables du Data Warehouse PostgreSQL et insère les données de référence.

- `creation.sql` : table de faits `fact_trip` (une ligne par course) et dimensions `dim_vendor`, `dim_rate_code`, `dim_payment_type`, `dim_location` → `dim_borough`, `dim_date`
- `insertion.sql` : codes du dictionnaire de données de la TLC, 265 zones de `taxi_zone_lookup.csv`, calendrier 2020-2030

## Lancement

Sur une base PostgreSQL, dans cet ordre :

```
psql -U <user> -d <base> -f creation.sql
psql -U <user> -d <base> -f insertion.sql
```

`creation.sql` supprime et recrée les tables : les deux scripts peuvent être relancés.

## État

- Fait : `creation.sql`, `insertion.sql` (testés sur PostgreSQL 17)
- À faire : service PostgreSQL dans `docker-compose.yml`
