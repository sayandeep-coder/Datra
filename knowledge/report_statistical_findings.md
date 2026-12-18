# Statistical findings on relationships between metrics

Observational, synthetic data. A relationship here is an association, never proof of cause. 33 relationships were tested with a multiple-comparison correction; a finding is called meaningful only when it is statistically significant and its effect size is at least small.

## Relationships that exist

- Stock received vs damaged stock: strong (|spearman rho| 0.65).
- Order value vs quantity: strong (|spearman rho| 0.50).
- Order value by category: small (epsilon^2 0.04).

## Relationships that were tested and found negligible

- Delivery status x hour of day: no meaningful relationship (Cramer's V 0.073).
- Delivery status x weekday: no meaningful relationship (Cramer's V 0.042).
- Delivery minutes vs temperature: no meaningful relationship (|spearman rho| 0.039).
- Feedback category x delivery status: no meaningful relationship (Cramer's V 0.029).
- Delivery status x rain: no meaningful relationship (Cramer's V 0.026).
- Sentiment x feedback category: no meaningful relationship (Cramer's V 0.021).
- Marketing spend vs revenue: no meaningful relationship (|spearman rho| 0.014).
- Sentiment x delivery status: no meaningful relationship (Cramer's V 0.010).
- Rating vs order-to-delivery minutes: no meaningful relationship (|spearman rho| 0.009).
- Rating vs delivery distance: no meaningful relationship (|spearman rho| 0.009).
- Rating vs order value: no meaningful relationship (|spearman rho| 0.009).
- Rating vs minutes late/early vs promise: no meaningful relationship (|spearman rho| 0.008).
- Delivery minutes vs distance: no meaningful relationship (|spearman rho| 0.006).
- Delivery minutes vs rainfall mm: no meaningful relationship (|spearman rho| 0.003).
- Delivery minutes: rain vs dry (weather-matched orders): no meaningful relationship (|rank-biserial r| 0.003).
- Impressions vs clicks: no meaningful relationship (|spearman rho| 0.003).
- Clicks vs conversions: no meaningful relationship (|spearman rho| 0.002).
- ROAS by marketing channel: no meaningful relationship (epsilon^2 0.002).
- Delivery minutes by hour of day: no meaningful relationship (epsilon^2 0.001).
- Click-through rate by channel: no meaningful relationship (epsilon^2 0.001).
- Order value by payment method: no meaningful relationship (epsilon^2 0.001).
- Order value by customer segment: no meaningful relationship (epsilon^2 0.001).
- Rating by product category: no meaningful relationship (epsilon^2 0.000).
- Rating by delivery status: no meaningful relationship (epsilon^2 0.000).
- Rating by customer segment: no meaningful relationship (epsilon^2 0.000).
- Rating by payment method: no meaningful relationship (epsilon^2 0.000).
- Delivery minutes by weekday: no meaningful relationship (epsilon^2 0.000).
- Delivery minutes by area: no meaningful relationship (epsilon^2 0.000).
- Conversion rate by channel: no meaningful relationship (epsilon^2 0.000).
- ROAS by target audience: no meaningful relationship (epsilon^2 0.000).

Customer ratings are not explained by delivery time, delay status, distance, order value, category, payment method or weather in this dataset. Questions asking why satisfaction changed cannot be answered by a delivery or weather effect, because none was found.
