# Screening evaluation fixtures

`screening_cases.json` defines 24 synthetic résumés, split evenly across PDF and DOCX. The evaluation command renders them and uses the same parser and screening workflow as the application. The facts, requirement labels, and source excerpts in the fixture provide the expected results for deterministic grading.

Each annotated qualification has a category, an evidence excerpt, and accepted literal values. A line such as `Excel: 1 year` can support both a skill and an experience entry. The qualification score counts these as separate facts and requires a match on the category, excerpt, and an accepted value for each.

`jev_holdout.json` contains synthetic examples for human review. Supply at least 30 distinct contexts, with at least ten human passes and ten human fails on each dimension. Use only `requirements`, `evidence`, and `questions` inside `state`. Assign `relevance` and `usefulness` scores from 1 to 5 independently and place them in `labels`. A score of 4 or 5 passes. Establish the labels before running Jev, adjudicate disagreements, and reserve these examples for validation. Use a fresh holdout after changing the rubric.

All live evaluation requests use `OPENROUTER_EVAL_KEY`. Configure its spending limit in OpenRouter and set `SCREENING_EVAL_BUDGET_USD` to the approved cap for Jev. Results and cost reservations are stored in the ignored `.screening-eval/` directory.
