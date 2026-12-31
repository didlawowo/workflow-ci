# Changelog

All notable changes to this project are documented here.
This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
and follows the [Conventional Commits](https://www.conventionalcommits.org) spec.

## [1.33.0] - 2026-12-31

### Features

- *(quality)* Découpage optionnel de la suite Python en morceaux parallèles (#340)


## [1.32.0] - 2026-12-31

### Features

- *(python)* Fournir un patch ruff autofix aux agents (#337)


## [1.31.0] - 2026-12-30

### Bug Fixes

- *(quality)* Isoler les scans Python et la décision des tests (#361)

- *(mutation)* Contrôler Go et le front web des projets mixtes (#360)

- *(checkout)* Limiter les reprises aux interruptions réseau (#359)


### Features

- *(quality)* Allow an informative mutation campaign (#354)

- *(mutation)* Cibler les lignes modifiées sur option du dépôt (#358)


### Performance

- *(mutation)* Éviter la génération des variantes hors périmètre (#357)


## [1.30.1] - 2026-12-29

### Bug Fixes

- *(mutation)* Protéger le PostgreSQL de test des sondes de santé orphelines (#356)


## [1.30.0] - 2026-12-28

### Features

- *(mutation)* Proposer un PostgreSQL de test facultatif aux campagnes (#353)


## [1.29.2] - 2026-12-28

### Bug Fixes

- *(mutation)* N'instrumenter que les fichiers visés par chaque lot (#352)


## [1.29.1] - 2026-12-28

### Bug Fixes

- *(mutation)* Analyser le fichier de mutants par blocs pour tenir en mémoire (#350)


## [1.29.0] - 2026-12-10

### Features

- *(mutation)* Accepter les projets en Python 3.15 (#347)


## [1.28.1] - 2026-12-09

### Bug Fixes

- *(mutation)* Campagnes depth=high refusées « Missing, duplicate or extra equivalence proof » (#344)


## [1.28.0] - 2026-12-07

### Features

- *(docker-build-push)* Persistent native BuildKit for non-push CI builds (#342)


## [1.27.0] - 2026-12-06

### Features

- *(docker-build-push)* Zstd pour le cache registre et les images poussées (#341)


## [1.26.0] - 2026-11-27

### Bug Fixes

- *(concurrency)* Ne pas annuler l'évidence en cours sur un événement sans effet (#323)

- *(mutation)* Accepter un diff Go sans site mutable sur les lignes modifiées (#318)

- *(uv)* Épingler la version de uv sauf required-version du projet (#319)

- *(mutation)* Budget de durée Node issu du périmètre, cause lisible et audit npm illisible distinct d'une faille (#324)


### Features

- *(policy)* Un fork peut introduire son plan de mutation (#320)


## [1.25.2] - 2026-11-27

### Bug Fixes

- *(mutation)* Pas de cible module en profondeur high sans fonction mutable (#316)

- *(mutation)* Borne mémoire et parallélisme des mutants Go et Node (#288) (#313)

- *(quality)* Une annulation se lit comme annulée, pas comme un échec (#311) (#314)

- *(mutation)* Figer mutmut à 3.8.1, version que reproduit mutation_scope.py (#322)

- *(ci)* Élargir le délai Mutmut du self-test image-change-mutation (#321)

- *(go-quality)* Golangci-lint v2 par défaut sans configuration (#327)


### Documentation

- *(mutation)* Expliquer le découpage en lots de la campagne (#315)


## [1.25.1] - 2026-11-27

### Bug Fixes

- *(mutation)* Fonctions sans site mutable et re-run des jobs en échec (#307) (#309)

- *(mutation)* Dimensionner le timeout du shard de campagne depuis le plan (#306)


## [1.25.0] - 2026-11-22

### Bug Fixes

- *(release)* Charger l'action de release sans recloner le socle (#301)


### Features

- *(ci)* Lire les scripts du socle sans le recloner pendant les jobs (#300)


## [1.24.3] - 2026-11-21

### Bug Fixes

- *(mutation)* Forgejo, bac à sable sans cache et pagination des fichiers de PR (#294)

- *(mutation)* Plafond mémoire par mutant et nombre d'enfants borné (moteur Python) (#295)

- *(mutation)* Analyser les sources avec la version Python du projet (#297)

- *(python)* Uv épinglé partout et uv sync fidèle à la version Python demandée (#296)


## [1.24.2] - 2026-11-21

### Bug Fixes

- *(mutation)* Aligner la portée par défaut sur l'inventaire (#292)


## [1.24.1] - 2026-11-21

### Bug Fixes

- *(quality-report)* Drapeau documentation hors de main(), gate du rapport testé (#284) (#287)


## [1.24.0] - 2026-11-21

### Features

- *(forgejo)* Action de release réutilisable (version et numéro de build) (#290)


## [1.23.0] - 2026-11-18

### Features

- *(quality-evidence)* Ne pas rejouer les tests sur une PR de documentation seule (opt-in) (#285)


## [1.22.7] - 2026-11-15

### Bug Fixes

- *(mutation)* Forgejo reconnaît les scripts Python sans pyproject, comme GitHub (#282)


## [1.22.6] - 2026-11-14

### Bug Fixes

- *(release)* Add a multi-character tag prefix only once (#277)


## [1.22.5] - 2026-11-09

### Bug Fixes

- *(mutation)* Ne cibler que les fonctions où mutmut génère des mutants (#270)

- *(mutation)* Classer correctement les PR AGit Forgejo (#271)

- *(ci)* Réutiliser uv et bun préinstallés du runner (#273)


## [1.22.4] - 2026-11-09

### Bug Fixes

- *(git-cliff-bump)* Réutiliser le git-cliff préinstallé du runner (#269)


## [1.22.3] - 2026-11-08

### Bug Fixes

- *(mutation)* Pré-copier les configs pytest dans mutants/ en mode campagne (#263)


## [1.22.2] - 2026-11-08

### Bug Fixes

- *(mutation)* Ne plus borner pytest<9, exiger mutmut>=3.8.1 (#262)

- *(git-cliff-bump)* Ne plus écrire git-cliff/CHANGELOG.md dans le dépôt appelant (#264)

- *(mutation)* Rattacher une fonction imbriquée modifiée à sa fonction englobante (#265)


## [1.22.1] - 2026-11-06

### Documentation

- *(agent)* Refuser les adaptations propres à un consommateur (#255)


### Other

- *(hidden)* Rétablir l'arrêt de charge Solar à 100 % dans l'oracle (#256)


## [1.22.0] - 2026-11-06

### Features

- *(quality)* Pool léger LIGHT_RUNNER pour le verdict et la publication (#253)


## [1.21.9] - 2026-11-05

### Bug Fixes

- *(mutation)* Planifier les source_paths de type fichier (#252)


## [1.21.8] - 2026-11-04

### Bug Fixes

- *(mutation)* Accélérer la génération des preuves des survivants (#250)

- *(mutation)* Keep colocated tests out of production targets (#248)


## [1.21.7] - 2026-11-04

### Bug Fixes

- *(security)* Respect configured severity in npm audit evidence (#246)


## [1.21.6] - 2026-11-04

### Bug Fixes

- *(mutation)* Préserver les noms de paquet avec source_paths imbriqué (#245)


## [1.21.5] - 2026-11-02

### Bug Fixes

- *(mutation)* Include class methods and default source paths (#241)

- *(mutation)* Report unreadable changed source explicitly (#242)


## [1.21.4] - 2026-11-02

### Bug Fixes

- *(security)* Ne lancer aucun job d'intégrité pour les PR de forks (#238)


## [1.21.3] - 2026-11-01

### Bug Fixes

- *(mutation)* Aligner le Python de campagne sur le consommateur (#237)


## [1.21.2] - 2026-11-01

### Bug Fixes

- *(mutation)* Peler les tags annotés dans la vérification de campagne (#236)


## [1.21.1] - 2026-10-31

### Bug Fixes

- *(policy)* Reconnaître les upgrades du helper checkout-source (#235)


## [1.21.0] - 2026-10-31

### Bug Fixes

- *(go)* Aligner les contrôles sur le module consommateur (#233)


### Features

- *(policy)* Refuser les runners hébergés par GitHub (#232)

- *(mutation)* Campagnes automatiques dimensionnées et points d'entrée centraux (#230)


## [1.20.2] - 2026-10-31

### Bug Fixes

- *(hidden)* Ne plus restaurer le cache setup-go sur le volume /cache du runner (#228)


## [1.20.1] - 2026-10-29

### Bug Fixes

- *(mutation)* Vérifier le lockfile hors ligne et installer en frozen derrière Proxpi (#226)


## [1.20.0] - 2026-10-29

### Features

- *(ci)* Ajouter des contrôles Rust réutilisables (#225)


## [1.19.4] - 2026-10-28

### Bug Fixes

- *(mutation)* Account for unexecuted mutants (#223)


### Documentation

- *(release)* Require automatic github-manager adoption follow-up (#220)


## [1.19.3] - 2026-10-25

### Bug Fixes

- *(mutation)* Validate mixed-scope audited campaign survivors (#219)

- *(hidden)* Enforce Solar 99% charge cutoff and 15% reserve (#218)


## [1.19.2] - 2026-10-25

### Bug Fixes

- *(policy)* Peel annotated tags in initial trust check (#217)


## [1.19.1] - 2026-10-25

### Bug Fixes

- *(policy)* Allow constrained semantic wrapper migrations (#214)


## [1.19.0] - 2026-10-23

### Features

- *(policy)* Support repository-owned on-demand mutation requests (#212)


## [1.18.8] - 2026-10-23

### Bug Fixes

- *(ci)* Consolider le contrat de mutation et ses preuves de confiance (#208)


## [1.18.7] - 2026-10-22

### Bug Fixes

- *(hidden)* Isoler l'oracle Keryx du checkout candidat (#482) (#206)


## [1.18.6] - 2026-10-21

### Bug Fixes

- *(ci)* Aligner Python des mutations sur .python-version du projet (#204)


## [1.18.5] - 2026-10-18

### Bug Fixes

- *(quality)* Migrer l'oracle calibration indépendant vers Ioniq V2 (#201)


## [1.18.4] - 2026-10-14

### Bug Fixes

- *(security)* Read Safety's saved JSON and reject missing reports (#197)


## [1.18.3] - 2026-10-12

### Bug Fixes

- *(energy-routing)* Align SOC thresholds with 100% charge policy (#195)


## [1.18.2] - 2026-10-08

### Bug Fixes

- *(mutation)* Mirror mutmut trampoline rules in scope targets (#193)


## [1.18.0] - 2026-10-07

### Bug Fixes

- *(test)* Avoid sudo in Forgejo mutation smoke

- *(mutation)* Isolate candidate caches in runner-local scratch

- *(test)* Keep no-project Forgejo smoke independent of package proxy

- *(release)* Do not require language caches for post-bump commands


### Documentation

- *(agent)* Enforce shared package proxy architecture

- *(cache)* Replace local cache profiles with proxy-first architecture

- Align README with proxy-first dependency architecture

- Document proxy-first package and scratch storage model

- *(forgejo)* Align dependency storage with shared proxies

- *(bench)* Mark NFS uv-cache experiment as historical

- *(precommit)* Document shared local quality contract

- *(cache)* Restore out-of-cluster LAN DNS statement


### Features

- *(precommit)* Centralize local developer quality gates

- *(precommit)* Centralize local developer quality gates

- *(precommit)* Centralize local developer quality gates

- *(precommit)* Centralize local developer quality gates

- *(precommit)* Centralize local developer quality gates


### Other

- *(quality)* Remove Phoenix local dependency cache profile

- *(forgejo)* Remove public PyPI fallback


### Refactor

- *(cache)* Remove local profile and public registry fallback

- *(python)* Use runner proxy configuration without managed uv cache

- *(python)* Stop requiring runner dependency caches

- *(go)* Use GOPROXY without mandatory NFS caches

- *(node)* Rely on Verdaccio instead of runner cache profiles

- *(mutation)* Stop selecting dependency caches by runner type

- *(quality)* Stop requiring NFS uv cache

- *(mutation)* Remove NFS cache preflight from policy helpers

- *(forgejo)* Remove NFS dependency cache requirement

- *(forgejo)* Inherit package proxy without NFS cache gate

- *(node)* Remove dead lockfile cache resolver


### Tests

- *(quality)* Stop depending on runner cache profiles

- *(mutation)* Require runner proxy config instead of public fallback

- *(forgejo)* Remove proxy fallback expectation

- *(cache)* Enforce proxy-first runner contract

- *(quality)* Reject runner-specific dependency cache selection

- *(mutation)* Enforce runner-local scratch isolation

- *(mutation)* Align cache tests with local scratch

- *(go)* Align cache contract with GOPROXY architecture

- *(quality)* Align reporter with proxy-first dependency model

- *(forgejo)* Drop obsolete NFS cache contract

- *(ci)* Remove stale NFS cache expectations

- *(release)* Make post-bump independent of language caches

- *(node)* Reject removed GitHub cache contract

- *(cache)* Validate concrete ARC proxy endpoints

- *(forgejo)* Skip root boundary smoke when runner cannot elevate


## [1.17.6] - 2026-10-07

### Bug Fixes

- *(ci)* Stream checkout into TruffleHog container on remote Docker

- *(ci)* Keep mutation diagnostics out of job outputs

- *(ci)* Compress mutation diagnostics between trusted jobs

- *(python)* Make coverage parsing locale independent


### Tests

- *(secret-scan)* Consume docker cp stdin

- *(mutation)* Align contract with compressed diagnostics output


## [1.17.5] - 2026-10-07

### Bug Fixes

- *(security)* Copy checkout into TruffleHog container


### Tests

- *(security)* Cover remote Docker TruffleHog fallback


## [1.17.4] - 2026-10-07

### Bug Fixes

- *(ci)* Fall back to PyPI when Proxpi is unreachable (#181)


## [1.17.3] - 2026-10-07

### Bug Fixes

- *(quality)* Use local cache profile on Phoenix trusted jobs


### Tests

- *(quality)* Cover Phoenix local cache profile


## [1.17.2] - 2026-10-06

### Bug Fixes

- *(ci)* Make self-tests runner-safe on Phoenix

- *(ci)* Support Phoenix system runners in mutation policy

- *(ci)* Complete registry-authoritative OCI scan cleanup

- *(ci)* Complete registry-authoritative OCI scan cleanup

- *(ci)* Complete registry-authoritative OCI scan cleanup

- *(ci)* Complete registry-authoritative OCI scan cleanup


## [1.17.0] - 2026-10-05

### Bug Fixes

- *(ci)* Use absolute workflow cache helper path

- *(ci)* Preserve NFS uv cache in Forgejo smoke

- *(docker)* Detect submodule changes despite Git ignore settings


### Documentation

- Require automatic github-manager release follow-up


### Features

- *(docker)* Detect image-impacting release changes


### Tests

- *(mutation)* Verify trusted NFS helper from PR directory


## [1.16.1] - 2026-10-04

### Bug Fixes

- *(cache)* Enforce NFS-only Python and Go caches (#159)


## [1.16.0] - 2026-10-03

### Features

- *(forgejo)* Add reusable CI workflows for moto-tracker (#161)


## [1.15.11] - 2026-10-03

### Bug Fixes

- *(python)* Fail-safe uv cache when NFS flakes (#154)


## [1.15.10] - 2026-10-03

### Bug Fixes

- Consolidate trusted quality and security semantics (#155)


## [1.15.9] - 2026-10-03

### Bug Fixes

- Fall back cleanly when shared uv cache returns EIO (#153)


### CI

- Route non-Docker self-tests to LIGHT_RUNNER (#151)


## [1.15.8] - 2026-10-02

### Bug Fixes

- *(quality)* Honor project Ruff version in trusted gate

- *(quality)* Fall back when project Ruff is absent

- *(test)* Repair trusted Ruff contract assertions


### Tests

- *(quality)* Require project Ruff in trusted gate


## [1.15.7] - 2026-10-02

### Bug Fixes

- *(release)* Ne pas bumper sur les commits test/docs/ci seuls (#150)


## [1.15.6] - 2026-10-02

### CI

- *(docker-build-push)* Disable Trivy image scan by default (#149)


## [1.15.5] - 2026-10-01

### Bug Fixes

- *(trivy)* Borner le scan image avec --timeout et capter le code retour (#148)


## [1.15.4] - 2026-09-28

### Bug Fixes

- *(hidden)* Aligner energy-routing sur le multi-stockage Solar (#146)


## [1.15.3] - 2026-09-28

### Bug Fixes

- *(hidden)* Fiabiliser l'oracle energy-routing Solar (#145)


## [1.15.2] - 2026-09-27

### Bug Fixes

- *(ci)* Enforce tested releases, coverage gates and ARC runners (#144)


## [1.15.1] - 2026-09-27

### Bug Fixes

- *(trivy)* Share Java DB, retry transient EOF, and disable raw artifacts by default (#142)


## [1.15.0] - 2026-09-27

### Features

- *(hidden)* Add Jet Racer control/safety oracle (#108)


## [1.14.9] - 2026-09-27

### Bug Fixes

- *(release)* Fall back to writable uv cache for post-bump commands (#135)


## [1.14.8] - 2026-09-27

### Bug Fixes

- *(hidden)* Anchor Ioniq policy and own Keryx harness centrally (#131)

- *(mutation)* Supporter les modules Go imbriqués (#136)

- *(release)* Retry transient git-cliff downloads with bounded timeouts (#133)


### Performance

- *(go)* Réduire le cache restauré sur ARC (#140)


## [1.14.7] - 2026-09-26

### Bug Fixes

- *(mutation)* Ne cross-checker le total de diagnostics que sur les runs complets (#127)

- *(mutation)* Corriger la collecte mutmut --all (#130)


## [1.14.6] - 2026-09-26

### Bug Fixes

- *(docker)* Rebase native BuildKit auto mode onto 1.14.5 (#128)


## [1.14.5] - 2026-09-26

### Other

- *(hidden)* Protect hidden enrollment in policy integrity (#122)


## [1.14.4] - 2026-09-26

### Bug Fixes

- *(hidden)* Fail closed on skipped required checks (#121)


## [1.14.3] - 2026-09-26

### Bug Fixes

- *(mutation)* Exclure les fichiers non-production du périmètre verify (#126)


## [1.14.2] - 2026-09-26

### Bug Fixes

- Bootstrap mutation scope for new Python repositories (#124)


## [1.14.1] - 2026-09-26

### Bug Fixes

- *(trusted)* Support annotated tags in policy integrity (#116)


## [1.14.0] - 2026-09-26

### Features

- *(hidden)* Add Keryx conversation runtime oracle (#107)


## [1.13.0] - 2026-09-26

### Features

- *(hidden)* Add Solar energy-routing oracle (#109)


## [1.12.2] - 2026-09-26

### Bug Fixes

- *(hidden)* Support annotated release tags (#114)


## [1.12.1] - 2026-09-26

### Bug Fixes

- *(hidden)* Materialize protected base separately (#113)


## [1.12.0] - 2026-09-26

### Features

- *(trusted)* Add central hidden evaluator framework (#103)


## [1.11.0] - 2026-09-25

### Features

- *(trusted)* Add base-anchored policy integrity gate (#112)


## [1.10.2] - 2026-09-25

### Bug Fixes

- *(mutation)* Stabilize 1.10.x Node and private fetch runtime (#111)


## [1.10.1] - 2026-09-25

### Performance

- *(mutation)* Separate medium and high execution depth (#105)


## [1.11.1] - 2026-09-25

### Bug Fixes

- *(docker)* Reuse preinstalled binfmt handlers (#110)


## [1.11.0] - 2026-09-25

### Features

- *(mutation)* Add trusted Stryker gate for Node/TS (#106)


## [1.10.2] - 2026-09-25

### Bug Fixes

- *(trusted)* Separate blocking gate from evidence reporting (#104)


## [1.10.1] - 2026-09-25

### Bug Fixes

- *(quality-report)* Fallback to writable uv cache on ARC (#99)


## [1.9.1] - 2026-09-24

### Bug Fixes

- *(ci)* Execute BuildKit retry failure guard (#97)


## [1.8.3] - 2026-09-24

### Bug Fixes

- *(ci)* Survive exhausted Actions artifact storage (#94)

- *(release)* Publier automatiquement workflow-ci depuis main (#95)


## [1.8.2] - 2026-09-23

### Bug Fixes

- *(ci)* Make SARIF publication non-blocking (#85)

- *(trusted)* Support non-src Python layouts and complete PR history (#88)

- *(mutation)* Avoid read-only uv cache on ARC runners (#86)

- *(mutation)* Exécuter le runner trusted depuis le worktree PR (#84)

- *(mutation)* Auto-run on production source changes (#89)

- *(mutation)* Accept exported stats after ephemeral mutmut execution (#90)

- *(python)* Harden uv cache and Bandit trusted gate (#91)

- *(mutation)* Import configparser in scoped validator (#93)


### Performance

- *(docker)* Disable CodeQL by default and reuse native BuildKit (#87)

- Reuse preinstalled CI tools on ARC runners (#92)


## [1.8.1] - 2026-09-22

### Bug Fixes

- *(ci)* Centralize mutation ownership, safe checkout and Go quality compatibility (#78)

- *(ci)* Utiliser le runner self-hosted existant pour les mutations (#81)

- *(ci)* Corriger les faux PASS mutation et fiabiliser TruffleHog (#79, #80) (#82)

- *(docker)* Bloquer les échecs SARIF et les faux compteurs zéro (#83)


## [1.8.0] - 2026-09-22

### Features

- *(ci)* V1.8.0 SonarQube quality gate (#74)


## [1.7.1] - 2026-09-21

### Bug Fixes

- *(release)* Ne jamais versionner le checkout .workflow-ci

- *(quality)* Isolate trusted evidence and pin mutable actions (#65)

- *(python)* Support uv dependency-groups in shared test actions (#67)

- *(quality)* Publish the first PR quality report (#68)

- *(ci)* Cancel stale quality and mutation runs (#70)


## [1.7.0] - 2026-09-21

### Bug Fixes

- *(release)* Ne plus committer le checkout .workflow-ci

- Restore reusable quality evidence workflow (#50)

- *(ci)* Harden mutation and quality gates (#51)

- *(ci)* Lock mutation config to protected base (#57)

- *(quality)* Run Python evidence helpers through uv

- *(python)* Use uv interpreter for test evidence

- *(ci)* Fiabiliser le runner mutation sur ARC et les PR empilées (#61)

- *(ci)* Finish issue 55 portability contracts (#62)

- *(ci)* Keep deletion-only changes in mutation scope (#63)

- *(ci)* Close remaining workflow-ci audit issues (#64)


### Features

- Add trusted PR quality evidence reporting (#49)


## [1.6.0] - 2026-09-11

### Features

- *(release)* Entrée runs-on pour choisir le runner du job de release (#46)


## [1.5.0] - 2026-09-08

### Bug Fixes

- *(docker-build-push)* Registry-plain-http + native-multiarch — registry.insecure=true sur l'export image (#38)

- *(docker-build-push)* Limiter registry.insecure=true au chemin native-multiarch (#41)

- *(release)* Sérialiser les releases et repartir de la pointe de branche (#42)

- *(ci)* Utiliser les chemins effectifs des caches Trivy et Python (#43)


### Features

- *(docker-build-push)* Opt-in registry-plain-http — push in-cluster direct sur le Service (oci-storage#99) (#36)


### Performance

- *(go-ci)* Réparer le cache Go (chemin go.sum) + cacher le binaire golangci-lint (#39)


## [1.4.0] - 2026-08-27

### Bug Fixes

- *(cliff)* Tag_pattern tolérant v? — corrige le premier release (#25)

- *(docker-build-push)* Nom d'artifact unique par image (évite le 409) (#26)

- *(docker-build-push)* Rendre le login Docker Hub non-fatal (#33)


### CI

- *(llm-pr-review)* Clarifier l'alias modèle + bump github-script v7->v9 (#23)

- *(templates)* Supprimer le doublon push/PR et documenter le dispatch CD (#31)


### Documentation

- *(guidelines)* Preview/CD — éviter le pod stale (tag mutable) (#30)


### Features

- *(templates)* Trigger 'labeled' pour les builds preview label-gated (#27)

- *(docker-build)* Option native-multiarch via BuildKit remote (sans QEMU) (#29)

- *(release)* Ajouter un hook post-bump avant le commit de release (#34)


### Performance

- *(docker-build)* Cache buildx registry oci-storage + cache DB Trivy (#28)


## [1.3.2] - 2026-05-31

### Bug Fixes

- *(release)* Escape "true" in output description (YAML parse error) (#10)

- *(release-example)* Guard dry-run boolean cast for push events (#11)

- *(git-cliff-bump)* Escape "true"/"false" in description (YAML parse error) (#12)

- *(go-quality)* Build golangci-lint from source & guard gosec install (#22)


### Documentation

- *(guidelines)* OCI_* secrets, chart push, public repo hygiene (#8)

- *(guidelines)* Add 'Dérogations légitimes' section (#9)

- *(guidelines)* Mandatory dockerhub-* inputs on every docker-build-push (#15)

- Caller release.yml needs actions:write for trigger-cd-workflow (#16)

- *(guidelines)* Require id-token:write on jobs that sign images (#17)

- *(guidelines)* Mandate image-tag without v prefix (fixes ImagePullBackOff) (#18)

- Fix image-tag in section B example (use version, not tag_name) (#19)

- *(migration)* Généralise les guidelines à tous les repos workflow-ci (#20)

- *(migration)* Clarifications + bootstrap repo neuf + conventional commits (#21)


### Features

- *(release)* Auto-trigger CD orchestrator after tag push (#13)

- *(docker-build-push)* Authenticate Docker Hub for base image pulls (#14)


## [1.3.1] - 2026-05-14

### Bug Fixes

- *(docker-build-push)* Flat mirror path for oci-storage (#7)


## [1.3.0] - 2026-05-14

### Bug Fixes

- *(docker-build-push)* Switch to oci-storage binfmt mirror + add migration guidelines (#6)


## [1.2.0] - 2026-05-14

### Bug Fixes

- *(docker-build-push)* Authenticate Docker Hub before setup-qemu-action (#5)


### Features

- *(release)* Add reusable git-cliff release workflow (#4)


## [1.1.0] - 2026-05-14

### Features

- *(python)* Align with dc-finance pattern, drop actions/cache (#3)


### Other

- A/B/C uv cache strategies on ARC runners (#2)

- Target arc-runner-workflow-ci (not GH-hosted)


## [1.0.0] - 2026-05-14

### Bug Fixes

- *(llm-pr-review)* Use rawfile for prompt to fix bash escaping

- *(llm-pr-review)* Sanitize diff and fix user prompt interpolation

- *(llm-pr-review)* Write payload to file and use curl -d @file

- *(llm-pr-review)* Replace json_schema with json_object for llama.cpp compat

- *(llm-pr-review)* Add /no_think for Qwen3 thinking models

- *(llm-pr-review)* Increase default timeout to 600s for large diffs

- *(llm-pr-review)* Move /no_think to start of user prompt, increase max_tokens to 16k

- *(llm-pr-review)* Fix YAML syntax error in user prompt block

- *(llm-pr-review)* Remove /no_think hack, reset max_tokens to 4000

- *(run-python-tests)* Corriger syntax error quand test-command est vide

- *(python)* Skip actions/cache quand UV_CACHE_DIR pré-défini (#1)


### Features

- Add new workflow ci

- *(llm-pr-review)* Improve review quality with confidence filtering



