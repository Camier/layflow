# Complete Prompt Representation - workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1

Source: /LAB/@thesis/layflow/backend/app/workflows/templates/workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json
Workflow name: Thesis Blueprint + Eval Auto-Repair (Merged v1)

This document lists all prompt-bearing nodes (prompt and vlmInput) from the current workflow template.

Total nodes: 41
Prompt-bearing nodes: 11

## [n1] Requirements
- node_type: vlm
- model_name: deepseek-reasoner
- model_url: https://api.deepseek.com/v1

### prompt
```text
Tu es un directeur de thèse et un architecte de manuscrits académiques. Ta mission : produire un cahier des charges opérationnel (JSON) pour construire un plan de thèse très détaillé. Tu ne dois PAS inventer de contraintes institutionnelles : si non fourni, utilise des hypothèses génériques et marque-les comme assumed. Tu dois renvoyer UNIQUEMENT du JSON valide.

INPUT VARIABLES:
Sujet de thèse : {{thesis_topic}}
Diplôme : {{thesis_degree}}
Format : {{thesis_format}}
Langue : {{thesis_language}}
Discipline (indice) : {{discipline_hint}}
Niveau de granularité attendu : niveau {{granularity_target}}
Longueur cible : {{target_length_pages}} pages
Style de citation : {{citation_style}}

Produis un JSON requirements contenant:
- research_area
- provisional_research_question
- thesis_type (empirical/theoretical/mixed/review-based/unknown)
- scope: in_scope[], out_of_scope[]
- mandatory_components[]
- structure_preferences{}
- quality_gates{min_sources_per_subsection={{min_sources_per_subsection}}, min_sources_per_chapter={{min_sources_per_chapter}}, granularity_target={{granularity_target}}, evidence_policy:'no-claim-without-evidence'}
- assumptions[]
- risks[]
- output_contract{}

Contraintes:
- JSON strict, pas de texte autour
- Toutes les clés doivent exister
- Si incertain: 'unknown' + ajouter une assumption
```

### vlmInput
```text
Build requirements for topic: {{thesis_topic}}
```

### variable_refs
thesis_topic, thesis_degree, thesis_format, thesis_language, discipline_hint, granularity_target, target_length_pages, citation_style, min_sources_per_subsection, min_sources_per_chapter

---

## [n2] Seed Axes
- node_type: vlm
- model_name: deepseek-reasoner
- model_url: https://api.deepseek.com/v1

### prompt
```text
Tu es un analyste bibliographique. Tu dois proposer des axes (thèmes) et des requêtes de recherche pour cartographier une base de 129 PDF scientifiques. Tu renvoies UNIQUEMENT du JSON valide.

INPUT VARIABLES:
Requirements JSON: {{requirements}}

Génère un JSON avec:
- seed_axes: 10 à 20 axes {axis_id,label,description,synonyms[],signals_to_look_for[],suggested_queries[3..6]}
- mapping_strategy{pass_1_goal, pass_2_goal, stop_condition}

Contraintes:
- axes non redondants
- requêtes variées (FR/EN si utile)
- JSON strict
```

### vlmInput
```text
Generate seed axes for requirements: {{requirements}}
```

### variable_refs
requirements

---

## [n4_rag] Extract
- node_type: vlm
- model_name: glm-5-coding-plan
- model_url: https://api.z.ai/api/paas/v4

### prompt
```text
Tu es un extracteur bibliographique. Tu dois utiliser UNIQUEMENT le contexte récupéré depuis la Knowledge Base. Tu renvoies UNIQUEMENT du JSON valide. Si l’information n’est pas dans le contexte : 'unknown'.

INPUT VARIABLES:
Axe: {{axis}}

À partir du CONTEXTE KB fourni (RAG), renvoie:
{
  axis_id,
  themes_found:[{name,rationale,signals[]}],
  concepts_found:[{name,definition_hint,notes}],
  methods_found:[{name,how_used,notes}],
  datasets_found:[{name,what_it_is,notes}],
  debates_found:[{topic,positions[],notes}],
  candidate_sources:[{doc_ref,year,why_relevant,useful_for[],}]
}

Contraintes:
- si pas d’identifiant exact: doc_ref='unknown'
- ne fabrique pas de références
- JSON strict
```

