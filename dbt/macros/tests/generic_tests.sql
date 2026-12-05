{#- Generic tests written for this project (no external packages needed). -#}

{% test not_negative(model, column_name) %}
select {{ column_name }} from {{ model }} where {{ column_name }} < 0
{% endtest %}

{% test expression_is_true(model, expression, where=none, column_name=none) %}
select * from {{ model }}
where not ({{ expression }})
{% if where %}and {{ where }}{% endif %}
{% endtest %}

{% test unique_combination(model, combination) %}
select {{ combination | join(', ') }}, count(*) as n
from {{ model }}
group by {{ combination | join(', ') }}
having count(*) > 1
{% endtest %}

{#- Fails when the share of rows matching `condition` is above `max_share`. -#}
{% test share_below(model, condition, max_share) %}
select share from (
    select avg(case when {{ condition }} then 1.0 else 0.0 end) as share from {{ model }}
) s
where share > {{ max_share }}
{% endtest %}
