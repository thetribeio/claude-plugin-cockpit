---
name: conflits-rattrapage
description: Relit tout le Studio pour trouver de nouveaux conflits - payant, coût annoncé avant le go. Premier relevé, passe complète ou aperçu préparé (« préparer »). Cas déjà au registre - /cockpit:conflits.
disable-model-invocation: true
---

<!-- conflits-rattrapage (2026-11-27), plugin cockpit : le relevé payant, séparé de /cockpit:conflits pour que le PM ne tape rien derrière une commande. -->

# Rattrapage des conflits d'un Studio

Le relevé payant du skill conflits : mêmes scripts, mêmes garde-fous, mêmes mots devant le PM. Lis d'abord en entier le skill conflits du même plugin, `${CLAUDE_PLUGIN_ROOT}/skills/conflits/SKILL.md` (si `${CLAUDE_PLUGIN_ROOT}` n'est pas remplacé : `../conflits/SKILL.md` à partir du dossier de ce skill, « Base directory for this skill »), puis :

1. Sa partie « Où ça tourne », telle quelle. Le brief d'une session des conflits à créer dit que le PM y tapera `/cockpit:conflits-rattrapage` (ou `/cockpit:conflits-rattrapage préparer`).
2. Sans argument : sa partie « 1 et 4 · Rattrapage et relecture », le coût d'abord et le go du PM, puis la suite comme elle le dit, jusqu'aux décisions (usage 3).
3. Argument `préparer` : sa partie « Préparer l'aperçu, à la demande ».

Tout nombre de conflits dit au PM se relit dans le registre (`conflits.py compte <studio>`), jamais recopié.
