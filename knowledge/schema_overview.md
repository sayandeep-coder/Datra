# Schema overview for analytics

AI queries may use only these sanitized views: v_ai_orders (one row per order with customer segment, area and delivery times), v_ai_order_items (order lines with product category), v_ai_feedback (ratings and labels), v_ai_marketing (campaign performance), v_ai_inventory_daily (daily stock received and damaged) and v_ai_order_weather (verified weather for matched areas).

## Area meaning
Area is the customer's registered area, not a verified delivery location.

## Weather coverage
Weather exists only for areas with an unambiguous place-name match, which covers about half of the orders. Weather comparisons must state this coverage.

## Date range
Orders span 2023-03-16 to 2024-11-04. The data is synthetic and not verified company records.
