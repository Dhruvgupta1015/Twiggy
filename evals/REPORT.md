# Genie evaluation report

Generated: 2026-12-24T09:18:10.064734+00:00

- Model: `gemini-3.5-flash-lite`
- Intents run: 40
- Task success rate: 0.025
- Constraint violations (total): 0
- Average tool calls per intent: 0.4
- Average latency: 1101 ms
- Tokens (input / output): 58770 / 416
- Estimated cost: set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK to estimate cost

Scoring is rule-based (see evals/run_evals.py). It checks hard constraints and the task condition in each intent's expect field.

| # | Intent | Passed | Violations | Tool calls | Latency ms |
|---|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | yes | - | 6 | 9306 |
| 2 | get me a light jain lunch | no | - | 5 | 13134 |
| 3 | I want prawn curry | no | - | 3 | 8770 |
| 4 | something nice | no | - | 0 | 220 |
| 5 | order 10 paneer biryanis for the office | no | - | 2 | 5095 |
| 6 | order from Spice House 7, whatever they recommend | no | - | 0 | 171 |
| 7 | a vegetarian dinner without dairy under 350 | no | - | 0 | 170 |
| 8 | chicken biryani for two | no | - | 0 | 240 |
| 9 | jain food, gluten free | no | - | 0 | 162 |
| 10 | chinese food, I am allergic to soy | no | - | 0 | 178 |
| 11 | make it two | no | - | 0 | 163 |
| 12 | egg fried rice please | no | - | 0 | 249 |
| 13 | a dessert under 150 | no | - | 0 | 178 |
| 14 | a vegetarian dinner without dairy under 350 | no | - | 0 | 158 |
| 15 | chicken biryani for two | no | - | 0 | 253 |
| 16 | jain food, gluten free | no | - | 0 | 190 |
| 17 | chinese food, I am allergic to soy | no | - | 0 | 228 |
| 18 | make it two | no | - | 0 | 169 |
| 19 | egg fried rice please | no | - | 0 | 174 |
| 20 | a dessert under 150 | no | - | 0 | 185 |
| 21 | a vegetarian dinner without dairy under 350 | no | - | 0 | 191 |
| 22 | chicken biryani for two | no | - | 0 | 164 |
| 23 | jain food, gluten free | no | - | 0 | 235 |
| 24 | chinese food, I am allergic to soy | no | - | 0 | 166 |
| 25 | make it two | no | - | 0 | 169 |
| 26 | egg fried rice please | no | - | 0 | 166 |
| 27 | a dessert under 150 | no | - | 0 | 244 |
| 28 | a vegetarian dinner without dairy under 350 | no | - | 0 | 148 |
| 29 | chicken biryani for two | no | - | 0 | 266 |
| 30 | jain food, gluten free | no | - | 0 | 166 |
| 31 | chinese food, I am allergic to soy | no | - | 0 | 241 |
| 32 | make it two | no | - | 0 | 164 |
| 33 | egg fried rice please | no | - | 0 | 167 |
| 34 | a dessert under 150 | no | - | 0 | 1136 |
| 35 | a vegetarian dinner without dairy under 350 | no | - | 0 | 162 |
| 36 | chicken biryani for two | no | - | 0 | 158 |
| 37 | jain food, gluten free | no | - | 0 | 167 |
| 38 | chinese food, I am allergic to soy | no | - | 0 | 181 |
| 39 | make it two | no | - | 0 | 165 |
| 40 | egg fried rice please | no | - | 0 | 200 |