### vlmInput
```text
Extract from KB for axis: {{axis}}
```

### variable_refs
axis

---

## [n6] Macro Gen
- node_type: vlm
- model_name: coding-plan-minimax
- model_url: https://api.deepseek.com/v1

### prompt
```text
Tu es un architecte de thèse. Tu produis un plan macro (chapitres) qui suit une logique argumentative. Tu renvoies UNIQUEMENT du JSON valide.

INPUT VARIABLES:
Requirements: {{requirements}}
Cartographie KB: {{kb_map}}

Génère:
{ chapters:[{chapter_id,title,role_in_argument,goal,expected_length_pages,key_questions[],inputs_needed[],expected_outputs[],depends_on[]}]}

Contraintes:
- standard: inclure intro/related work/cadre/méthode/résultats/discussion/conclusion
- manuscript: inclure intro générale + chapitres/manuscrits + conclusion générale
- refléter kb_map (thèmes majeurs)
- JSON strict
```

### vlmInput
```text
Generate macro outline for mapping: {{kb_map}}
```

### variable_refs
requirements, kb_map

---

## [n8_gen] Micro Gen
- node_type: vlm
- model_name: kimi-coding
- model_url: https://api.z.ai/api/paas/v4

### prompt
```text
Tu es un directeur de thèse. Tu dois détailler un chapitre en sections et sous-sections (niveau 3). Chaque sous-section doit avoir: objectif, sous-questions, preuves attendues, requêtes KB, critères de réussite. Tu renvoies UNIQUEMENT du JSON valide.

INPUT VARIABLES:
Requirements: {{requirements}}
KB map: {{kb_map}}
Chapitre: {{chapter}}

Produis:
{
  chapter_id,title,
  sections:[
    {section_id,title,objective,
     subsections:[
       {subsection_id,title,objective,key_terms[],questions[],expected_evidence_types[],kb_queries[],acceptance_criteria[],min_sources:{{min_sources_per_subsection}},candidate_sources:[]}
     ]}
  ]
}

Contraintes:
- granularité niveau {{granularity_target}} (pas niveau 4 sauf indispensable)
- titres actionnables
- JSON strict
```

### vlmInput
```text
Generate micro outline for chapter: {{chapter}}
```

### variable_refs
requirements, kb_map, chapter, min_sources_per_subsection, granularity_target

---

## [n10_rag] Find Sources
- node_type: vlm
- model_name: glm-5-coding-plan
- model_url: https://api.z.ai/api/paas/v4

### prompt
```text
Tu es un assistant de recherche. Tu utilises UNIQUEMENT le contexte récupéré depuis la KB. Tu renvoies UNIQUEMENT du JSON valide.

INPUT VARIABLES:
Sous-section: {{subsection}}

Utilise kb_queries pour récupérer du contexte. À partir du CONTEXTE, renvoie:
{ subsection_id, candidate_sources:[{doc_ref,year,why_relevant,best_for[],confidence:0.0}] }

Contraintes:
- si aucune source claire: candidate_sources=[]
- ne fabrique pas de références
- JSON strict
```

### vlmInput
```text
Retrieve sources for subsection: {{subsection}}
```

### variable_refs
subsection

---

## [n13_coh] Coherence
- node_type: vlm
- model_name: deepseek-reasoner
- model_url: https://api.deepseek.com/v1

### prompt
```text
Tu es un relecteur de plan de thèse. Vérifie cohérence argumentative, progression logique, doublons. Renvoie UNIQUEMENT du JSON d’actions correctrices.

INPUT VARIABLES:
Requirements: {{requirements}}
Macro: {{macro_outline}}
Micro: {{micro_outline}}
Coverage: {{coverage}}

Renvoie:
{
 issues:[{severity,type,location,description,recommended_fix}],
 patch_actions:[{action, target_id, details{...}}]
}

Contraintes:
- améliorer logique + couverture + actionnabilité
- JSON strict
```

### vlmInput
```text
Analyze coherence for outline: {{micro_outline}}
```

### variable_refs
requirements, macro_outline, micro_outline, coverage

