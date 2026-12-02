{#- Fails for rows whose date is not on the given ISO weekday (1 = Monday ... 7 = Sunday). NULLs pass. -#}
{% test day_of_week(model, column_name, iso_day) %}
select *
from {{ model }}
where isodow({{ column_name }}) <> {{ iso_day }}
{% endtest %}
