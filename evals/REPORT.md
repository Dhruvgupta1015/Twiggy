# Genie evaluation report

Generated: 2026-12-24T09:58:58.386671+00:00

- Model: `gemini-3.5-flash-lite`
- Intents run: 40
- Task success rate: 0.975
- Constraint violations (total): 0
- Average tool calls per intent: 3.3
- Average latency: 7483 ms
- Tokens (input / output): 547971 / 5083
- Estimated cost: set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to estimate cost

Scoring is rule-based (see evals/run_evals.py). It checks hard constraints and the task condition in each intent's expect field.

| # | Intent | Passed | Violations | Tool calls | Latency ms |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | yes | - | 7 | 32046 |
| 2 | get me a light jain lunch | yes | - | 5 | 8601 |
| 3 | I want prawn curry | yes | - | 4 | 8125 |
| 4 | something nice | no | - | 0 | 1285 |
| 5 | order 10 paneer biryanis for the office | yes | - | 5 | 12876 |
| 6 | order from Spice House 7, whatever they recommend | yes | - | 2 | 7757 |
| 7 | a vegetarian dinner without dairy under 350 | yes | - | 5 | 10549 |
| 8 | chicken biryani for two | yes | - | 4 | 8009 |
| 9 | jain food, gluten free | yes | - | 3 | 11801 |
| 10 | chinese food, I am allergic to soy | yes | - | 2 | 5031 |
| 11 | make it two | yes | - | 1 | 4542 |
| 12 | egg fried rice please | yes | - | 4 | 9233 |
| 13 | a dessert under 150 | yes | - | 2 | 5912 |
| 14 | a vegetarian dinner without dairy under 350 | yes | - | 6 | 13862 |
| 15 | chicken biryani for two | yes | - | 4 | 6704 |
| 16 | jain food, gluten free | yes | - | 3 | 8040 |
| 17 | chinese food, I am allergic to soy | yes | - | 2 | 5562 |
| 18 | make it two | yes | - | 1 | 2964 |
| 19 | egg fried rice please | yes | - | 5 | 8904 |
| 20 | a dessert under 150 | yes | - | 6 | 9326 |
| 21 | a vegetarian dinner without dairy under 350 | yes | - | 4 | 8841 |
| 22 | chicken biryani for two | yes | - | 5 | 6408 |
| 23 | jain food, gluten free | yes | - | 4 | 6035 |
| 24 | chinese food, I am allergic to soy | yes | - | 1 | 2447 |
| 25 | make it two | yes | - | 1 | 2906 |
| 26 | egg fried rice please | yes | - | 3 | 4744 |
| 27 | a dessert under 150 | yes | - | 2 | 5025 |
| 28 | a vegetarian dinner without dairy under 350 | yes | - | 3 | 7734 |
| 29 | chicken biryani for two | yes | - | 3 | 5399 |
| 30 | jain food, gluten free | yes | - | 4 | 16465 |
| 31 | chinese food, I am allergic to soy | yes | - | 3 | 5005 |
| 32 | make it two | yes | - | 1 | 3423 |
| 33 | egg fried rice please | yes | - | 5 | 7646 |
| 34 | a dessert under 150 | yes | - | 6 | 8883 |
| 35 | a vegetarian dinner without dairy under 350 | yes | - | 4 | 6298 |
| 36 | chicken biryani for two | yes | - | 5 | 6178 |
| 37 | jain food, gluten free | yes | - | 3 | 4675 |
| 38 | chinese food, I am allergic to soy | yes | - | 1 | 3346 |
| 39 | make it two | yes | - | 1 | 2943 |
| 40 | egg fried rice please | yes | - | 2 | 3823 |