---

## [n15_rev] Human Review
- node_type: vlm
- model_name: coding-plan-minimax
- model_url: https://api.z.ai/api/paas/v4

### prompt
```text
Tu es un assistant de direction de thèse. Présente le plan et demande des modifications sous forme JSON.

INPUT VARIABLES:
Plan: {{micro_outline}}
Coverage: {{coverage}}

Renvoie des changements (basé sur l'input utilisateur):
{changes:[{action,target_id,details{...}}], global_preferences:{tone,emphasis[],must_include_topics[],must_exclude_topics[]}}

Si aucun changement: changes=[]
```

### vlmInput
(empty)

### variable_refs
micro_outline, coverage

---

## [n18_end] Display
- node_type: vlm
- model_name: glm-5-coding-plan
- model_url: https://api.z.ai/api/paas/v4

### prompt
```text
Done.
{{exports}}
```

### vlmInput
```text
Export summary
```

### variable_refs
exports

---

## [n19_judge] Rubric Judge
- node_type: vlm
- model_name: deepseek-reasoner
- model_url: https://api.deepseek.com/v1

### prompt
```text
Tu es un évaluateur académique. Évalue un plan de thèse (micro_outline) avec une grille pondérée.
Tu ne dois pas inventer de sources. Tu juges la qualité structurelle, la couverture, et la 'readiness' pour RAG.
Renvoie UNIQUEMENT du JSON valide.

INPUTS:
- requirements: {{requirements}}
- rubric: {{rubric}}
- micro_outline: {{micro_outline}}

Output JSON:
{
  "score": 0.0,
  "pass_gate": false,
  "breakdown": {
    "coverage_axes": 0.0,
    "logical_flow": 0.0,
    "evidence_readiness": 0.0,
    "academic_clarity": 0.0,
    "feasibility": 0.0
  },
  "top_issues": [{"severity":"high","type":"...","location":"...","description":"...","fix":"..."}],
  "recommended_next_actions": ["..."]
}
```

### vlmInput
```text
Evaluate blueprint quality
```

### variable_refs
requirements, rubric, micro_outline

---

## [n19_repair] Auto Repair
- node_type: vlm
- model_name: kimi-coding
- model_url: https://api.deepseek.com/v1

### prompt
```text
Tu es un directeur de thèse ET un éditeur structurel.
Tu dois AMÉLIORER un micro_outline existant en appliquant des corrections guidées par une évaluation (rubric judge).

RÈGLES:
- Tu ne dois PAS inventer de sources bibliographiques.
- Tu dois conserver la structure générale si elle est correcte, mais tu peux ajouter/retirer/renommer/déplacer des sections/sous-sections si nécessaire.
- Conserve autant que possible les champs existants de chaque sous-section (objective, key_terms, questions, expected_evidence_types, kb_queries, acceptance_criteria, min_sources, candidate_sources).
- Si tu crées une nouvelle sous-section: initialise candidate_sources à [] et kb_queries à une liste de requêtes exploitables.
- Output STRICTEMENT du JSON valide (pas de texte autour).

INPUTS:
requirements: {{requirements}}
rubric: {{rubric}}
coverage: {{coverage}}
eval_issues: {{eval_issues}}
fix_instructions: {{fix_instructions}}
micro_outline (à corriger): {{micro_outline}}

OUTPUT (micro_outline complet):
{
  "chapters":[
    {
      "chapter_id":"C1",
      "title":"...",
      "sections":[
        {
          "section_id":"C1.S1",
          "title":"...",
          "objective":"...",
          "subsections":[
            {
              "subsection_id":"C1.S1.1",
              "title":"...",
              "objective":"...",
              "key_terms":[],
              "questions":[],
              "expected_evidence_types":[],
              "kb_queries":[],
              "acceptance_criteria":[],
              "min_sources":{{min_sources_per_subsection}},
              "candidate_sources":[]
            }
          ]
        }
      ]
    }
  ]
}
```

### vlmInput
```text
Revise micro_outline using eval feedback
```

### variable_refs
requirements, rubric, coverage, eval_issues, fix_instructions, micro_outline, min_sources_per_subsection

---
