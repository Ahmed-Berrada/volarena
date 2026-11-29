# VolArena + FIXBench : revue du plan et décisions

> **Mise à jour du 29 nov. 2026, soir.** Le calendrier de ce document est abandonné. Le
> direct a démarré le 29 nov. 2026 à 16:26 UTC (genesis, tag `protocol-v1.0`). Les décisions
> d'architecture qui font foi sont dans [DECISIONS.md](DECISIONS.md), issues d'une revue
> par une swarm d'agents : pitch, données, infra, TSFM, méthodo, code, décision. Ce document
> reste la trace de la première revue.


29 nov. 2026 · revue du plan du 28 nov. 2026 · Ahmed BERRADA

Ce document challenge le plan, puis fixe ce qui a été décidé. Il répond aussi aux non-dits
du plan, avec un choix par défaut pour chacun. Tout est à contester. Les décisions déjà
appliquées dans le code sont marquées ✅.

---

## 0. Verdict

**Le plan est bon sur le fond.** La posture « je vérifie au lieu de croire » est un vrai
fil rouge et un bon pitch. Le séquencement (VolArena tourne seul pendant qu'on construit
FIXBench) est la bonne idée centrale.

En l'état, **il ne tient pas sur quatre points** qui auraient coûté cher plus tard :

1. **La question de VolArena est déjà en partie traitée.** arXiv 2607.05291 (juillet 2026)
   compare 9 TSFM en zéro-shot à 8 modèles économétriques, sur 50 actifs, en backtest. Il
   faut se repositionner sur ce que ce papier ne fait pas : le direct et l'écart
   backtest → direct.
2. **Le mécanisme de preuve ne prouve rien tel qu'il est écrit.** La date d'un commit Git
   est fixée par le client (`GIT_COMMITTER_DATE`). Hacher des prévisions qu'on publie
   ensuite en clair n'ajoute rien.
3. **L'horizon 1 h est incompatible avec un cron quotidien.** Il faut une émission chaque
   heure, avec une règle d'information identique en backtest et en direct.
4. **La puissance statistique ne suffit pas.** En 8 semaines de direct, l'horizon 1 semaine
   donne 8 observations : aucun test n'est possible. L'horizon 1 jour en donne 56 :
   seules de grosses différences seront détectables.

Pour FIXBench, deux problèmes de fond :

- **Les cibles sont mal identifiées.** Ton Order_Book (Java) contient déjà un acceptor
  QuickFIX/J (`fix-gateway`) et un rulebook avec des identifiants de règles (CT-xxx,
  OT-xxx…). C'est exactement la spécification et les oracles dont FIXBench a besoin.
- **Un LLM sur CPU à 5 tokens/s ne peut pas générer les messages un par un** face à un
  fuzzer qui exécute des milliers de cas par seconde. Il doit écrire des *générateurs*.

Le reste relève de l'ajustement. Le détail suit.

---

## 1. Revue de littérature (tâche S1, faite le 29 nov.)

Recherche menée le 29 nov. 2026. Je n'ai lu que les résumés et les extraits ; la lecture
complète reste à faire (S1, voir § 8).

