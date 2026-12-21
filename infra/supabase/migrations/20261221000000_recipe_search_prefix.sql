-- Preserve web-search operators and ranking while allowing incomplete words.
CREATE OR REPLACE FUNCTION app.match_recipes(p_text text)
RETURNS TABLE (
    recipe_id uuid,
    relevance real
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = pg_catalog, app
AS $$
    WITH search_query AS (
        SELECT CASE
            WHEN NULLIF(btrim(p_text), '') IS NULL THEN NULL::tsquery
            ELSE websearch_to_tsquery('english'::regconfig, btrim(p_text))
        END AS exact_query
    ), queries AS (
        SELECT exact_query,
            regexp_replace(exact_query::text, $re$'([^']|'')*'$re$, $re$\&:*$re$, 'g')::tsquery AS prefix_query
        FROM search_query
    )
    SELECT
        recipe.id AS recipe_id,
        ts_rank_cd(recipe.search_vector, queries.exact_query)
            + ts_rank_cd(recipe.search_vector, queries.prefix_query) AS relevance
    FROM app.recipes AS recipe
    CROSS JOIN queries
    WHERE queries.prefix_query IS NOT NULL
      AND recipe.search_vector @@ queries.prefix_query
    ORDER BY recipe.id;
$$;
