# Classement local des offres

SeekSpider calcule le score et les preuves de visa, de droit au travail, d’expérience et d’habilitation localement. Codex extrait les exigences de la description publique. Antigravity (Gemini 4 Neon Medium) prend le relais quand Codex échoue. SeekSpider vérifie chaque extrait dans l’annonce avant de l’enregistrer. Le CV et les mots-clés restent sur la machine. Les CLI utilisent leurs connexions existantes.

Depuis WSL, avec Codex et Antigravity connectés et `bwrap` installé, démarrez le processus hôte avant la première analyse. Utilisez le répertoire du rapport comme répertoire partagé. Le dossier par défaut est `data/`.

```bash
python3 analysis_worker.py --check codex
python3 analysis_worker.py --check antigravity
python3 analysis_worker.py --data-dir data
```

Sous Windows, le processus peut être lancé par une tâche à l’ouverture de session qui exécute `wsl.exe -d Ubuntu --exec /usr/bin/python3 <chemin-WSL>/analysis_worker.py`. Docker et le processus WSL échangent dans `data/.analysis-worker`. Les identifiants des CLI sont utilisés sur l’hôte WSL.

La recherche parcourt 48 intitulés Cloud, sécurité cloud, infrastructure, support et IA sur toute l'Australie, à raison d'une première page par intitulé. Les résultats SEEK peuvent contenir des postes voisins ; le tableau de bord conserve les familles ciblées et écarte les titres hors cible, les rôles senior explicites et les offres dont la description demande clairement au moins cinq ans d'expérience. Un rôle peut encore être mal classé si son intitulé est inhabituel. L'exclusion par expérience n'est possible qu'après récupération de la description ; les durées présentées comme souhaitables ou optionnelles ne sont pas exclues automatiquement. Les données brutes de SEEK restent conservées. Indeed AU reprend aussi les huit intitulés de sécurité cloud et DevSecOps.

Le score est sur 100 : technologies reconnues dans l'annonce et repérées dans le CV (65), famille de poste (20), expérience demandée (10) et localisation (5). Les compétences combinent la part des technologies reconnues de l'offre présentes dans le CV (60 % des points de compétences) et le nombre de correspondances, jusqu'à cinq (40 %). Les minimums de 0 à 3 ans donnent 10 points, ceux au-dessus de 3 ans donnent 3 points et l'absence de minimum clair donne 4 points. Sydney et Melbourne valent 5 points, le reste de l'Australie 3. Le score reste indicatif : les mentions reconnues ne prouvent ni un niveau de maîtrise ni le caractère obligatoire d'une compétence. Le visa et les habilitations restent à vérifier à partir des extraits et de l'annonce d'origine.

Le tableau de bord utilise le CV texte UTF-8 indiqué avec `--profile`. Le dossier de résultats peut contenir des données personnelles et doit rester privé.

Pour ouvrir l'interface locale et permettre le démarrage et la reprise de l'analyse, exécuter sur l'hôte :

```bash
python3 local_server.py --jobs /chemin/vers/resultats/offres.jsonl \
  --report /chemin/vers/resultats/analyse.md --profile /chemin/prive/cv.txt
```

Ouvrir `http://localhost:8765`. Le serveur écoute uniquement sur la machine ; l'interface affiche les rubriques professionnelles du profil configuré. Le fichier du CV et les coordonnées restent hors de l'API. Les boutons démarrent ou arrêtent le conteneur local et la reprise conserve les analyses enregistrées. Quand le barème ou le CV change, les anciennes notes sont masquées. La reprise recalcule les scores depuis les descriptions déjà enregistrées, ou depuis SEEK s'il manque la description. Le score et les extraits restent disponibles si les deux agents sont indisponibles. Les échecs sont réessayés à la reprise ; une annonce expirée peut rester à réessayer. Aucune offre n'est exclue sur la date du projet.

Le bouton « Chercher de nouvelles offres » lance les 48 recherches nationales dans le conteneur local. Une fois la collecte terminée, les nouvelles annonces sont ajoutées par identifiant SEEK et les anciennes restent disponibles. Une collecte incomplète laisse l'export précédent en place. La collecte lance ensuite l'analyse automatiquement pour les seuls identifiants ajoutés, après un premier tri des titres. « Démarrer ou reprendre » permet de traiter des offres restées en attente. « Actualiser » relit l'état local. Collecte et analyse s'exécutent l'une après l'autre. Le tableau de bord affiche les pages lues, le nombre et un aperçu des nouvelles annonces repérées et une estimation du temps restant après quatre pages. Le suivi ignore les identifiants SEEK déjà présents dans l'export ainsi que les doublons entre les pages. Le score reste associé à l'offre enregistrée. Les agents analysent les nouvelles offres et reprennent les notes indisponibles. L’option `--refresh-ai` régénère explicitement les anciennes notes. Le nombre d'annonces ajoutées est calculé à la fin.

Les fiches affichent le fournisseur utilisé et les extraits vérifiés. Dans « Mots-clés personnalisés », ajoutez jusqu’à 24 termes ou expressions. Ils filtrent les offres d’après les titres et les descriptions disponibles. Le score CV et les requêtes de collecte suivent les critères existants.

Les mentions de visa, de droit au travail et de citoyenneté sont séparées des habilitations de sécurité (Baseline, NV1, NV2, TSPV, AGSVA). Chaque mention affichée comporte un extrait littéral. Une mention ne prouve pas l'éligibilité, et une formulation inhabituelle peut échapper à la détection : lire l'annonce d'origine. Les éventuels propos de l'IA sur le visa ou les habilitations sont écartés des champs de preuve.

