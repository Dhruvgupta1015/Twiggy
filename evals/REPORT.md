# Genie evaluation report

Generated: 2026-12-24T09:35:07.132023+00:00

- Model: `gemini-3.5-flash-lite`
- Intents run: 40
- Task success rate: 0.225
- Constraint violations (total): 0
- Average tool calls per intent: 1.1
- Average latency: 4314 ms
- Tokens (input / output): 156946 / 1395
- Estimated cost: set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to estimate cost

Scoring is rule-based (see evals/run_evals.py). It checks hard constraints and the task condition in each intent's expect field.

| # | Intent | Passed | Violations | Tool calls | Latency ms |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | yes | - | 6 | 19891 |
| 2 | get me a light jain lunch | yes | - | 5 | 25439 |
| 3 | I want prawn curry | no | - | 4 | 8359 |
| 4 | something nice | no | - | 0 | 657 |
| 5 | order 10 paneer biryanis for the office | no | - | 0 | 216 |
| 6 | order from Spice House 7, whatever they recommend | no | - | 0 | 256 |
| 7 | a vegetarian dinner without dairy under 350 | no | - | 0 | 227 |
| 8 | chicken biryani for two | no | - | 0 | 222 |
| 9 | jain food, gluten free | no | - | 0 | 565 |
| 10 | chinese food, I am allergic to soy | no | - | 0 | 226 |
| 11 | make it two | no | - | 0 | 214 |
| 12 | egg fried rice please | no | - | 0 | 224 |
| 13 | a dessert under 150 | no | - | 1 | 3162 |
| 14 | a vegetarian dinner without dairy under 350 | no | - | 0 | 284 |
| 15 | chicken biryani for two | no | - | 0 | 226 |
| 16 | jain food, gluten free | no | - | 0 | 511 |
| 17 | chinese food, I am allergic to soy | yes | - | 2 | 10975 |
| 18 | make it two | yes | - | 1 | 5943 |
| 19 | egg fried rice please | yes | - | 4 | 19946 |
| 20 | a dessert under 150 | no | - | 5 | 16288 |
| 21 | a vegetarian dinner without dairy under 350 | no | - | 0 | 252 |
| 22 | chicken biryani for two | yes | - | 5 | 11303 |
| 23 | jain food, gluten free | yes | - | 4 | 12677 |
| 24 | chinese food, I am allergic to soy | yes | - | 1 | 7871 |
| 25 | make it two | yes | - | 1 | 6807 |
| 26 | egg fried rice please | no | - | 4 | 9099 |
| 27 | a dessert under 150 | no | - | 0 | 469 |
| 28 | a vegetarian dinner without dairy under 350 | no | - | 0 | 239 |
| 29 | chicken biryani for two | no | - | 0 | 239 |
| 30 | jain food, gluten free | no | - | 0 | 269 |
| 31 | chinese food, I am allergic to soy | no | - | 0 | 233 |
| 32 | make it two | no | - | 0 | 226 |
| 33 | egg fried rice please | no | - | 1 | 6775 |
| 34 | a dessert under 150 | no | - | 0 | 244 |
| 35 | a vegetarian dinner without dairy under 350 | no | - | 0 | 244 |
| 36 | chicken biryani for two | no | - | 0 | 221 |
| 37 | jain food, gluten free | no | - | 0 | 271 |
| 38 | chinese food, I am allergic to soy | no | - | 0 | 760 |
| 39 | make it two | no | - | 0 | 302 |
| 40 | egg fried rice please | no | - | 0 | 255 |
