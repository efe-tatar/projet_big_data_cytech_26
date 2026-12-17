# Exercice 5 : prédiction du prix d'une course

Prédit le prix d'une course de taxi jaune au moment où le client monte dans le taxi, à partir du parquet propre de l'exo 2 (branche 1, bucket `nyc-clean`). L'objectif du sujet est un RMSE inférieur à 10 : le modèle LightGBM obtient **6,60** sur avril 2024, un mois qu'il n'a jamais vu.

L'installation, les commandes et l'organisation du code sont dans `exo5_ml_prediction_service/README.md`.

## Ce qui a été fait

```
nyc-clean (février, mars, avril 2024)
   │  contrôle des entrées, cible, filtres
   ├──► février et mars : entraînement (5 752 437 courses)
   └──► avril : test (2 986 090 courses)
           │
           ├──► results/<essai>.json : RMSE, MAE, R²
           └──► models/<essai>.joblib → predict.py et page Streamlit
```

- Entraînement et prédiction en scripts Python (`train.py`, `predict.py`), dans un projet uv.
- 69 tests unitaires `pytest`, dont le contrôle des données en entrée à l'entraînement et à la prédiction. Code vérifié avec `flake8`, docstrings NumpyDoc.
- Front-end Streamlit (option du sujet).

## Choix

**Cas d'usage : le client monte dans le taxi et veut savoir combien il va payer.** Le modèle ne reçoit que ce qui est connu à ce moment-là : zones de départ et d'arrivée, date et heure, nombre de passagers, vendeur et code tarifaire. La vraie distance, la vraie durée, le type de paiement et les composantes du prix ne sont connus qu'à l'arrivée : les utiliser donnerait un meilleur score, mais un modèle inutilisable.

**Cible : le prix payé hors pourboire (`total_amount - tip_amount`).** Le pourboire est choisi par le client, pas par le taximètre. En plus, il n'est pas enregistré en espèces (15 % des courses) : il y vaut 0 dans 99,99 % des cas. En carte, sa médiane est de 20 % du prix, mais il va de 7 % à 25 % selon les clients. Le garder ajoute une erreur que le modèle ne peut pas corriger. Avec le pourboire, l'objectif serait tout de même atteint :

| RMSE (entraîné sur février, mesuré sur mars) | Sans pourboire | Avec pourboire |
|---|---|---|
| Régression linéaire | 8,90 | 10,37 |
| LightGBM | 6,49 | 7,78 |

**Métrique : le RMSE, celui du sujet.** Il est en dollars et pénalise les grosses erreurs. On donne aussi la MAE (erreur moyenne en dollars), plus proche de ce que voit un client, et le R².

**Découpage dans le temps, pas au hasard.** Le modèle est entraîné sur février et mars et testé sur avril : en usage réel, il prédit toujours des courses futures. Les réglages ont été choisis en entraînant sur février et en mesurant sur mars. Avril n'a servi qu'une fois, pour le résultat final.

**Filtres.** L'exo 2 garde les courses atypiques, c'est à l'exo 5 de choisir ses données d'entraînement. On garde les prix entre 0 et 500 $ (ce qui retire les annulations), les distances et durées non nulles, et les paiements en carte et en espèces. Les courses Flex Fare sont exclues : leur prix est fixé par l'application avant de monter.

## Modèles testés

- **Prix moyen** : prédit toujours la même valeur. Sert de plancher.
- **Régression linéaire** sur la distance et la durée habituelles entre les deux zones, apprises sur les mois d'entraînement.
- **LightGBM** : arbres de décision entraînés l'un après l'autre, chacun corrigeant l'erreur des précédents. Il accepte les 265 zones comme de vraies catégories, alors que son équivalent dans scikit-learn s'arrête à 255.

## Résultats sur avril 2024

| Modèle | RMSE | MAE | R² |
|---|---|---|---|
| Prix moyen | 19,74 | 12,64 | 0,00 |
| Régression linéaire | 8,79 | 4,24 | 0,80 |
| LightGBM, code tarifaire enregistré | 5,83 | 2,83 | 0,91 |
| **LightGBM, code tarifaire déduit des zones** | **6,60** | 3,01 | 0,89 |

