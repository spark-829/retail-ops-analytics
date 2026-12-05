{#- Small helpers that differ between BigQuery and DuckDB. Everything else uses dbt's
    built-in cross-database macros (dbt.safe_cast, dbt.datediff, dbt.date_trunc, ...). -#}

{#- Parse the three date formats found in the ERP exports: ISO, DD/MM/YYYY, DD-Mon-YYYY. -#}
{% macro parse_any_date(col) -%}{{ return(adapter.dispatch('parse_any_date')(col)) }}{%- endmacro %}

{% macro bigquery__parse_any_date(col) -%}
coalesce(
    safe.parse_date('%Y-%m-%d', nullif(trim({{ col }}), '')),
    safe.parse_date('%d/%m/%Y', nullif(trim({{ col }}), '')),
    safe.parse_date('%d-%b-%Y', nullif(trim({{ col }}), ''))
)
{%- endmacro %}

{% macro default__parse_any_date(col) -%}
cast(coalesce(
    try_strptime(nullif(trim({{ col }}), ''), '%Y-%m-%d'),
    try_strptime(nullif(trim({{ col }}), ''), '%d/%m/%Y'),
    try_strptime(nullif(trim({{ col }}), ''), '%d-%b-%Y')
) as date)
{%- endmacro %}

{% macro regex_match(col, pattern) -%}{{ return(adapter.dispatch('regex_match')(col, pattern)) }}{%- endmacro %}
{% macro bigquery__regex_match(col, pattern) -%}regexp_contains({{ col }}, r'{{ pattern }}'){%- endmacro %}
{% macro default__regex_match(col, pattern) -%}regexp_matches({{ col }}, '{{ pattern }}'){%- endmacro %}

{#- Text to a money/decimal value; blanks and junk become null. -#}
{% macro to_num(col) -%}{{ return(adapter.dispatch('to_num')(col)) }}{%- endmacro %}
{% macro bigquery__to_num(col) -%}safe_cast(nullif(trim({{ col }}), '') as numeric){%- endmacro %}
{% macro default__to_num(col) -%}try_cast(nullif(trim({{ col }}), '') as decimal(18, 4)){%- endmacro %}

{% macro to_int(col) -%}{{ dbt.safe_cast("nullif(trim(" ~ col ~ "), '')", dbt.type_bigint()) }}{%- endmacro %}

{#- Customer IDs arrive as "13085", "13085.0" or blank. -#}
{% macro clean_customer_id(col) -%}
cast(cast({{ dbt.safe_cast("nullif(trim(" ~ col ~ "), '')", dbt.type_float()) }} as {{ dbt.type_bigint() }}) as {{ dbt.type_string() }})
{%- endmacro %}

{% macro clean_code(col) -%}upper(trim({{ col }})){%- endmacro %}

{#- Stable hash key from several columns. -#}
{% macro surrogate_key(cols) -%}
{%- set parts = [] -%}
{%- for c in cols -%}
{%- do parts.append("coalesce(cast(" ~ c ~ " as " ~ dbt.type_string() ~ "), '_null_')") -%}
{%- if not loop.last %}{% do parts.append("'|'") %}{% endif -%}
{%- endfor -%}
{{ dbt.hash(dbt.concat(parts)) }}
{%- endmacro %}

{#- One row per day between two dates, column date_day. -#}
{% macro date_series(start_date, end_date) -%}{{ return(adapter.dispatch('date_series')(start_date, end_date)) }}{%- endmacro %}
{% macro bigquery__date_series(start_date, end_date) -%}
select date_day from unnest(generate_date_array(date '{{ start_date }}', date '{{ end_date }}')) as date_day
{%- endmacro %}
{% macro default__date_series(start_date, end_date) -%}
select cast(range as date) as date_day
from range(date '{{ start_date }}', date '{{ end_date }}' + interval 1 day, interval 1 day)
{%- endmacro %}

{% macro fmt_date(col, fmt) -%}{{ return(adapter.dispatch('fmt_date')(col, fmt)) }}{%- endmacro %}
{% macro bigquery__fmt_date(col, fmt) -%}format_date('{{ fmt }}', {{ col }}){%- endmacro %}
{% macro default__fmt_date(col, fmt) -%}strftime({{ col }}, '{{ fmt }}'){%- endmacro %}

{#- ISO day of week, Monday = 1 ... Sunday = 7, on both engines. -#}
{% macro iso_dow(col) -%}{{ return(adapter.dispatch('iso_dow')(col)) }}{%- endmacro %}
{% macro bigquery__iso_dow(col) -%}extract(dayofweek from {{ col }}) + case when extract(dayofweek from {{ col }}) = 1 then 6 else -1 end{%- endmacro %}
{% macro default__iso_dow(col) -%}isodow({{ col }}){%- endmacro %}

{#- Incremental config that suits each engine. -#}
{% macro incremental_strategy() -%}{{ return('merge' if target.type == 'bigquery' else 'delete+insert') }}{%- endmacro %}

{#- Incremental filter: rows loaded since the last run (and, optionally, the last N
    business days again). Returns `true` on a full build, so models need no jinja blocks. -#}
{% macro new_rows_since_last_run(loaded_col='_loaded_at', date_col=none, this_date_col=none, lookback_days=0) -%}
{%- if is_incremental() -%}
({{ loaded_col }} > (select max(this_run._loaded_at) from {{ this }} as this_run)
{%- if date_col %}
    or {{ date_col }} >= (select cast({{ dbt.dateadd('day', -lookback_days, 'max(this_run.' ~ this_date_col ~ ')') }} as date) from {{ this }} as this_run)
{%- endif -%}
)
{%- else -%}
true
{%- endif -%}
{%- endmacro %}

{#- True when running on the free BigQuery sandbox (BQ_SANDBOX=true): no DML, so
    incremental models run as full refreshes, the snapshot is skipped, and tables are
    not partitioned (sandbox partitions older than 60 days would expire at once). -#}
{% macro bq_sandbox() -%}
{{ return(target.type == 'bigquery' and env_var('BQ_SANDBOX', 'false') | lower == 'true') }}
{%- endmacro %}

{% macro month_partition(field) -%}
{{ return({'field': field, 'data_type': 'date', 'granularity': 'month'}
          if target.type == 'bigquery' and not bq_sandbox() else none) }}
{%- endmacro %}

{% macro current_item_master() -%}
{%- if bq_sandbox() -%}
select * from {{ ref('stg_erp__items_current') }}
{%- else -%}
select * from {{ ref('snap_items') }} where dbt_valid_to is null
{%- endif -%}
{%- endmacro %}

{#- Subquery with the most recently loaded copy of each key (drops duplicate rows and
    re-sent files). Done before the select list, so BigQuery's QUALIFY can't confuse a
    raw column with a typed output column of the same name. -#}
{% macro latest_rows(relation, keys) -%}
(
    select * from {{ relation }}
    where true
    qualify row_number() over (
        partition by {{ keys | join(', ') }}
        order by _loaded_at desc, _source_file desc, _row_number desc
    ) = 1
) as src
{%- endmacro %}

{#- First day of the month as a DATE (dbt's date_trunc returns a TIMESTAMP on BigQuery). -#}
{% macro month_start(col) -%}cast({{ dbt.date_trunc('month', col) }} as date){%- endmacro %}
