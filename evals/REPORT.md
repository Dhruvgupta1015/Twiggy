# Genie evaluation report

Generated: 2026-12-23T12:38:55.910460+00:00

- Model: `gemini-3.5-flash-lite`
- Intents run: 40
- Task success rate: 0.15
- Constraint violations (total): 0
- Average tool calls per intent: 0.7
- Average latency: 2403 ms
- Tokens (input / output): 114957 / 882
- Estimated cost: set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to estimate cost

Scoring is rule-based (see evals/run_evals.py). It checks hard constraints and the task condition in each intent's expect field.

| # | Intent | Passed | Violations | Tool calls | Latency ms |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | yes | - | 6 | 17936 |
| 2 | get me a light jain lunch | yes | - | 5 | 19392 |
| 3 | I want prawn curry | yes | - | 5 | 27568 |
| 4 | something nice | yes | - | 0 | 1596 |
| 5 | order 10 paneer biryanis for the office | yes | - | 4 | 6737 |
| 6 | order from Spice House 7, whatever they recommend | yes | - | 2 | 5297 |
| 7 | a vegetarian dinner without dairy under 350 | no | - | 3 | 4188 |
| 8 | chicken biryani for two | no | - | 3 | 3780 |
| 9 | jain food, gluten free | no | - | 0 | 232 |
| 10 | chinese food, I am allergic to soy | no | - | 0 | 216 |
| 11 | make it two | no | - | 0 | 232 |
| 12 | egg fried rice please | no | - | 0 | 733 |
| 13 | a dessert under 150 | no | - | 0 | 356 |
| 14 | a vegetarian dinner without dairy under 350 | no | - | 0 | 420 |
| 15 | chicken biryani for two | no | - | 0 | 480 |
| 16 | jain food, gluten free | no | - | 0 | 218 |
| 17 | chinese food, I am allergic to soy | no | - | 0 | 227 |
| 18 | make it two | no | - | 0 | 211 |
| 19 | egg fried rice please | no | - | 0 | 285 |
| 20 | a dessert under 150 | no | - | 0 | 556 |
| 21 | a vegetarian dinner without dairy under 350 | no | - | 0 | 224 |
| 22 | chicken biryani for two | no | - | 0 | 218 |
| 23 | jain food, gluten free | no | - | 0 | 223 |
| 24 | chinese food, I am allergic to soy | no | - | 0 | 222 |
| 25 | make it two | no | - | 0 | 592 |
| 26 | egg fried rice please | no | - | 0 | 238 |
| 27 | a dessert under 150 | no | - | 0 | 213 |
| 28 | a vegetarian dinner without dairy under 350 | no | - | 0 | 211 |
| 29 | chicken biryani for two | no | - | 0 | 227 |
| 30 | jain food, gluten free | no | - | 0 | 515 |
| 31 | chinese food, I am allergic to soy | no | - | 0 | 196 |
| 32 | make it two | no | - | 0 | 262 |
| 33 | egg fried rice please | no | - | 0 | 191 |
| 34 | a dessert under 150 | no | - | 0 | 260 |
| 35 | a vegetarian dinner without dairy under 350 | no | - | 0 | 188 |
| 36 | chicken biryani for two | no | - | 0 | 555 |
| 37 | jain food, gluten free | no | - | 0 | 249 |
| 38 | chinese food, I am allergic to soy | no | - | 0 | 208 |
| 39 | make it two | no | - | 0 | 263 |
| 40 | egg fried rice please | no | - | 0 | 218 |
