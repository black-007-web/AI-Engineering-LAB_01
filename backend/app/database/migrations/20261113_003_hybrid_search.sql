
-- =========================================
-- HYBRID SEARCH: FULL-TEXT SEARCH
-- =========================================

alter table public.document_chunks
add column if not exists search_vector tsvector
generated always as (
    to_tsvector(
        'simple',
        coalesce(content, '')
    )
) stored;


-- =========================================
-- FULL-TEXT SEARCH INDEX
-- =========================================

create index if not exists chunks_search_vector_idx
on public.document_chunks
using gin(search_vector);


-- =========================================
-- HYBRID SEARCH FUNCTION
-- Vector Search + Keyword Search + RRF
-- =========================================

create or replace function public.hybrid_search_document_chunks(
    p_query_embedding extensions.vector(768),
    p_query_text text,
    p_match_count integer default 5,
    p_filter_document_id uuid default null,
    p_candidate_count integer default 30
)
returns table (
    chunk_id uuid,
    document_id uuid,
    content text,
    metadata jsonb,
    document_title text,
    similarity double precision,
    vector_rank integer,
    lexical_rank integer,
    hybrid_score double precision
)
language sql
stable
security invoker
set search_path = ''
as $function$

    with parameters as (
        select
            least(greatest(p_match_count, 1), 20) as final_count,
            least(greatest(p_candidate_count, 5), 100) as candidate_count,
            websearch_to_tsquery(
                'simple',
                coalesce(p_query_text, '')
            ) as search_query
    ),

    -- =====================================
    -- 1. DENSE VECTOR SEARCH
    -- =====================================

    vector_results as (
        select
            c.id as chunk_id,
            c.document_id,
            c.content,
            c.metadata,
            d.title as document_title,

            (
                1 - (
                    c.embedding
                    OPERATOR(extensions.<=>)
                    p_query_embedding
                )
            )::double precision as similarity,

            row_number() over (
                order by
                    c.embedding
                    OPERATOR(extensions.<=>)
                    p_query_embedding
            )::integer as vector_rank,

            null::integer as lexical_rank

        from public.document_chunks c

        join public.documents d
            on d.id = c.document_id
           and d.owner_id = c.owner_id

        cross join parameters p

        where
            c.owner_id = (select auth.uid())
            and d.owner_id = (select auth.uid())
            and d.status = 'ready'
            and c.embedding is not null
            and (
                p_filter_document_id is null
                or c.document_id = p_filter_document_id
            )

        order by
            c.embedding
            OPERATOR(extensions.<=>)
            p_query_embedding

        limit (
            select candidate_count
            from parameters
        )
    ),

    -- =====================================
    -- 2. KEYWORD / FULL-TEXT SEARCH
    -- =====================================

    lexical_results as (
        select
            c.id as chunk_id,
            c.document_id,
            c.content,
            c.metadata,
            d.title as document_title,

            null::double precision as similarity,

            null::integer as vector_rank,

            row_number() over (
                order by
                    ts_rank_cd(
                        c.search_vector,
                        p.search_query
                    ) desc
            )::integer as lexical_rank

        from public.document_chunks c

        join public.documents d
            on d.id = c.document_id
           and d.owner_id = c.owner_id

        cross join parameters p

        where
            c.owner_id = (select auth.uid())
            and d.owner_id = (select auth.uid())
            and d.status = 'ready'
            and c.search_vector @@ p.search_query
            and (
                p_filter_document_id is null
                or c.document_id = p_filter_document_id
            )

        order by
            ts_rank_cd(
                c.search_vector,
                p.search_query
            ) desc

        limit (
            select candidate_count
            from parameters
        )
    ),

    -- =====================================
    -- 3. COMBINE BOTH RESULT SETS
    -- =====================================

    combined_results as (
        select * from vector_results

        union all

        select * from lexical_results
    ),

    -- =====================================
    -- 4. GROUP DUPLICATE CHUNKS
    -- =====================================

    grouped_results as (
        select
            chunk_id,
            document_id,
            content,
            metadata,
            document_title,

            max(similarity) as similarity,

            min(vector_rank) as vector_rank,
            min(lexical_rank) as lexical_rank

        from combined_results

        group by
            chunk_id,
            document_id,
            content,
            metadata,
            document_title
    ),

    -- =====================================
    -- 5. RECIPROCAL RANK FUSION
    -- =====================================

    fused_results as (
        select
            g.*,

            (
                coalesce(
                    1.0 / (60 + g.vector_rank),
                    0
                )
                +
                coalesce(
                    1.0 / (60 + g.lexical_rank),
                    0
                )
            )::double precision as hybrid_score

        from grouped_results g
    )

    -- =====================================
    -- 6. FINAL RANKED RESULTS
    -- =====================================

    select
        f.chunk_id,
        f.document_id,
        f.content,
        f.metadata,
        f.document_title,
        f.similarity,
        f.vector_rank,
        f.lexical_rank,
        f.hybrid_score

    from fused_results f

    order by
        f.hybrid_score desc,
        f.similarity desc nulls last

    limit (
        select final_count
        from parameters
    );

$function$;


-- =========================================
-- FUNCTION PERMISSIONS
-- =========================================

grant execute on function public.hybrid_search_document_chunks(
    extensions.vector,
    text,
    integer,
    uuid,
    integer
)
to authenticated;
