# Exercice 2 : nettoyage des données et ingestion multi-branche

Lit les fichiers parquet bruts déposés par l'exo 1 dans RustFS (`nyc-raw`), les valide selon le dictionnaire de données de la TLC, puis :
- **branche 1** : écrit un parquet propre dans RustFS, pour le Machine Learning (exo 5) ;
- **branche 2** : charge les courses dans le Data Warehouse PostgreSQL (tables de l'exo 3).

Pour l'instant, seules les commandes d'exploration (`explore`) et de profilage (`profile`) existent : elles servent à choisir les règles de nettoyage.

## Prérequis

- Java 17 ou 21, sbt, Docker
- RustFS lancé et rempli par l'exo 1 (`docker compose up -d` à la racine, puis `sbt "run ingest <année> <mois>"` dans `exo1_data_retrieval/`)
- Pour travailler sans RustFS : un fichier téléchargé dans `data/raw/` par l'exo 1 (`sbt "run download 2024 3"`)

## Lancement

Depuis `exo2_data_ingestion/` :

```
sbt "run explore"                                   # schéma, nombre de lignes et extrait de nyc-raw/yellow/
sbt "run explore <chemin>"                          # idem sur un autre chemin (dossier ou fichier parquet)
sbt "run profile 2024 3"                            # profil qualité du mois 2024-03 dans RustFS
sbt "run profile 2024 3 ../data/raw/yellow_tripdata_2024-03.parquet"   # idem sur un fichier local
```

Sous Windows, lancer `sbt` depuis PowerShell ou cmd (Git Bash transmet mal les guillemets à `sbt.bat`). Le profil d'un mois prend environ 1 minute.

## Organisation du code (`src/main/scala/fr/cytech/ingestion/`)

| Fichier | Rôle |
|---|---|
| `Main.scala` | point d'entrée, lecture des arguments |
| `SparkConfig.scala` | session Spark locale configurée pour RustFS (S3) |
| `TlcDictionary.scala` | codes autorisés par le dictionnaire de la TLC (vendeurs, tarifs, paiements, zones). **Doit rester identique aux données de référence de `exo3_sql_olap/insertion.sql`**, sinon l'insertion échoue sur les clés étrangères |
| `Profiler.scala` | profil qualité d'un mois (lecture seule) |

## Le profil qualité (`profile`)

Pour un mois donné, sans rien écrire, il affiche :
- le nombre de valeurs NULL par colonne ;
- les problèmes de dates : prise en charge hors du mois du fichier, dépose avant la prise en charge, durée nulle ou supérieure à 24 h ;
- les codes absents du dictionnaire de la TLC (vendeur, tarif, paiement, zones hors 1-265, indicateur Y/N) ;
- les valeurs suspectes : 0 passager, plus de 6 passagers, distance nulle ou > 100 miles, montants négatifs, prix > 500 $ ;
- la cohérence de `total_amount` avec la somme de ses composantes ;
- pour les montants négatifs : combien sont l'annulation d'une autre ligne (même course, montant opposé) ;
- des tableaux par vendeur et par type de paiement, la répartition des codes, et les quantiles (min, 1 %, médiane, 99 %, max) des distances, durées et montants.

Les seuils (100 miles, 500 $, 24 h, 6 passagers) servent seulement à signaler des valeurs ; ce ne sont pas encore des règles de rejet.

## Résultats sur mars 2024 (3 582 628 courses)

**Les codes sont propres.** Aucun vendeur, tarif, paiement ou zone hors du dictionnaire. Seuls les vendeurs 1, 2 et 6 apparaissent.

**Les courses « Flex Fare » (paiement 0) expliquent toutes les valeurs NULL.** 426 190 courses (11,9 %) ont `payment_type = 0` ; ce sont exactement celles qui n'ont ni `passenger_count`, ni `RatecodeID`, ni `store_and_fwd_flag`, ni `congestion_surcharge`, ni `Airport_fee`. Ce n'est pas une donnée manquante au hasard, mais un autre type de course (prix fixé à la réservation). Les 460 courses du vendeur 6 sont toutes de ce type.

**Les montants négatifs sont des annulations, pas des erreurs de saisie.** 1,6 % des courses ont un montant négatif. Ils sont concentrés sur les paiements « no charge » (30 % de ces courses) et « dispute » (46 %), quasi absents en espèces (2 %) et absents en carte bancaire.

**Une annulation est une deuxième ligne, pas une deuxième course.** Sur les 44 311 lignes dont `total_amount` est négatif, 38 899 (88 %) ont une « jumelle » positive : même vendeur, mêmes heures, mêmes zones, et dans 38 391 cas exactement le montant opposé. La course est donc enregistrée une fois, puis annulée par une ligne de signe contraire. Garder les deux lignes donne le bon chiffre d'affaires net (elles s'annulent), mais compter chaque ligne comme une course compterait ces courses deux fois. 5 412 lignes négatives n'ont pas de jumelle dans le mois.

