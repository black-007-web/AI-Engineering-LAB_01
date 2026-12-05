-- Resolve PL/pgSQL output-variable collisions with usage_date table columns.
-- This replaces the RPC bodies without resetting any existing quota data.

create or replace function public.consume_assistant_quota(
    p_user_id uuid,
    p_service text,
    p_limit integer
)
returns table (
    allowed boolean,
    used integer,
    remaining integer,
    daily_limit integer,
    usage_date date,
    reset_at timestamptz
)
language plpgsql
security definer
set search_path = ''
as $function$
#variable_conflict use_column
declare
    v_user_id uuid := p_user_id;
    v_service text := lower(trim(coalesce(p_service, '')));
    v_usage_date date := (now() at time zone 'utc')::date;
    v_limit integer := greatest(1, least(coalesce(p_limit, 15), 100000));
    v_used integer;
    v_allowed boolean := false;
begin
    if auth.role() is distinct from 'service_role' then
        raise exception 'Assistant quota RPC requires the service role.'
            using errcode = '42501';
    end if;

    if v_service not in ('chat', 'csv', 'vision') then
        raise exception 'Unsupported assistant quota service.';
    end if;

    if v_user_id is null then
        raise exception 'Assistant quota user ID is required.';
    end if;

    insert into public.assistant_quota_usage (
        user_id,
        service_key,
        usage_date,
        request_count,
        updated_at
    )
    values (
        v_user_id,
        v_service,
        v_usage_date,
        1,
        now()
    )
    on conflict (user_id, service_key, usage_date)
    do update
        set request_count = public.assistant_quota_usage.request_count + 1,
            updated_at = now()
    where public.assistant_quota_usage.request_count < v_limit
    returning request_count into v_used;

    if v_used is not null then
        v_allowed := true;
    else
        select q.request_count
        into v_used
        from public.assistant_quota_usage as q
        where q.user_id = v_user_id
          and q.service_key = v_service
          and q.usage_date = v_usage_date;
    end if;

    allowed := v_allowed;
    used := coalesce(v_used, 0);
    remaining := greatest(0, v_limit - used);
    daily_limit := v_limit;
    usage_date := v_usage_date;
    reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
    return next;
end;
$function$;

create or replace function public.consume_rag_message_for_user(
    p_user_id uuid,
    p_limit integer
)
returns table (
    allowed boolean,
    used integer,
    remaining integer,
    daily_limit integer,
    usage_date date,
    reset_at timestamptz
)
language plpgsql
security definer
set search_path = ''
as $function$
#variable_conflict use_column
declare
    v_usage_date date := (now() at time zone 'utc')::date;
    v_limit integer := greatest(1, least(coalesce(p_limit, 15), 100000));
    v_used integer;
    v_allowed boolean := false;
begin
    if auth.role() is distinct from 'service_role' then
        raise exception 'RAG quota RPC requires the service role.'
            using errcode = '42501';
    end if;

    if p_user_id is null then
        raise exception 'RAG quota user ID is required.';
    end if;

    insert into public.rag_usage (
        user_id,
        usage_date,
        message_count,
        updated_at
    )
    values (
        p_user_id,
        v_usage_date,
        1,
        now()
    )
    on conflict (user_id, usage_date)
    do update
        set message_count = public.rag_usage.message_count + 1,
            updated_at = now()
    where public.rag_usage.message_count < v_limit
    returning public.rag_usage.message_count into v_used;

    if v_used is not null then
        v_allowed := true;
    else
        select coalesce(r.message_count, v_limit)
        into v_used
        from public.rag_usage as r
        where r.user_id = p_user_id
          and r.usage_date = v_usage_date;
    end if;

    allowed := v_allowed;
    used := v_used;
    remaining := greatest(0, v_limit - v_used);
    daily_limit := v_limit;
    usage_date := v_usage_date;
    reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
    return next;
end;
$function$;