**Pourquoi deux résultats pour LightGBM.** Le code tarifaire des données est celui de la fin de la course (dictionnaire de la TLC). Le forfait JFK se devine avec les zones, mais le code 4 (Nassau ou Westchester) s'affiche seulement quand le taxi sort de la ville, et le code 5 est un prix négocié avec le chauffeur. Le premier résultat suppose que le client connaît ce code, le second non. Le second correspond donc au cas d'usage, même si son RMSE est plus élevé.

**Pour une course normale, l'erreur est faible.** Avec le code déduit des zones, la moitié des courses sont prédites à moins de 1,89 $ du vrai prix et 90 % à moins de 5,81 $, pour un prix médian de 18,20 $. Le RMSE est plus haut parce que quelques courses très mal prédites pèsent lourd : les 1 % les plus mal prédites font 69 % de l'erreur quadratique.

![Prix prédit et prix réel sur avril 2024](figures/exo5_prix_predit_reel.png)

*LightGBM, code tarifaire déduit des zones. Le cadre contient 99,7 % des courses ; les cases de moins de 5 courses ne sont pas affichées.*

## Où le modèle se trompe

| Groupe de courses (avril) | Courses | Régression linéaire | LightGBM, code déduit |
|---|---|---|---|
| Vers ou depuis un aéroport | 317 509 | 18,07 | 13,76 |
| Autres courses | 2 668 581 | 6,89 | 5,11 |
| Plus de 20 miles | 30 915 | 49,86 | 37,48 |

**Les courses hors de New York.** Avec le code enregistré, les courses en code 4 font 0,2 % des courses et 30 % de l'erreur quadratique (RMSE de 67). En mars, 89 % d'entre elles arrivent en zone 265, « hors de New York » : la destination précise n'est pas dans les données, donc aucun modèle ne peut savoir si la course est courte ou longue.

**Les forfaits JFK sur des courses qui n'en sont pas.** Les traits verticaux vers 75-88 $ sur la figure sont surtout des courses facturées au forfait JFK alors que leur distance médiane est de 0,29 mile et que 94 % ne passent pas par JFK (1 641 courses avec un prix prédit sous 30 $). C'est probablement un mauvais tarif saisi par le chauffeur.

## Problèmes rencontrés

**Fuite de données par la distance habituelle.** La distance habituelle d'un couple de zones est la médiane de ses courses d'entraînement. Si un couple n'a été vu qu'une fois, cette médiane est la vraie distance de la course : le modèle apprend à s'y fier, puis se trompe à la prédiction. Sans nombre minimum de courses, le RMSE de LightGBM passe de 5,89 à 6,08 sur mars. Le pipeline demande donc au moins 20 courses par couple, et se replie sinon sur la zone de départ.

**Un modèle trop détaillé apprend les cas rares.** Avec 600 arbres et des feuilles de 50 courses, le RMSE est de 5,89 sur mars. Avec 300 arbres et des feuilles d'au moins 500 courses, il descend à 5,72, avec deux fois moins d'arbres.

**Donner au modèle un code qu'il n'a pas appris.** Entraîner avec le code enregistré, puis prédire avec le code déduit des zones, fait monter le RMSE à 7,40 sur mars (6,64 en réentraînant avec le code déduit). L'entraînement et la prédiction doivent recevoir les mêmes informations : l'option `--usual-rate-code` applique la même règle aux deux.

## Page Streamlit

On choisit les zones, la date, l'heure et le nombre de passagers, et le prix estimé s'affiche. Pour JFK vers Midtown un mercredi à 8 h 30, le modèle donne 82,98 $.

![Page Streamlit](figures/exo5_streamlit.png)

## Limites

- Un seul mois de test, au printemps : le RMSE peut changer sur une autre saison ou après un changement de tarif.
- Le trafic du jour, la météo et l'itinéraire choisi ne sont pas dans les données.
- Le modèle apprend les tarifs de 2024 : il faut le réentraîner si la TLC change ses prix.
