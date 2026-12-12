# Exercice 3 : Data Warehouse (constellation sur un modèle en flocon)

Crée les tables du Data Warehouse PostgreSQL, les fonctions de chargement mensuel et insère les données de référence.

- `creation.sql` : tables, contraintes, index et fonctions de chargement
- `insertion.sql` : codes du dictionnaire de données de la TLC, 265 zones de `taxi_zone_lookup.csv`, calendrier 2020-2030

## Lancement

`docker compose up -d` à la racine du repo lance PostgreSQL (`localhost:5432`, base `nyc_taxi_dw`, `postgres` / `postgres`). Au premier démarrage (volume vide), les deux scripts sont exécutés automatiquement.

Si la base existe déjà, les scripts ne sont **pas** relancés automatiquement. Pour appliquer une nouvelle version du schéma, il faut les relancer à la main (ils suppriment et recréent toutes les tables, données de courses comprises) :

```
docker exec -i postgres psql -U postgres -d nyc_taxi_dw -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/creation.sql
docker exec -i postgres psql -U postgres -d nyc_taxi_dw -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/insertion.sql
```

Attention : ne pas utiliser `docker compose down -v` pour repartir de zéro, cela supprime aussi le volume de RustFS (le Data Lake).

## Schéma

```
                 dim_vendor    dim_rate_code    dim_payment_type
                       \             |             /
                        \            |            /
  dim_date ─────────── fact_trip (1 ligne = 1 course) ─────── etl_load
       \                   |    \                          (1 ligne = 1 chargement)
        \                  |     dim_location (prise en charge ET dépose)
         \                 |          |
          \                |     dim_borough      ← branche « flocon »
           \               |
            agg_trip_daily (1 ligne = jour x zone de départ x paiement x tarif x vendeur)
            partage les mêmes dimensions que fact_trip
```

| Table | Rôle | Lignes |
|---|---|---|
| `fact_trip` | faits détaillés, une ligne par course | ~3,5 M par mois |
| `agg_trip_daily` | faits agrégés par jour, lus par le dashboard | ~100 k par mois (estimation) |
| `dim_vendor`, `dim_rate_code`, `dim_payment_type` | libellés des codes de la TLC | 4, 7, 7 |
| `dim_location` → `dim_borough` | zones de taxi et leur arrondissement | 265, 8 |
| `dim_date` | calendrier (clé `YYYYMMDD`) | 4018 |
| `etl_load` | suivi des chargements mensuels (table technique) | 1 par exécution |

## Choix de modélisation

**Une ligne par course (grain de `fact_trip`).** C'est le grain des fichiers bruts : toutes les agrégations restent possibles ensuite.

**Flocon, uniquement sur les zones.** Une zone (265) appartient à un arrondissement (Manhattan, Brooklyn, Queens, Bronx, Staten Island, plus EWR = aéroport de Newark, Unknown, N/A). Mettre le nom de l'arrondissement dans `dim_location` le répéterait des dizaines de fois : on le sépare dans `dim_borough` (forme normalisée). Les autres dimensions n'ont pas de hiérarchie et restent à plat, comme dans une étoile : les requêtes du dashboard font 1 ou 2 jointures.

**Constellation : une deuxième table de faits, `agg_trip_daily`.** Avec au moins deux ans de données (~85 M de courses), chaque graphique du dashboard referait un `COUNT` / `SUM` sur des dizaines de millions de lignes, et Streamlit relance tout son script à chaque clic. `agg_trip_daily` contient les mêmes faits déjà agrégés par jour (~30 fois moins de lignes) et partage les dimensions de `fact_trip`. Elle ne contient que des **mesures additives** (comptes et sommes) : on peut la ré-agréger à n'importe quel niveau (mois, arrondissement, ...) avec `SUM()`, et les moyennes se calculent au moment de la requête (`SUM(tip_amount_sum) / SUM(trip_count)`). La zone de dépose n'y est pas (265 x 265 combinaisons) : les analyses origine-destination utilisent `fact_trip`.

**Annulations dans l'agrégat.** Dans les données brutes, une course remboursée ou contestée apparaît deux fois : la course, puis une ligne de montants négatifs qui l'annule (en mars 2024, 88 % des lignes à `total_amount` négatif ont cette « jumelle » positive, voir le README de l'exo 2). `fact_trip` garde les deux lignes, comme la source. Dans `agg_trip_daily` :
- les sommes de montants portent sur toutes les lignes : elles donnent le chiffre d'affaires **net** (une course et son annulation s'annulent) ;
- `trip_count` et les mesures de course (passagers, distance, durée) ne portent que sur les lignes à `total_amount >= 0` : une course remboursée n'est pas comptée deux fois ;
- `reversal_count` donne le nombre de lignes d'annulation.

**Petites dimensions de codes (vendeur, paiement, tarif).** La table de faits ne stocke qu'un entier, la dimension donne son libellé. Les libellés sont ainsi définis une seule fois, dans la base, et visibles par n'importe quel outil branché dessus (Streamlit, requête SQL, Tableau / Power BI). La clé étrangère garantit aussi que seuls les codes du dictionnaire de la TLC sont acceptés.

