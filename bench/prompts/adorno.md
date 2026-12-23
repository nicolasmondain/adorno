Situation 2: a teammate's pull request, at the review stage of `workflow:pr:review`.

- Workspace: your current directory, at the head commit of the pull request.
- diffBase: `{{diff_base}}` (the change is `git diff {{diff_base}}...HEAD`).
- Title: {{title}}
- Description: {{description}}
- The specialists' merged review: `{{run_dir}}/review.json`.
- {{profile}} Nothing is published, and nothing is recorded with `adorno-learn`.

{{memory}}Write `{{run_dir}}/review-final.json` and `{{run_dir}}/review-notes.md`.