| Référence | Existe ? | Ce que ça change |
|---|---|---|
| arXiv 2607.05291, *Forecasting Realized Volatility with TSFMs: A Comparison with Econometric Benchmarks* (code : github.com/Alessiobrini/tsfm-rv) | Oui | 9 TSFM zéro-shot contre 8 modèles économétriques, 50 actifs (VOLARE), horizons 1, 5 et 22 jours, avec une variante « real-time rescaling ». TTM est le plus régulier. TimesFM 2.5 et Sundial égalent Log-HAR au jour. **La question H1 « en backtest, sur actions et au jour » est traitée.** |
| arXiv 2611.12141, *Do TSFMs Forecast Index-Futures Returns? A Preregistered Evaluation* | Oui | Pré-enregistré, futures d'indices, cible surtout les rendements. Section volatilité : Moirai 2.0 sur données 5 minutes passe sur un échantillon et s'effondre sur le hold-out NQ. **Ça valide H3** (le backtest flatte) et fournit un modèle de pré-enregistrement. |
| arXiv 2510.13654, Meyer et al., *(Un)known Information Leakage Challenges* | Oui | Deux fuites : recouvrement direct train/test et recouvrement temporel de séries corrélées. **C'est la justification théorique de VolArena.** |
| arXiv 2505.11163, Goel et al. (TimesFM, volatilité) | Oui | Le fine-tuning incrémental est nécessaire pour concurrencer HAR. **Soutient H2.** |
| arXiv 2410.11773 (TimesFM pour la VaR) | URL vue | Pas ouvert. |
| Zenodo, mars 2026 : 12 hypothèses pré-enregistrées, spécification verrouillée par hash, 1 496 actifs | Oui | Le plus proche de notre « ledger ». Il verrouille la *spécification*, pas des *prévisions en direct*. À citer et à positionner. |
| Classement **en direct** de prévisions de volatilité | **Introuvable** | Le risque « un classement existe déjà » ne se déclenche pas. |
| arXiv 2508.01750, ChatFuMe | Oui | **Le LLM écrit un programme qui génère les séquences de messages**, au lieu des messages eux-mêmes, et obtient des résultats comparables pour beaucoup moins de tokens. **Valide la refonte de FIXBench (§ 4).** |
| arXiv 2507.00378, iPanda | Oui | Conformité à partir de la spécification, taux de réussite × 4,7 à 10,8 face au LLM seul. Soutient H3 de FIXBench. |
| LLM-Boofuzz (MDPI *Electronics*, nov. 2025) | Oui | Le LLM écrit et répare des scripts Boofuzz. Base de comparaison pertinente. |
| SemFuzz (mars 2026), oracles sémantiques de protocole | Oui | Proche de nos oracles d'invariants. À citer. |
| LLM4Fin (ISSTA 2024) | De mémoire, non revérifié | Tests d'acceptation de logiciels boursiers à partir de règles métier. Le plus proche de FIXBench côté finance. **À lire en priorité.** |
| Travaux FIX ou moteur de matching + LLM | **Aucun trouvé** | La nouveauté de FIXBench tient. |

### Repositionnement de VolArena ✅

Ne plus vendre la comparaison « TSFM contre HAR », elle existe. Vendre :

> **« Live or leaked? »** Le premier test prospectif en direct des TSFM pour la volatilité,
> avec une mesure de combien le backtest flatte chaque modèle, sur un horizon intraday
> (crypto, 1 h) qu'aucun papier existant ne couvre.

Les actions sortent du périmètre (§ 2, B6). 2607.05291 les couvre déjà en backtest, et il
n'existe pas d'historique intraday gratuit pour SPY.

---

## 2. VolArena : problèmes et corrections

### Bloquants

**B1. La preuve d'horodatage.** Le plan dit : « hachées (SHA-256) et poussées… L'horodatage
du commit sert de preuve. » Deux failles :

- la date de commit est déclarative (`git commit --date`, `GIT_COMMITTER_DATE`) ;
- publier le hash *et* les prévisions en clair dans le même commit n'apporte rien.

