# Journeys

## home
Criterion: 1 — the home page loads
Data: none
Steps:
1. open /
Expected: the home page

## no-data
Criterion: 2 — the page has no data line
Steps:
1. open /
Expected: the page

## late-steps
Criterion: 3 — the steps come last
Data: none
Expected: the page
Steps:
1. open /

## Bad_Id
Criterion: 4 — the id is not kebab-case
Data: none
Steps:
1. open /
Expected: the page

## no-expected
Criterion: 5 — the journey stops after its steps
Data: none
Steps:
1. open /
