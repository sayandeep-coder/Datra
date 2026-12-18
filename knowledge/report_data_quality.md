# Data quality notes (validated Phase 1 report)

All nine source tables loaded with no rejected rows. These findings affect interpretation.

## Corrections applied
Order totals were recomputed from order items because the source totals did not match. Marketing ROAS was recomputed as revenue divided by spend. Source values were kept in separate columns.

## Known inconsistencies kept as flags
Many orders are dated before the customer registration date. Many daily inventory rows have damaged stock above stock received. Some on-time deliveries carry a delay reason. Each store and delivery partner appears once per order, so store-level and partner-level analysis is not meaningful.

## Limits
Results describe this synthetic sample. Patterns are associations and do not establish causes.
