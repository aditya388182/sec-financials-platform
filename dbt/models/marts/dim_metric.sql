select metric, label, unit, period_type, additive, description, sort_order
from {{ ref('metric_definitions') }}
