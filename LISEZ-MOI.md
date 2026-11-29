# Mise en ligne (une seule fois, ~20 min)

1. Crée un compte gratuit sur github.com.
2. Clique "+" > New repository. Nom : `fantasy-nba`. Mets-le en **Public**. Crée-le.
3. Sur la page du dépôt : "uploading an existing file" et glisse-dépose TOUT le contenu du dossier décompressé
   (dont le dossier caché `.github`, si besoin active l'affichage des fichiers cachés). Clique "Commit changes".
4. Ouvre `config.json` sur GitHub (icône crayon) : remplace `league_id` par le numéro dans l'URL de ta ligue ESPN
   (leagueId=XXXXX), et `team_id` par le numéro de ton équipe (teamId=X). Commit.
5. Si ta ligue est privée : sur ESPN (Chrome, connecté), F12 > Application > Cookies > espn.com,
   copie les valeurs de `espn_s2` et `SWID`.
   Sur GitHub : Settings > Secrets and variables > Actions > New repository secret.
   Crée `ESPN_S2` et `SWID` avec ces valeurs (SWID avec les accolades).
6. Settings > Pages > Source "Deploy from a branch", branche `main`, dossier `/docs`. Save.
7. Onglet Actions > "update" > Run workflow. Après ~1 min, ton site est à
   https://TON-PSEUDO.github.io/fantasy-nba/ et se met à jour tout seul toutes les 30 min.

Les curseurs du site (tes priorités par catégorie) s'ajustent à la volée et sont mémorisés dans ton navigateur.
Attention : un site GitHub Pages gratuit est public (les cookies ESPN, eux, restent secrets).