**Clés naturelles.** Les clés des dimensions sont les codes de la TLC (`VendorID`, `PULocationID`, ...) et la date au format `YYYYMMDD`. Le job Spark de l'exo 2 écrit les codes tels quels, sans recherche de clé de substitution.

**Membres « inconnu ».** Le tarif 99, le paiement 5 et les zones 264 / 265 existent dans les dimensions : un code manquant est ramené à « inconnu » par l'exo 2 au lieu de faire échouer l'insertion, et les clés étrangères restent `NOT NULL`.

**Dénormalisations assumées.** Un entrepôt de données n'est jamais mis à jour ligne par ligne : on charge ou on supprime un mois entier. Une valeur dérivée ne peut donc pas devenir incohérente avec sa source, et la lecture est bien plus fréquente que l'écriture. On stocke une valeur calculable seulement si elle est calculée à un seul endroit et que le gain en lecture est réel :

| Valeur calculable stockée | Justification |
|---|---|
| `dim_date` (année, mois, jour de la semaine, week-end, ...) | calculée une fois dans `insertion.sql`, filtres et libellés directs pour le dashboard |
| `fact_trip.pickup_date_id` | clé de jointure vers `dim_date`, utilisée aussi pour supprimer un mois |
| `agg_trip_daily` | ~30 fois moins de lignes à lire, recalculée par une seule fonction après chaque chargement |

Non stockés car le gain est nul : la durée de la course (`dropoff_datetime - pickup_datetime`, calculée à la volée) et un indicateur « aéroport » (déjà donné par `service_zone IN ('Airports', 'EWR')`). `total_amount` n'est pas une valeur dérivée : il vient du taximètre et ne correspond pas toujours à la somme des autres montants.

**Index.**
- Index BRIN sur `fact_trip.pickup_date_id` : les courses sont ajoutées mois après mois, donc dans l'ordre des dates. Un BRIN fait quelques Ko (un B-tree des centaines de Mo) et suffit pour les filtres par période et la suppression d'un mois.
- B-tree sur les zones de prise en charge et de dépose (filtres « courses depuis / vers cette zone »).
- Pas d'index sur le vendeur, le paiement et le tarif : avec 4 à 7 valeurs, un filtre garde une grosse part de la table et PostgreSQL la parcourt de toute façon. Ces index ne feraient que ralentir le chargement.

**Suivi des chargements (`etl_load`).** Chaque exécution du chargement mensuel ajoute une ligne : fichier source, mois, statut (`running`, `success`, `failed`), lignes lues / chargées / rejetées, heures de début et de fin. Chaque course garde le `load_id` du chargement qui l'a insérée (lignage). C'est une pratique courante (table d'audit / « batch control ») : elle sert à la supervision (exo 6) et donne les chiffres de qualité des données pour le rapport.

## Chargement d'un mois (utilisé par l'exo 2)

Le chargement est **idempotent** : relancer un mois le remplace, sans doublons.

```sql
INSERT INTO etl_load (source_path, year, month)
VALUES ('s3a://nyc-raw/yellow/year=2024/month=03/', 2024, 3)
RETURNING load_id;                                     -- 1. ouverture du chargement
SELECT delete_month(2024, 3);                          -- 2. supprime le mois de fact_trip et agg_trip_daily
-- 3. ajout des courses nettoyées du mois dans fact_trip (Spark, avec le load_id)
SELECT refresh_agg_month(2024, 3);                     -- 4. recalcule agg_trip_daily pour ce mois
UPDATE etl_load SET status = 'success', rows_read = ..., rows_loaded = ...,
       rows_rejected = ..., finished_at = CURRENT_TIMESTAMP
WHERE load_id = ...;                                   -- 5. clôture
```

- `delete_month` et `refresh_agg_month` calculent les bornes du mois (`AAAAMM01` à `AAAAMM31`) : elles marchent pour n'importe quel mois.
- Condition : l'exo 2 rejette les courses dont la prise en charge n'est pas dans le mois du fichier. Sinon `delete_month` ne les retrouverait pas lors d'un rechargement.
- Spark écrit avec ses propres connexions, donc les étapes 2 et 3 ne sont pas dans une même transaction. Si le job plante au milieu, le mois est partiellement chargé, mais le relancer le remet en état (il commence par supprimer le mois).

## Tests réalisés

Sur une base de test PostgreSQL 17 temporaire :
- les deux scripts passent sans erreur, y compris relancés sur une base déjà remplie ;
- dimensions : 4 vendeurs, 7 tarifs, 7 types de paiement, 8 arrondissements, 265 zones, 4018 dates ;
- chargement de mars 2024 deux fois de suite : pas de doublons, les courses d'avril ne sont pas touchées ;
- les totaux de `agg_trip_daily` (nombre de courses, montant total) sont égaux à ceux de `fact_trip` ;
- annulations : deux courses de 50 $ et leurs deux annulations donnent 2 courses, 2 annulations, 0 $ de chiffre d'affaires net et une distance non doublée ;
- erreurs attendues : mois 13 refusé, `load_id` inexistant refusé (clé étrangère), statut inconnu refusé.

## État

- Fait : `creation.sql` (flocon + table agrégée avec gestion des annulations + suivi des chargements + fonctions de chargement), `insertion.sql`, service PostgreSQL dans `docker-compose.yml`
- À faire : reprendre les choix de modélisation dans le rapport (`docs/`)
