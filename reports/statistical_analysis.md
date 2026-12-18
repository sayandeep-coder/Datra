# Statistical analysis

Orders analysed: 5000. Tests: 33 (Bonferroni-corrected, alpha 0.05). Observational data: associations are not causes. With thousands of rows tiny effects become 'significant', so a result counts as meaningful only if it is significant AND its effect size is at least small.

## Meaningful relationships (3)

- **Stock received vs damaged stock**: |spearman rho| 0.654 (strong), n=75172, p(adj)=0
- **Order value vs quantity**: |spearman rho| 0.501 (strong), n=5000, p(adj)=0
- **Order value by category**: epsilon^2 0.037 (small), n=5000, p(adj)=7.4e-35

## All tests

| test | n | effect | size | p (adj) | meaningful |
|---|---|---|---|---|---|
| Stock received vs damaged stock | 75172 | |spearman rho| 0.654 | strong | 0 | yes |
| Order value vs quantity | 5000 | |spearman rho| 0.501 | strong | 0 | yes |
| Delivery status x hour of day | 5000 | Cramer's V 0.073 | negligible | 1 | no |
| Delivery status x weekday | 5000 | Cramer's V 0.042 | negligible | 1 | no |
| Delivery minutes vs temperature | 2347 | |spearman rho| 0.039 | negligible | 1 | no |
| Order value by category | 5000 | epsilon^2 0.037 | small | 7.4e-35 | yes |
| Feedback category x delivery status | 5000 | Cramer's V 0.029 | negligible | 1 | no |
| Delivery status x rain | 2347 | Cramer's V 0.026 | negligible | 1 | no |
| Sentiment x feedback category | 5000 | Cramer's V 0.021 | negligible | 1 | no |
| Marketing spend vs revenue | 5400 | |spearman rho| 0.014 | negligible | 1 | no |
| Sentiment x delivery status | 5000 | Cramer's V 0.010 | negligible | 1 | no |
| Rating vs order-to-delivery minutes | 5000 | |spearman rho| 0.009 | negligible | 1 | no |
| Rating vs delivery distance | 5000 | |spearman rho| 0.009 | negligible | 1 | no |
| Rating vs order value | 5000 | |spearman rho| 0.009 | negligible | 1 | no |
| Rating vs minutes late/early vs promise | 5000 | |spearman rho| 0.008 | negligible | 1 | no |
| Delivery minutes vs distance | 5000 | |spearman rho| 0.006 | negligible | 1 | no |
| Delivery minutes vs rainfall mm | 2347 | |spearman rho| 0.003 | negligible | 1 | no |
| Delivery minutes: rain vs dry (weather-matched orders) | 2347 | |rank-biserial r| 0.003 | negligible | 1 | no |
| Impressions vs clicks | 5400 | |spearman rho| 0.003 | negligible | 1 | no |
| Clicks vs conversions | 5400 | |spearman rho| 0.002 | negligible | 1 | no |
| ROAS by marketing channel | 5400 | epsilon^2 0.002 | negligible | 0.23 | no |
| Delivery minutes by hour of day | 5000 | epsilon^2 0.001 | negligible | 1 | no |
| Click-through rate by channel | 5400 | epsilon^2 0.001 | negligible | 1 | no |
| Order value by payment method | 5000 | epsilon^2 0.001 | negligible | 1 | no |
| Order value by customer segment | 5000 | epsilon^2 0.001 | negligible | 1 | no |
| Rating by product category | 5000 | epsilon^2 0.000 | negligible | 1 | no |
| Rating by delivery status | 5000 | epsilon^2 0.000 | negligible | 1 | no |
| Rating by customer segment | 5000 | epsilon^2 0.000 | negligible | 1 | no |
| Rating by payment method | 5000 | epsilon^2 0.000 | negligible | 1 | no |
| Delivery minutes by weekday | 5000 | epsilon^2 0.000 | negligible | 1 | no |
| Delivery minutes by area | 2232 | epsilon^2 0.000 | negligible | 1 | no |
| Conversion rate by channel | 5400 | epsilon^2 0.000 | negligible | 1 | no |
| ROAS by target audience | 5400 | epsilon^2 0.000 | negligible | 1 | no |

## Sentiment labels vs rating

| sentiment | min | max | mean | rows |
|---|---|---|---|---|
| Negative | 1 | 3 | 2.01 | 1642 |
| Neutral | 3 | 4 | 3.52 | 1738 |
| Positive | 4 | 5 | 4.5 | 1620 |

## Monthly trends (linear fit over months)

| metric | slope per month | r | p |
|---|---|---|---|
| orders | -1.4416 | -0.156 | 0.501 |
| delay_rate | 0.0013 | 0.252 | 0.269 |
| avg_rating | -0.002 | -0.174 | 0.451 |
| avg_minutes | 0.0266 | 0.279 | 0.221 |

## Descriptives

| metric | n | mean | median | sd | min | max | skew | IQR outliers |
|---|---|---|---|---|---|---|---|---|
| Order-to-delivery minutes | 5000 | 19.43 | 18.0 | 8.66 | 5.0 | 50.0 | 0.97 | 161 |
| Minutes vs promise | 5000 | 4.44 | 2.0 | 8.06 | -5.0 | 30.0 | 1.21 | 297 |
| Distance km | 5000 | 2.72 | 2.69 | 1.29 | 0.5 | 5.0 | 0.04 | 0 |
| Order value INR | 5000 | 994.48 | 795.36 | 774.16 | 12.32 | 2987.94 | 0.88 | 0 |
| Rating | 5000 | 3.34 | 4.0 | 1.19 | 1.0 | 5.0 | -0.49 | 540 |
| Quantity | 5000 | 2.01 | 2.0 | 0.82 | 1.0 | 3.0 | -0.01 | 0 |
| Campaign spend | 5400 | 3022.19 | 3042.48 | 1148.73 | 1000.63 | 4997.55 | -0.02 | 0 |
| Campaign revenue | 5400 | 5961.74 | 5935.94 | 2322.24 | 2003.1 | 9999.54 | 0.03 | 0 |
| ROAS | 5400 | 2.38 | 1.97 | 1.56 | 0.41 | 9.68 | 1.54 | 339 |
| CTR | 5400 | 0.14 | 0.1 | 0.13 | 0.01 | 0.96 | 2.32 | 434 |
| Conversion rate | 5400 | 0.14 | 0.1 | 0.13 | 0.01 | 0.94 | 2.31 | 459 |
| Damage rate (damaged / received) | 46761 | 0.18 | 0.0 | 0.36 | 0.0 | 2.0 | 2.7 | 844 |

## Missing values

| table | column | missing | % |
|---|---|---|---|
| customers | avg_order_value_in_dataset | 328 | 13.12 |
| customers | first_order_date | 328 | 13.12 |
| delivery_performance | reasons_if_delayed | 1902 | 38.04 |
| delivery_performance | delay_reason_clean | 3470 | 69.4 |

These are structural, not gaps: a customer with no orders has no first-order date or average order value, and a delay reason only exists for delayed orders. Imputing them would invent information, so they are left empty.

Weather-matched orders: 2347 of 5000. Rows where damaged stock exceeds received: 29255 of 75172 (flagged, not altered).