**`passenger_count = 0` vient presque uniquement du vendeur 1** (4,6 % de ses courses, contre 0,01 % pour le vendeur 2) : le chauffeur ne remplit pas le champ. 0 veut donc dire « inconnu », pas « aucun passager ».

**`total_amount` n'est pas toujours la somme de ses composantes** (30,6 % des courses). Pour le vendeur 1, c'est le cas de 91,7 % des courses, dont 75,5 % parce que le supplément congestion (2,50 $) est **déjà compris dans `extra`** et compté une deuxième fois dans `congestion_surcharge`. Le reste des écarts (vendeur 1 et 11 % des courses du vendeur 2) n'est pas encore expliqué. Conséquences : `total_amount` est la valeur de référence (elle vient du taximètre), il ne faut pas additionner `extra` et `congestion_surcharge` dans le dashboard, et les composantes ne doivent pas servir de variables pour prédire le prix (exo 5).

**Peu de problèmes de dates.** 23 courses hors du mois (19 le 29/02, 2 le 01/04, 2 le 31/12/2002), 637 déposes avant la prise en charge, 1 011 durées nulles, 20 durées de plus de 24 h.

**Distances et montants extrêmes.** 2,4 % de distances nulles, 122 courses de plus de 100 miles (maximum 176 836 miles), 30 prix au-delà de 500 $. La médiane est de 1,75 mile, 12,5 minutes et 20,52 $ au total ; 99 % des courses font moins de 19,9 miles et de 103,36 $.

## Règles de nettoyage (décidées)

**Principe : l'exo 2 rejette seulement ce qui est invalide ; l'exo 5 choisit lui-même ses données d'entraînement.**

- *Invalide* : la ligne viole le dictionnaire de la TLC, une contrainte de la base, ou la physique (dépose avant la prise en charge, course de 176 836 miles). Elle est fausse pour tout usage : l'exo 2 la retire, de la même façon pour les deux branches.
- *Atypique mais réelle* : une annulation, une course à distance nulle, un prix négocié à 600 $. Ces lignes décrivent l'activité réelle : l'entrepôt les garde. Savoir si elles aident ou gênent le modèle est une question de ML, traitée dans l'exo 5 (en Python, mesurée par la RMSE).

Le parquet de la branche 1 contient donc des données **valides**, pas des données déjà filtrées pour un modèle précis.

| Cas | Proportion (mars 2024) | Exo 2 (les deux branches) | Exo 5 (pistes) |
|---|---|---|---|
| Prise en charge hors du mois du fichier | 0,001 % | **rejet** (nécessaire au rechargement idempotent de l'exo 3) | — |
| Dépose avant la prise en charge | 0,018 % | **rejet** (contrainte `chk_trip_chronology`) | — |
| Code hors dictionnaire | 0 % | **rejet** (clés étrangères) | — |
| Durée > 24 h | 0,001 % | **rejet** (taximètre resté allumé) | — |
| Distance > 500 miles | < 0,001 % | **rejet** (impossible) | — |
| `RatecodeID` NULL (Flex Fare) | 11,9 % | remplacé par 99 (« inconnu ») | — |
| `passenger_count = 0` ou > 6 | 1,1 % | remplacé par NULL (« inconnu ») | — |
| Montants négatifs (annulations) | 1,6 % | **gardés** : le chiffre d'affaires net en tient compte ; l'agrégat de l'exo 3 ne les compte pas comme des courses | à exclure |
| Distance ou durée nulle | 2,4 % / 0,03 % | gardées | à exclure |
| Prix > 500 $, distance entre 100 et 500 miles | < 0,01 % | gardés | à tester (par ex. retirer les 0,1 % extrêmes) |
| Paiements Flex Fare, no charge, dispute (0, 3, 4) | 14,4 % | gardés | entraîner sur carte et espèces (1, 2) seulement, à tester |

## État

- Fait : lecture des données brutes depuis RustFS (`explore`), profil qualité d'un mois (`profile`), résultats sur mars 2024, règles de nettoyage
- À faire : implémenter les règles de nettoyage, branche 1 (parquet propre vers RustFS), branche 2 (chargement PostgreSQL avec la procédure de l'exo 3 : `etl_load`, `delete_month`, `refresh_agg_month`), tests unitaires
