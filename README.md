# 🐔 Cocotte — le poulailler dans Home Assistant

> *« Combien me coûte vraiment un œuf ? »* — toute personne ayant un jour acheté du grillage.

Cocotte suit votre basse-cour sans que vous ayez à tenir un tableur en cachette :

- 🥚 **la ponte** : œufs du jour, de la semaine, du mois et de la saison, avec le taux de ponte par poule. Les **ramassages groupés** sont acceptés (oui, même ceux faits tous les trois jours) ;
- 🌾 **le grain** : ce qu'il reste dans le sac et la date du prochain achat. Cocotte **apprend la vraie consommation** à chaque sac ouvert, car vos poules picorent dehors et mangent moins que ce que dit le paquet… ou plus, en hiver ;
- 💶 **les dépenses** (grain, soins, équipement, autres) et le **coût de revient d'un œuf** : le grain mangé, plus le vermifuge et le grillage étalés sur un an, divisés par les œufs pondus. Un chiffre à montrer à quiconque trouve que « des poules, c'est pas rentable » ;
- 🪱 **les soins** : vermifuge, antiparasitaire, et rappel quand c'est l'heure ;
- 📒 **la vie de la basse-cour** : arrivées, départs, mues, et la vieille poule qui ne pond plus mais qui commande tout le monde.

Tout repose sur un **journal rejoué** : supprimez ou annulez une saisie, même ancienne, et tout est recalculé. Personne n'a jamais été jugé pour avoir tapé 80 œufs au lieu de 8.

## Installation
1. **HACS** : ⋮ > Dépôts personnalisés > `https://github.com/MurphyJeff/ha-HACS-cocotte`, catégorie *Intégration*. Installez **Cocotte**, puis redémarrez HA.
2. Paramètres > Appareils et services > Ajouter > **Cocotte**. Un assistant en 3 étapes vous demande :
   1. 🐔 **la basse-cour** : nombre de poules, et parmi elles les pondeuses (sans compter les retraitées ni celles en mue) ;
   2. 🌾 **le grain** : poids et prix d'un sac, et une ration de départ (90 g par poule et par jour si elles sortent) ;
   3. 🥚 **le point de départ** : la date d'ouverture du sac en cours, si vous la connaissez.

## Services
| Service | Pour |
|---|---|
| `cocotte.oeufs` | un ramassage : `nombre`. Le premier ramassage sert de point de départ : ses œufs comptent dans le total, mais pas dans la moyenne |
| `cocotte.nouveau_sac` | un sac vient d'être ouvert : `kg` et `prix` (facultatifs, valeurs de la config par défaut) |
| `cocotte.depense` | `categorie` (grain/soins/equipement/autre), `montant`, `libelle` |
| `cocotte.soin` | `type` (vermifuge/antiparasitaire/vaccin/autre), `produit`, `prix` |
| `cocotte.basse_cour` | changement de `poules` ou de `pondeuses`, avec une `note` (« mue de Germaine ») |
| `cocotte.annuler`, `cocotte.supprimer`, `cocotte.journal` | corrections et consultation |

Tous les services acceptent `when` pour une saisie rétroactive (« ah oui, le grillage, c'était en août »).

## Notifications
Le blueprint `blueprints/automation/cocotte/cocotte_notifications.yaml` envoie :
- un **rappel du soir** pour ramasser les œufs, avant le coucher du soleil ; on répond avec le nombre directement dans la notification ;
- une **alerte grain bas** et un **rappel du vermifuge** ;
- une confirmation de chaque saisie, avec un bouton « Annuler ».

Événements disponibles pour vos propres automations : `cocotte_event` avec `type` = `entry_added`, `grain_low` ou `deworm_due`.

## Dashboard
Une vue prête à l'emploi : `dashboard/cocotte_view.yaml`.

## Calculs
- **Ponte** = œufs ramassés depuis le premier ramassage ÷ jours écoulés. **Taux de ponte** = ponte ÷ pondeuses.
- **Grain** : à chaque nouveau sac, la consommation observée (poids du sac précédent ÷ jours qu'il a duré) corrige l'estimation, avec un lissage de 50 %. Un intervalle de moins de 5 jours ou de plus de 180 jours est ignoré.
- **Coût par œuf** = (grain mangé au prix du dernier sac + autres dépenses × jours ÷ 365) ÷ œufs pondus. Il n'est affiché qu'au bout de 3 jours.

## Tests
```
pip install pytest-homeassistant-custom-component
pytest
```

*Aucune poule n'a été maltraitée pendant le développement. La vieille a surveillé les tests.* 🐓
