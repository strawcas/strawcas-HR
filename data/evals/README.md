# Screening evaluation fixtures

`screening_cases.json` defines 24 synthetic résumés, split evenly across PDF and DOCX. The evaluation command renders them and uses the same parser and screening workflow as the application. The facts, requirement labels, and source excerpts in the fixture provide the expected results for deterministic grading.

Each annotated qualification has a category, an evidence excerpt, and accepted literal values. A line such as `Excel: 1 year` can support both a skill and an experience entry. The qualification score counts these as separate facts and requires a match on the category, excerpt, and an accepted value for each.

`jev_holdout.json` contains synthetic examples for human review. Before evaluating Jev, fill each `labels` entry with independently assigned `relevance` and `usefulness` scores from 1 to 5. Keep the human labels out of the API request. The corresponding anchors for both dimensions are in the Decisions client. A score of 4 or 5 passes. Establish the human labels before running Jev, adjudicate disagreements, and reserve these examples for validation.

The paid judge is available only through the evaluation command, with the configured evaluation key and an explicitly approved USD cap. Results and cost reservations are stored in the ignored `.screening-eval/` directory.
