# Exercice 5 : prédiction du prix d'une course

Prédit le **prix d'une course de taxi jaune au moment de monter dans le taxi**, à partir du parquet propre de l'exo 2 (branche 1, bucket `nyc-clean`). Entraînement et inférence en scripts Python (pas de notebook), projet uv.

## Choix (décidés par le groupe)

- **Cas d'usage :** un client monte dans le taxi et veut savoir combien il va payer. Le modèle ne reçoit que ce qui est connu à ce moment-là : zone de départ, zone d'arrivée, date et heure, nombre de passagers (facultatif), code tarifaire (2 = forfait JFK, ...), vendeur.
- **Cible :** `price = total_amount - tip_amount`, le prix demandé par le taximètre avant le pourboire. Le pourboire est laissé au choix du client et n'est pas enregistré pour les paiements en espèces (toujours 0) : le garder ajouterait du bruit sans rapport avec la course.
- **Distance et durée estimées, pas mesurées.** La vraie distance n'est connue qu'à l'arrivée. `RouteStats` apprend, sur les mois d'entraînement seulement, la distance et la durée médianes de chaque couple (zone de départ, zone d'arrivée), et la durée par tranche horaire (circulation). Un couple trop rare (moins de `--min-pair-count` courses) se replie sur la zone de départ, puis sur toute la ville.
- **Jamais utilisés comme variables :** la vraie durée, le type de paiement et les composantes du prix (`fare_amount`, `extra`, `tolls_amount`, `airport_fee`, ...). Elles sont connues seulement après la course et donneraient la réponse au modèle (fuite de données).
- **Découpage dans le temps :** entraînement sur février et mars 2024, test sur avril 2024. C'est plus proche de l'usage réel qu'un découpage aléatoire : le modèle prédit des courses futures.
- **Filtres** (mêmes règles pour l'entraînement et le test, d'après le README de l'exo 2) : prix > 0 (retire les annulations), distance et durée > 0, paiements carte et espèces (`--payment-types 1 2`), prix ≤ 500 $ (`--max-price`).

## Installation

Prérequis : [uv](https://docs.astral.sh/uv/) (`winget install astral-sh.uv` sous Windows), RustFS lancé (`docker compose up -d` à la racine) avec les mois voulus dans `nyc-clean` (exo 1 `ingest`, puis exo 2 `ingest`).

Depuis `exo5_ml_prediction_service/` :

```
uv sync                       # crée .venv et installe les dépendances de uv.lock (Python 3.12 compris)
```

## Lancement

```
uv run python scripts/prepare_data.py --months 2024-02 2024-03 2024-04   # copie nyc-clean dans data/processed/exo5/
uv run python scripts/train.py --model route_linear                       # entraîne, évalue sur avril, enregistre
uv run python scripts/train.py --model lightgbm --run-name lightgbm       # même chose avec LightGBM (environ 3 min)
uv run python scripts/train.py --model lightgbm --usual-rate-code --run-name lightgbm_usual_rate   # tarif déduit des zones
uv run python scripts/compare.py                                          # tableau de tous les essais
uv run python scripts/predict.py --model models/baseline_route_linear.joblib \
    --pickup-zone 132 --dropoff-zone 236 --pickup-datetime "2024-04-10 08:30" --rate-code 2
uv run streamlit run scripts/app.py                                       # page web, sur http://localhost:8501
uv run pytest                                                             # tests unitaires
uv run flake8 src scripts tests                                           # PEP 8
```

`prepare_data.py` est facultatif : `train.py` lit RustFS lui-même si un mois n'est pas encore en cache. Le cache (`data/processed/exo5/`, ignoré par git) évite de relire RustFS à chaque essai (environ 60 Mo par mois).

Options principales de `train.py` (voir `--help`) :

| Option | Rôle | Défaut |
|---|---|---|
| `--model` | modèle du registre (`mean`, `route_linear`, `lightgbm`, ...) | obligatoire |
| `--param clé=valeur` | hyperparamètre du modèle, répétable (`--param alpha=0.1 --param max_iter=500`) | aucun |
| `--train-months`, `--test-months` | mois `AAAA-MM` | `2024-02 2024-03`, `2024-04` |
| `--sample-frac`, `--test-sample-frac` | part des courses utilisées, pour des essais rapides | 1 |
| `--payment-types`, `--max-price` | filtres | `1 2`, 500 |
| `--min-pair-count` | courses nécessaires pour se fier à un couple de zones | 20 |
| `--encoding` | `onehot`, `ordinal` ou `route` à la place de celui du modèle | celui du modèle |
| `--use-actual-distance` | utilise la vraie distance (comparaison pour le rapport uniquement) | non |
| `--usual-rate-code` | remplace le code tarifaire enregistré par celui déduit des zones (voir « Modèle LightGBM ») | non |
| `--run-name` | nom de l'essai | modèle + date |
| `--no-save-model` | n'écrit que les résultats | non |

Chaque essai écrit :
- `results/<essai>.json` (**commité**) : configuration complète (de quoi refaire l'essai), RMSE / MAE / R² sur l'entraînement et le test, et les mêmes mesures par groupe (aéroport ou non, tranche de distance, code tarifaire) pour voir où le modèle se trompe ;
- `models/<essai>.joblib` (ignoré par git) : le pipeline entraîné, avec sa configuration. `predict.py` n'a besoin de rien d'autre.

`predict.py` prédit une course (options `--pickup-zone`, `--dropoff-zone`, `--pickup-datetime`, `--passengers`, `--rate-code`, `--vendor`) ou un fichier de courses (`--input courses.parquet --output predictions.parquet`, colonnes de `config.REQUEST_COLUMNS`). Une entrée invalide (zone hors 1-265, date illisible, code inconnu) est refusée avec un message clair.

`app.py` est la page Streamlit : on choisit les zones par leur nom, la date, l'heure et le nombre de passagers, et le prix estimé s'affiche. Elle utilise les modèles de `models/` et la même fonction que `predict.py`. Le tarif est déduit des zones (forfait entre JFK et Manhattan, tarif Newark vers l'aéroport de Newark, compteur sinon) ; il reste modifiable avec un modèle entraîné sans `--usual-rate-code`. Elle ne lit pas RustFS et n'a pas besoin de PostgreSQL : les noms des zones viennent de `exo3_sql_olap/insertion.sql`.

## Organisation du code

`src/taxi_fare/` :

| Fichier | Rôle |
|---|---|
| `config.py` | chemins, accès RustFS, colonnes, codes autorisés de la TLC (les mêmes que l'exo 2), valeurs par défaut |
| `data.py` | lecture de `nyc-clean` (pyarrow, dossiers `year=`/`month=`), cache local, cible, filtres, échantillonnage |
| `validation.py` | contrôle des données en entrée : à l'entraînement (`validate_training_frame`) et à l'inférence (`validate_request_frame`) |
| `features.py` | variables de calendrier, `RouteStats`, prétraitement (`onehot`, `ordinal`, `route`) et `build_pipeline` |
| `evaluation.py` | mesures, mesures par groupe, fichiers de résultats et de modèles |
| `models/` | registre des modèles ; `baseline.py` contient les modèles de référence, `lgbm.py` le modèle LightGBM |
| `zones.py` | noms des zones (page Streamlit) et code tarifaire habituel entre deux zones (`--usual-rate-code`) |

`scripts/` : `prepare_data.py`, `train.py`, `compare.py`, `predict.py`, `app.py`. `tests/` : tests `pytest` sur des données synthétiques (pas besoin de RustFS) : contrôles des entrées à l'entraînement et à l'inférence, cible et filtres, `RouteStats` (replis, pas de fuite), entraînement et prédiction de chaque modèle du registre, scripts de bout en bout, page Streamlit (sans navigateur).

Le pipeline d'un modèle : `TimeFeatures` → `RouteStats` → prétraitement → estimateur. Il est entraîné sur les courses complètes, mais ne lit que les colonnes connues au départ pour ses variables.

## Modèle LightGBM

`models/lgbm.py` : arbres de décision entraînés l'un après l'autre (gradient boosting), chacun corrigeant l'erreur des précédents. Choix :

- **Les zones sont de vraies catégories.** L'encodage `ordinal` remplace chaque zone par un numéro, qui n'a pas de sens en soi (la zone 132 n'est pas « plus grande » que la 48). `CategoryLGBMRegressor` indique donc à LightGBM quelles colonnes sont des catégories. LightGBM accepte les 265 zones ; `HistGradientBoostingRegressor` de scikit-learn s'arrête à 255 catégories.
- **Réglages choisis sur mars, pas sur avril.** Chaque réglage a été entraîné sur février et comparé sur mars. Avril n'a servi qu'une fois, pour les résultats ci-dessous.

| Essai (entraîné sur février, mesuré sur mars) | RMSE |
|---|---|
| `route_linear` (référence) | 8,90 |
| LightGBM, 600 arbres, feuilles d'au moins 50 courses | 5,89 |
| idem, zones en simples numéros | 6,04 |
| idem, sans distance ni durée estimées | 5,88 |
| idem, `--min-pair-count 1` | 6,08 |
| **300 arbres, feuilles d'au moins 500 courses (retenu)** | **5,72** |

Ce qui aide est d'empêcher le modèle d'apprendre des cas trop rares (feuilles plus grosses). La distance et la durée estimées n'apportent rien à LightGBM, qui retrouve la même information dans les zones ; elles restent utiles aux modèles linéaires. `--min-pair-count 1` est à éviter : un couple de zones vu une seule fois donne au modèle la vraie distance de la course, une information qu'il n'aura pas à la prédiction.

**Le code tarifaire enregistré n'est pas toujours connu au départ.** D'après le dictionnaire de la TLC, c'est le code en vigueur à la fin de la course. Le forfait JFK (2) se devine avec les zones. Le code 4 (Nassau ou Westchester) s'affiche seulement quand le taxi sort de la ville, et le code 5 est un prix négocié avec le chauffeur. Avec `--usual-rate-code`, le modèle est entraîné, testé et utilisé avec le code déduit des zones. Les deux résultats sont donnés : `lightgbm` suppose que le client connaît le code, `lightgbm_usual_rate` ne suppose rien. Donner un code déduit des zones au modèle `lightgbm` est le pire cas (7,40 sur mars, contre 6,64 en réentraînant, avec les réglages de départ) : il faut utiliser `lightgbm_usual_rate` quand le code n'est pas connu.

## Ajouter un modèle

1. Créer `src/taxi_fare/models/<nom>.py` avec une classe :
   ```python
   class MyModel:
       ENCODING = "ordinal"   # "onehot" (modèles linéaires), "ordinal" (arbres) ou "route"

       @staticmethod
       def build_estimator(params):
           """NumpyDoc docstring."""
           return SomeRegressor(**params)
   ```
2. L'ajouter à `REGISTRY` dans `src/taxi_fare/models/__init__.py`. Les tests l'entraînent automatiquement (`uv run pytest`).
3. Ajouter sa bibliothèque si besoin : `uv add lightgbm` (met à jour `pyproject.toml` et `uv.lock`, à commiter).
4. Essais rapides avec `--sample-frac 0.1`, puis entraînement complet. Comparer avec `compare.py`.
5. Travailler sur une branche à part, par exemple `exo5-<nom>` (git refuse `exo5-ml-prediction/<nom>` tant que la branche `exo5-ml-prediction` existe).

Docstrings au format NumpyDoc ; pour générer un squelette : `uv run pyment -o numpydoc -w <fichier.py>`.

## Résultats (test : avril 2024, 2 986 090 courses)

Entraînement : février et mars 2024, 5 752 437 courses après filtres.

| Essai | RMSE test | MAE test | R² test |
|---|---|---|---|
| `baseline_mean` : toujours le prix moyen | 19,74 | 12,64 | 0,00 |
| `baseline_route_linear` : régression linéaire sur distance et durée estimées | 8,79 | 4,24 | 0,80 |
| idem avec la vraie distance (`--use-actual-distance`, pour comparaison) | 6,57 | 3,26 | 0,89 |
| `lightgbm` : code tarifaire enregistré | **5,83** | 2,83 | 0,91 |
| `lightgbm_usual_rate` : code tarifaire déduit des zones | **6,60** | 3,01 | 0,89 |

La référence passe déjà sous 10 de RMSE. Connaître la vraie distance lui ferait gagner environ 2,2 points : c'est le prix de la contrainte « au moment de monter dans le taxi ». LightGBM fait mieux ou aussi bien sans la connaître.

RMSE par groupe de courses, sur avril :

| Groupe | Courses | `baseline_route_linear` | `lightgbm` | `lightgbm_usual_rate` |
|---|---|---|---|---|
| Vers ou depuis un aéroport | 317 509 | 18,07 | 12,05 | 13,76 |
| Autres courses | 2 668 581 | 6,89 | 4,55 | 5,11 |
| Plus de 20 miles | 30 915 | 49,86 | 34,30 | 37,48 |

Pour `lightgbm`, les codes 4 et 5 font 0,6 % des courses et 43 % de l'erreur quadratique. Le code 4 à lui seul a un RMSE de 67 : 89 % de ces courses (sur mars) vont en zone 265, « hors de New York ». La destination précise n'est pas dans les données, donc le modèle ne peut pas savoir si la course est courte ou longue. Sur les courses au compteur (code 1, 94 % des courses), le RMSE est de 4,36.

Limites :
- Un seul mois de test, au printemps : le RMSE peut changer sur une autre saison ou après un changement de tarif.
- Les courses Flex Fare (type de paiement 0) ne sont pas prises en compte : leur prix est fixé par l'application avant de monter.

## État

- Fait : projet uv, chargement et cache de `nyc-clean`, contrôles des entrées, `RouteStats`, scripts d'entraînement, de comparaison et de prédiction, modèles de référence, LightGBM, page Streamlit, tests unitaires, flake8, partie exo 5 du rapport (`docs/exo5_prediction_prix.md`)
- En cours : un modèle par membre (choix libre)
- À faire : choisir le modèle final avec le groupe
