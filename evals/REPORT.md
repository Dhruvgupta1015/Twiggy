# Genie evaluation report

Generated: 2026-12-28T11:59:06.548589+00:00

- Model: `gemini-3.5-flash-lite`
- Intents run: 40
- Task success rate: 1.0
- Constraint violations (total): 0
- Average tool calls per intent: 3.3
- Average latency: 11423 ms
- Tokens (input / output): 527187 / 5218
- Estimated cost: set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to estimate cost

Scoring is rule-based (see evals/run_evals.py). It checks hard constraints and the task condition in each intent's expect field.

| # | Intent | Passed | Violations | Tool calls | Latency ms |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | yes | - | 4 | 16466 |
| 2 | get me a light jain lunch | yes | - | 5 | 10753 |
| 3 | I want prawn curry | yes | - | 4 | 8849 |
| 4 | something nice | yes | - | 0 | 5801 |
| 5 | order 10 paneer biryanis for the office | yes | - | 4 | 14127 |
| 6 | order from Spice House 7, whatever they recommend | yes | - | 2 | 3358 |
| 7 | a vegetarian dinner without dairy under 350 | yes | - | 5 | 5761 |
| 8 | chicken biryani for two | yes | - | 4 | 10359 |
| 9 | jain food, gluten free | yes | - | 3 | 13978 |
| 10 | chinese food, I am allergic to soy | yes | - | 3 | 12762 |
| 11 | make it two | yes | - | 1 | 7448 |
| 12 | egg fried rice please | yes | - | 3 | 11656 |
| 13 | a dessert under 150 | yes | - | 4 | 14489 |
| 14 | a vegetarian dinner without dairy under 350 | yes | - | 5 | 22602 |
| 15 | chicken biryani for two | yes | - | 4 | 7832 |
| 16 | jain food, gluten free | yes | - | 4 | 10139 |
| 17 | chinese food, I am allergic to soy | yes | - | 1 | 3379 |
| 18 | make it two | yes | - | 1 | 2427 |
| 19 | egg fried rice please | yes | - | 5 | 17853 |
| 20 | a dessert under 150 | yes | - | 6 | 23518 |
| 21 | a vegetarian dinner without dairy under 350 | yes | - | 5 | 17716 |
| 22 | chicken biryani for two | yes | - | 4 | 12410 |
| 23 | jain food, gluten free | yes | - | 1 | 7565 |
| 24 | chinese food, I am allergic to soy | yes | - | 1 | 7434 |
| 25 | make it two | yes | - | 1 | 2661 |
| 26 | egg fried rice please | yes | - | 4 | 20764 |
| 27 | a dessert under 150 | yes | - | 5 | 16438 |
| 28 | a vegetarian dinner without dairy under 350 | yes | - | 3 | 9552 |
| 29 | chicken biryani for two | yes | - | 3 | 14910 |
| 30 | jain food, gluten free | yes | - | 4 | 5131 |
| 31 | chinese food, I am allergic to soy | yes | - | 3 | 16137 |
| 32 | make it two | yes | - | 1 | 1745 |
| 33 | egg fried rice please | yes | - | 5 | 21368 |
| 34 | a dessert under 150 | yes | - | 8 | 26553 |
| 35 | a vegetarian dinner without dairy under 350 | yes | - | 2 | 4329 |
| 36 | chicken biryani for two | yes | - | 4 | 12617 |
| 37 | jain food, gluten free | yes | - | 3 | 9037 |
| 38 | chinese food, I am allergic to soy | yes | - | 2 | 7243 |
| 39 | make it two | yes | - | 1 | 9154 |
| 40 | egg fried rice please | yes | - | 4 | 10618 |
