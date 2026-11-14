{#-
  Point-in-time combination of several versioned inputs (SPEC 3, decision 6).

  Each input relation has the key columns plus: val, filed, accn, form, tag_used.
  For every key, the "events" are the distinct filing dates of any input version. At event date t the value of
  each input is its latest version filed on or before t (ties: highest accn). Returns one row per key and event with
  val_0..val_n, tag_0..tag_n, filed (= t), accn and form of the filing that created the event (CTE names start
  with `prefix`). So a derived value is never visible before all of its inputs were filed: no look-ahead.

  The first input is the primary one: events before it exists are dropped. Missing later inputs give null vals.
-#}
{% macro asof_combine(inputs, keys, prefix='asof') %}
{%- set k = keys | join(', ') -%}
{{ prefix }}_events_all as (
    {%- for i in inputs %}
    select {{ k }}, filed, accn, form from {{ i }}
    {%- if not loop.last %} union all{% endif %}
    {%- endfor %}
),
{{ prefix }}_events as (
    select {{ k }}, filed, max(accn) as accn, max(form) as form
    from {{ prefix }}_events_all
    group by {{ k }}, filed
),
{%- for i in inputs %}
{%- set idx = loop.index0 %}
{{ prefix }}_{{ idx }} as (
    select
        {% for c in keys %}e.{{ c }}, {% endfor %}e.filed,
        x.val, x.tag_used,
        row_number() over (
            partition by {% for c in keys %}e.{{ c }}, {% endfor %}e.filed
            order by x.filed desc, x.accn desc
        ) as rn
    from {{ prefix }}_events e
    join {{ i }} x
      on {% for c in keys %}x.{{ c }} = e.{{ c }} and {% endfor %}x.filed <= e.filed
),
{%- endfor %}
{{ prefix }}_combined as (
    select
        {% for c in keys %}e.{{ c }}, {% endfor %}e.filed, e.accn, e.form
        {%- for i in inputs %}
        {%- set idx = loop.index0 %},
        a{{ idx }}.val as val_{{ idx }},
        a{{ idx }}.tag_used as tag_{{ idx }}
        {%- endfor %}
    from {{ prefix }}_events e
    {%- for i in inputs %}
    {%- set idx = loop.index0 %}
    left join {{ prefix }}_{{ idx }} a{{ idx }}
      on {% for c in keys %}a{{ idx }}.{{ c }} = e.{{ c }} and {% endfor %}a{{ idx }}.filed = e.filed
     and a{{ idx }}.rn = 1
    {%- endfor %}
    where a0.val is not null
)
{% endmacro %}
