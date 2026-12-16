# Journeys

## checkout
Criterion: 1 — the buyer pays a cart
Data: a seeded cart with two items
Steps:
1. open /cart
2. click Pay
Expected: the confirmation page shows the order number

## cart
Criterion: 2 — the cart lists its items
Data: a seeded cart with two items
Steps:
1. open /cart
Expected: two rows, one per item

## export-csv
Criterion: 3 — the nightly job writes a CSV
Data: seeded orders
Steps:
1. run the job
Expected: a CSV file with one line per order
