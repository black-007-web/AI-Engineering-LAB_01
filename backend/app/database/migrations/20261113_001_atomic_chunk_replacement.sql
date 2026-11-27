
create or replace function public.replace_document_chunks(
    p_document_id uuid,
    p_chunks jsonb
)
returns integer
language plpgsql
security invoker
set search_path = ''
as $function$
declare
    inserted_count integer;
    authenticated_user uuid;
begin
    authenticated_user := (select auth.uid());

    if authenticated_user is null then
        raise exception 'Authentication required.';
    end if;

    if jsonb_typeof(p_chunks) <> 'array' then
        raise exception 'Chunks must be a JSON array.';
    end if;

    if not exists (
        select 1
        from public.documents d
        where d.id = p_document_id
          and d.owner_id = authenticated_user
    ) then
        raise exception 'Document not found or access denied.';
    end if;

    delete from public.document_chunks
    where document_id = p_document_id
      and owner_id = authenticated_user;

    insert into public.document_chunks (
        document_id,
        owner_id,
        chunk_index,
        content,
        embedding,
        metadata
    )
    select
        p_document_id,
        authenticated_user,
        (item.value ->> 'chunk_index')::integer,
        item.value ->> 'content',
        ((item.value -> 'embedding')::text)::extensions.vector(768),
        coalesce(item.value -> 'metadata', '{}'::jsonb)
    from jsonb_array_elements(p_chunks) as item(value);

    get diagnostics inserted_count = row_count;

    update public.documents
    set
        status = 'ready',
        chunk_count = inserted_count,
        error_message = null,
        updated_at = now()
    where id = p_document_id
      and owner_id = authenticated_user;

    return inserted_count;
end;
$function$;


grant execute on function public.replace_document_chunks(
    uuid,
    jsonb
) to authenticated;