✅ **Correction** ([PROTOCOL.md § 5](PROTOCOL.md#5-ledger-and-proof-of-timing-volarenaledger)) :

- prévisions en clair dans des fichiers JSONL canoniques ;
- un **ledger chaîné** : chaque entrée contient le hash du lot et celui de l'entrée
  précédente, donc toute réécriture est détectée (`volarena verify`) ;
- la date est établie par trois sources indépendantes : la date de commit, vérifiée par
  `volarena verify-timing` en CI ; l'**heure de push enregistrée par GitHub**, côté serveur
  et lisible par l'API activity ; et un ancrage **OpenTimestamps** quotidien de la tête du
  ledger, prévu en S4 ;
- le schéma commit–reveal est réservé aux **soumissions externes**, le seul cas où cacher
  une prévision a un sens.

**B2. 1 h contre cron quotidien.** ✅ Le job tourne à :20 et :45 chaque heure. La règle
d'information est figée : une prévision pour la fenêtre S voit les heures terminées avant
S − 1 h. L'émission est permise dans [S − 1 h, S − 5 min), ce qui donne deux chances par
fenêtre. Un cron GitHub en retard de 25 minutes passe encore. **La même règle s'applique en
backtest** (`live.information_set`) : c'est ce qui rend H3 mesurable.

**B3. Puissance statistique.** Fenêtres attendues par actif au 14 févr. 2027, si le direct
démarre début décembre :

| Horizon | Fenêtres | Ce qu'on peut conclure |
|---|---|---|
| 1 h | ~1 850 | Tests confirmatoires possibles |
| 1 j | ~77 (×3 actifs) | Détecte un écart d'environ 0,32 écart-type du différentiel de pertes, pas moins |
| 1 sem | ~11 | **Descriptif uniquement** |

✅ **Correction**, en deux parties :

- **démarrer le direct maintenant avec les baselines**, sans attendre le 19 déc. (§ 5) ;
- ajouter un **échantillon « post-release »** : les fenêtres situées après la date de
  publication de chaque TSFM. Le modèle n'a pas pu être pré-entraîné dessus, donc c'est un
  échantillon propre, comme le direct, mais avec 12 à 14 mois de données au lieu de 2.
  C'est le gros gain de puissance de H3.

**B4. H3 est confondu avec le changement de régime.** L'écart backtest → direct d'un TSFM
mêle la fuite de données au fait que la période de direct ne ressemble pas au backtest.
✅ **Correction** : H3 devient une **différence de différences**,
(TSFM_propre − TSFM_BT) − (HAR_propre − HAR_BT). HAR ne peut rien avoir mémorisé : c'est le
groupe témoin. Voir [PREREGISTRATION.md § 4](PREREGISTRATION.md#4-hypotheses-and-tests).

### Importants

**B5. La saisonnalité intrajournalière.** Sans elle, HAR est une baseline artificiellement
faible à 1 h, et un TSFM qui la capte via son contexte « gagne » pour une mauvaise raison.
✅ `log-har-s` est ajouté (indicatrices d'heure). **Mesuré sur BTC en 2025, à 1 h : QLIKE
0,456 contre 0,509 pour Log-HAR.** C'est le benchmark de H2 à 1 h.

**B6. Les actions.** Yahoo ne fournit le 1 minute que sur environ 30 jours. Aucun historique
intraday gratuit n'existe pour SPY sur 2020–2026, et 2607.05291 couvre déjà les actions au
jour. ✅ **Hors périmètre en v1.**

**B7. Trades Binance + Coinbase dans TimescaleDB.** C'est inutile pour une RV sur 5 minutes :
les bougies 1 minute suffisent. Ton `Market_data_pipeline` ne s'applique d'ailleurs pas ici :
il lit CoinGecko en bougies 5 minutes, interrogées toutes les 20 minutes, plus Yahoo. Ni
Binance ni les trades. ✅ **Sans base de données** : bougies 1 minute du dépôt public
`data.binance.vision`, statistiques horaires dérivées en CSV mensuels dans le repo, archives
brutes hors du repo. Coinbase reste une piste de robustesse pour une v2.

**B8. Géoblocage.** `api.binance.com` renvoie HTTP 451 aux IP américaines, et les runners
GitHub sont aux États-Unis. ✅ On utilise `data-api.binance.vision` (données de marché
seulement), qui répond depuis ici. **À vérifier dès le premier `workflow_dispatch`.** Le plan
de repli (Coinbase) est documenté dans [ARCHITECTURE.md](ARCHITECTURE.md#changing-the-data-source).

**B9. Changement de format de l'archive.** Depuis le 1er janv. 2025, les horodatages de
l'archive spot Binance sont en **microsecondes**, plus en millisecondes. Un parseur naïf
place 2025 en l'an 57000. ✅ Géré et testé.

**B10. Des régimes qui ne sont pas observables.** « Liquidations en cascade » demande des
données de dérivés qu'on n'a pas. ✅ Stress = RV de la fenêtre au-dessus du 90e percentile
des 365 jours précédents. Week-end = fenêtre qui commence un samedi ou un dimanche UTC. Les
deux sont fixés avant toute donnée. Huit semaines de direct ne contiendront peut-être aucun
stress : H4 se teste donc aussi sur BT et sur post-release.

**B11. Le fine-tuning en S7 arrive en cours de direct.** ✅ Chaque modèle a son propre début
d'échantillon, et les classements ne comparent que les fenêtres communes (déjà codé). Un
modèle fine-tuné sur 2020–2025 est **in-sample** sur BT. Son évaluation ne se fait donc que
sur 2026 et le direct.

**B12. Le site en Next.js.** C'est surdimensionné pour un tableau. ✅ Une page HTML statique
est générée par le job Python lui-même : zéro build et zéro dépendance JS. Ton site
ahmedberrada.com pourra la lier ou l'intégrer.

**B13. Les sauvegardes.** **`/srv/backups` est sur le même disque que le système**
(`nvme0n1p2`). Ce n'est pas une sauvegarde : une panne de SSD emporte les deux. Il faut un
disque externe ou un stockage distant. Les résultats VolArena sont dans Git, donc à l'abri ;
c'est le reste (archives brutes, MLflow, FIXBench) qui est exposé.

**B14. Les TSFM sur GitHub Actions** (S3, à mesurer). Il faut mettre en cache le
téléchargement des poids, isoler Moirai (`uni2ts` épingle ses versions de torch) et tenir
dans le budget de 25 minutes par exécution, avec 4 modèles × 3 actifs × 3 horizons sur 4
vCPU. Si ça dépasse, on garde les TSFM à 1 h sur l'exécution :20 et le jour ou la semaine
uniquement quand ils sont dus. C'est déjà le cas : un modèle n'est appelé que pour les
fenêtres dues.

---

## 3. VolArena : réponses aux non-dits

Les choix ci-dessous sont faits par défaut. Ils sont appliqués dans le code et tu peux les
contester.

| Question non tranchée par le plan | Choix | Pourquoi |
|---|---|---|
| Unité de la prévision | **Variance** totale sur la fenêtre (somme des RV horaires) | QLIKE est défini sur la variance. Elle est additive d'un horizon à l'autre |
| Estimateur de RV à 1 h | RV 5 minutes **sous-échantillonnée** sur 5 décalages | Avec 12 rendements par heure, le bruit d'une seule grille est fort. C'est gratuit en biais |
| Alignement des fenêtres | UTC. L'heure pleine, minuit, le lundi | Univoque et reproductible |
| Délai d'information | 1 h (la donnée s'arrête à S − 1 h) | Laisse le temps au cron. Identique en backtest |
| Fenêtre avec des données manquantes | Nulle **pour tous les modèles** (< 54 bougies sur 60 dans une heure) | Comparaison appariée |
| Prévision faite sur une donnée en retard | Gardée et marquée `stale_hours` | L'écarter récompenserait les pannes |
| Benchmark des tests | `log-har-s` à 1 h, `log-har` à 1 j et 1 sem | Le meilleur économétrique. Battre un benchmark faible ne prouve rien |
| Correction des tests multiples | Holm sur les actifs, à l'intérieur de chaque hypothèse | Simple et standard |
| Publication des données | Statistiques dérivées, aucun prix | Conditions d'utilisation de Binance |
| Licence | Code MIT, prévisions et scores CC BY 4.0 | Réutilisable et citable |

---

## 4. FIXBench : problèmes et refonte

**F1. Les cibles sont déjà dans tes repos.**

- `Order_Book` (Java 21) contient `fix-gateway`, un **acceptor FIX 4.4 QuickFIX/J**. La
  « passerelle QuickFIX/J » du plan, c'est donc ta propre passerelle.
- Son `docs/rulebook/` porte des identifiants de règles cités par les tests
  (`@Rulebook("OT-003")`…). **C'est la spécification à donner au LLM** : plus précise que le
  dictionnaire FIX 4.4, et propre à ton moteur. Chaque oracle se rattache à une règle.
- `lob-engine` (C++17) est **archivé** : ordres limite GTC, annulation et modification, sans
  FIX, sans IOC, FOK ni ordres stop. Le différentiel C++ contre Java ne porte donc que sur ce
  sous-ensemble commun, après avoir vérifié que les deux appliquent la même règle de priorité
  sur une modification.

**Cibles retenues** :

- T1 : `Order_Book` engine-core, en processus ;
- T2 : `fix-gateway`, session FIX sur TCP ;
- T3 : `lob-engine`, pour libFuzzer et AFL++ et pour le différentiel.

exchange-core et liquibook ne servent qu'en bonus : chacun demande environ 10 h de prise en
main, sans spécification qui leur corresponde.

**F2. AFL++ ne vise pas la JVM.** Pour T1 et T2, il faut **Jazzer** (le libFuzzer de la JVM,
guidé par la couverture). AFL++ et libFuzzer servent sur T3.

**F3. « Budget de calcul égal » n'est pas défini.** Proposition : même machine, **4 cœurs,
1 h de temps réel par exécution**, 5 graines par méthode et par cible. On rapporte aussi les
courbes en nombre de cas de test. Dire franchement que le LLM sur CPU est désavantagé en
temps réel, c'est le cadrage honnête.

**F4. La génération message par message est condamnée.** À 5 tokens/s, un message FIX
d'environ 150 tokens prend 30 s, soit 120 messages par heure. AFL++ en exécute des millions.
✅ **Refonte de la méthode 5**, d'après ChatFuMe : le LLM écrit des **générateurs de
scénarios**, c'est-à-dire des stratégies Hypothesis à états d'environ 400 tokens, chacune
rattachée à des règles du rulebook. Ils sont exécutés des milliers de fois, et le retour des
oracles sert à réécrire les générateurs qui ne trouvent rien.

**F5. Les mutants sont biaisés.** Celui qui écrit les mutants écrit aussi les prompts. Trois
parades :

- des mutants automatiques : PIT pour Java, Mull pour C++ ;
- des mutants sémantiques écrits à la main à partir des règles, **figés et hachés avant tout
  travail sur les prompts** ;
- un split dev/test : les prompts sont mis au point sur 30 % des mutants et évalués sur les
  70 % restants.

**F6. Ta propre suite de tests est une méthode de référence.** Son score de mutation
(méthode 0) donne l'étalon : « les tests écrits par un humain qui connaît le code ».

**F7. Les transitions d'état sont incomplètes.** Il manque Rejected, Replaced (annuler et
remplacer), Expired (DAY), et le déclenchement des stops. On reprend les états du rulebook.

**F8. La session FIX** (séquences, heartbeats, rejets) ne s'applique qu'à T2.

**F9. Le périmètre** est de 60 h pour 3 cibles, 5 méthodes, 50 à 100 mutants, du RAG et une
boucle. ✅ **MVP** :

- T1 + T3 ;
- méthodes 0, 1, 2, 3 et 5, la méthode 4 (LLM sans spécification) devenant une ablation de
  la 5 ;
- 40 mutants (20 automatiques, 20 sémantiques) ;
- T2 seulement si S9 est à l'heure.

Le design complet est dans `~/Projects/fixfuzz/docs/DESIGN.md`.

---

## 5. Calendrier révisé

**Budget réel** : 14 semaines × 10–12 h ≈ 150 h. Estimation par bloc :

| Bloc | Heures |
|---|---|
| Construction de VolArena | 35 |
| TSFM et fine-tuning | 15 |
| FIXBench | 60 |
| Analyse et deux papiers | 40 |
| **Total** | **150** |

**La marge est nulle.** D'où trois règles :

1. **Écrire en continu.** Une heure par semaine sur la section méthodes du papier en cours.
   Écrire deux papiers en S11–S14 seulement, c'est irréaliste.
2. **Lancer le direct maintenant.** Le direct démarre avec les baselines dès que le repo est
   poussé. Les TSFM entrent par amendement en S3. On gagne 2 à 3 semaines de données, et la
   période de Noël (S4 et S5) cesse d'être un risque de démarrage.
3. **VolArena prime.** FIXBench se réduit au MVP du § 4 si besoin.

| Sem. | VolArena | FIXBench |
|---|---|---|
| S1 (30 nov.) | ✅ Repo, protocole, baselines, ledger, CI, site. **Mise en ligne** (pousser le repo, tester le géoblocage). Lecture des 4 papiers proches | — |
| S2 (7 déc.) | Backtest complet BT 2021–2025. LightGBM par amendement. Ancrage OpenTimestamps | ✅ Design figé (fait) |
| S3 (14 déc.) | TSFM zéro-shot : backtests BT et post-release, puis entrée en direct par amendement | — |
| S4 (21 déc.) | Vérifier la règle des 60 jours, l'archive hebdo de l'API activity, le watchdog | Harnais T1 (Java, en processus) + oracles reliés au rulebook |
| S5 (28 déc.) | Maintenance (~1 h) | Mutants figés et hachés (40). Méthodes 0 et 1 |
| S6 (4 janv.) | — | Méthode 2 (Hypothesis à états, à la main). T3 avec libFuzzer |
| S7 (11 janv.) | LoRA des 2 meilleurs TSFM sur Kaggle, entrée en direct | Jazzer sur T1, AFL++ sur T3. **Point d'arrêt : les 3 baselines tournent ?** |
| S8 (18 janv.) | — | LLM local : mesure des tokens/s, générateurs de scénarios, RAG sur le rulebook |
| S9 (25 janv.) | — | Boucle de retour des oracles. T2 (session FIX) si à l'heure |
| S10 (1er févr.) | — | Campagne à budget égal (5 graines), comparaison avec un gros modèle sur Kaggle, publication de fixfuzz |
| S11 (8 févr.) | — | Analyse et papier FIXBench (méthodes déjà écrites) |
| S12 (15 févr.) | Analyse au 14 févr. : H1–H4, MCS, différence de différences | — |
| S13 (22 févr.) | Papier VolArena, relecture croisée | Relecture |
| S14 (1er mars) | arXiv, posts, CV | arXiv |

---

## 6. Ce que le plan ne dit pas (hors technique)

1. **L'endorsement arXiv.** Pour une première soumission en q-fin ou cs.SE, arXiv demande en
   général l'aval (« endorsement ») d'un auteur déjà publié dans la catégorie. **Il faut
   trouver un endosseur dès maintenant**, par exemple un enseignant de ton école. Sans ça, la
   S14 ne part pas.
2. **Siemens.** Vérifie la clause de ton contrat sur la propriété intellectuelle et les
   projets personnels, et l'accord nécessaire pour publier. Le pitch cite « la signalisation
   du métro de New York » : vérifie que le client et le projet peuvent être nommés
   publiquement. Sinon, dis « validation de systèmes de signalisation ferroviaire CBTC ».
3. **Les workshops.** ICAIF ferme d'habitude vers août et FinNLP suit les conférences ACL.
   Aucun n'est soumettable en mars. En mars, c'est arXiv seul ; les workshops viennent après,
   avec les dates à vérifier.
4. **Noël.** S4 et S5 tombent pendant les fêtes. Le plan les compte comme des semaines
   pleines.
5. **L'appli anti-addiction (Rasikh).** Le plan dit qu'il faut choisir ; c'est à toi de
   trancher. Ma recommandation reste la pause jusqu'au 7 mars.
6. **L'entité qui facture.** Le plan le note déjà. Rien à faire avant mars.

---

## 7. Ce qui a été fait le 29 nov.

- ✅ Revue de littérature (§ 1) et repositionnement.
- ✅ Repo `volarena`, Python 3.12 et uv, 18 tests du protocole : pas d'anticipation, ledger,
  RV, fenêtres, job de bout en bout.
- ✅ Historique 2020 → 28 nov. 2026 de BTC, ETH et SOL, depuis l'archive Binance. Statistiques
  horaires dérivées dans le repo, archives brutes dans `/srv/backups/volarena/raw`.
- ✅ 8 baselines, backtest sous la règle d'information du direct.
- ✅ Ledger chaîné, `verify`, `verify-timing`, watchdog, workflows `live` et `ci`, site statique.
- ✅ PROTOCOL, PREREGISTRATION (brouillon), ARCHITECTURE.
- ✅ Design de FIXBench révisé.
- ✅ En avance sur S3 : wrapper Chronos-2 (révision épinglée), backtests BT et post-release, statistique H3.
- ⏳ **À faire de ton côté** : créer le repo GitHub public et pousser, lancer un
  `workflow_dispatch` pour tester le géoblocage, activer Pages (source : GitHub Actions),
  figer PREREGISTRATION avant la première émission.

### Premiers résultats (exploratoires, avant le direct)

Le détail est dans [results-preliminary.md](results-preliminary.md).

- **La saisonnalité décide du verdict à 1 h.** Log-HAR-S bat Log-HAR de 6 à 11 % (6–8 % en BT, 9–11 % en post-release) (p < 0,001
  partout). Face au Log-HAR non saisonnier, Chronos-2 « gagnerait » ; face au saisonnier,
  il fait jeu égal.
- **Sur l'échantillon propre** (post-release, du 1er nov. 2025 au 27 nov. 2026), Chronos-2
  en zéro-shot n'est jamais significativement différent du meilleur économétrique, ni à 1 j
  ni à 1 h.
- **En backtest (2021–2025)**, il bat Log-HAR de façon significative à 1 j sur BTC et ETH.
  La significativité disparaît sur données propres, mais la différence de différences (H3)
  reste proche de 0. C'est d'abord une question de puissance ; aucune fuite n'est démontrée
  à ce stade. Le direct tranchera.
- **Le titre du papier se dessine** : « les TSFM égalent sans battre un HAR bien spécifié ;
  deux raccourcis courants fabriquent une victoire des TSFM ».

## 8. Cette semaine (révisé)

- [ ] Bloquer 2 créneaux fixes par semaine (inchangé).
- [ ] **Pousser `volarena` en public, tester le géoblocage, activer Pages : le direct démarre.**
- [ ] Relire et figer `PREREGISTRATION.md` avant la première émission. C'est aussi le moment
      d'en contester les choix.
- [ ] Lire 2607.05291, 2611.12141, 2510.13654 et LLM4Fin en entier.
- [ ] Trouver un endosseur arXiv.
- [ ] Vérifier la clause Siemens.
- [ ] Ouvrir le compte Kaggle (vérification du téléphone).
- [ ] Prévoir une vraie sauvegarde (disque externe).
- [ ] Décider pour Rasikh.

---

## Sources

- [arXiv 2607.05291](https://arxiv.org/abs/2607.05291) et [code](https://github.com/Alessiobrini/tsfm-rv)
- [arXiv 2611.12141](https://arxiv.org/abs/2611.12141)
- [arXiv 2510.13654](https://arxiv.org/abs/2510.13654)
- [arXiv 2505.11163](https://arxiv.org/abs/2505.11163)
- [arXiv 2410.11773](https://arxiv.org/abs/2410.11773)
- [arXiv 2511.18578](https://arxiv.org/abs/2511.18578)
- [Zenodo 18894726](https://zenodo.org/records/18894726)
- [arXiv 2508.01750 (ChatFuMe)](https://arxiv.org/abs/2508.01750)
- [arXiv 2507.00378 (iPanda)](https://arxiv.org/abs/2507.00378)
- [LLM-Boofuzz, MDPI Electronics 14(23):4550](https://www.mdpi.com/2079-9292/14/23/4550)
- [SemFuzz, arXiv 2603.05989](https://arxiv.org/abs/2603.05989) (identifiant déduit du résultat de recherche, à confirmer)
