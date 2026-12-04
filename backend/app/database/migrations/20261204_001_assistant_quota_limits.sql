-- Independent daily quotas for model-backed assistant services.
-- RAG retains its existing counter table with server-only RPC wrappers.

create table if not exists public.assistant_quota_usage (
    user_id uuid not null
        references auth.users(id)
        on delete cascade,
    service_key text not null
        check (service_key in ('chat', 'csv', 'vision')),
    usage_date date not null,
    request_count integer not null default 0
        check (request_count >= 0),
    updated_at timestamptz not null default now(),
    primary key (user_id, service_key, usage_date)
);

alter table public.assistant_quota_usage enable row level security;
revoke all on table public.assistant_quota_usage from anon, authenticated;

-- Direct table access is unavailable to client roles. Quota RPCs below
-- accept explicit user IDs only from the backend service role.

drop function if exists public.consume_assistant_quota(text, integer);
drop function if exists public.release_assistant_quota(text);
drop function if exists public.get_assistant_quota(text, integer);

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

create or replace function public.release_assistant_quota(
    p_user_id uuid,
    p_service text
)
returns integer
language plpgsql
security definer
set search_path = ''
as $function$
declare
    v_user_id uuid := p_user_id;
    v_service text := lower(trim(coalesce(p_service, '')));
    v_usage_date date := (now() at time zone 'utc')::date;
    v_used integer;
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

    update public.assistant_quota_usage as q
    set request_count = greatest(0, q.request_count - 1),
        updated_at = now()
    where q.user_id = v_user_id
      and q.service_key = v_service
      and q.usage_date = v_usage_date
    returning q.request_count into v_used;

    return coalesce(v_used, 0);
end;
$function$;

create or replace function public.get_assistant_quota(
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
declare
    v_user_id uuid := p_user_id;
    v_service text := lower(trim(coalesce(p_service, '')));
    v_usage_date date := (now() at time zone 'utc')::date;
    v_limit integer := greatest(1, least(coalesce(p_limit, 15), 100000));
    v_used integer := 0;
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

    select coalesce(max(q.request_count), 0)
    into v_used
    from public.assistant_quota_usage as q
    where q.user_id = v_user_id
      and q.service_key = v_service
      and q.usage_date = v_usage_date;

    allowed := v_used < v_limit;
    used := v_used;
    remaining := greatest(0, v_limit - v_used);
    daily_limit := v_limit;
    usage_date := v_usage_date;
    reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
    return next;
end;
$function$;

-- RAG retains its existing counter table, but quota changes are restricted
-- to server-side RPC calls so clients cannot choose a larger limit.
revoke all on table public.rag_usage from anon, authenticated;
revoke all on function public.consume_rag_message(integer)
    from public, anon, authenticated;
revoke all on function public.release_rag_message()
    from public, anon, authenticated;
revoke all on function public.get_rag_usage(integer)
    from public, anon, authenticated;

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

create or replace function public.release_rag_message_for_user(
    p_user_id uuid
)
returns integer
language plpgsql
security definer
set search_path = ''
as $function$
declare
    v_usage_date date := (now() at time zone 'utc')::date;
    v_used integer;
begin
    if auth.role() is distinct from 'service_role' then
        raise exception 'RAG quota RPC requires the service role.'
            using errcode = '42501';
    end if;

    if p_user_id is null then
        raise exception 'RAG quota user ID is required.';
    end if;

    update public.rag_usage as r
    set message_count = greatest(0, r.message_count - 1),
        updated_at = now()
    where r.user_id = p_user_id
      and r.usage_date = v_usage_date
    returning r.message_count into v_used;

    return coalesce(v_used, 0);
end;
$function$;

create or replace function public.get_rag_usage_for_user(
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
declare
    v_usage_date date := (now() at time zone 'utc')::date;
    v_limit integer := greatest(1, least(coalesce(p_limit, 15), 100000));
    v_used integer := 0;
begin
    if auth.role() is distinct from 'service_role' then
        raise exception 'RAG quota RPC requires the service role.'
            using errcode = '42501';
    end if;

    if p_user_id is null then
        raise exception 'RAG quota user ID is required.';
    end if;

    select coalesce(max(r.message_count), 0)
    into v_used
    from public.rag_usage as r
    where r.user_id = p_user_id
      and r.usage_date = v_usage_date;

    allowed := v_used < v_limit;
    used := v_used;
    remaining := greatest(0, v_limit - v_used);
    daily_limit := v_limit;
    usage_date := v_usage_date;
    reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
    return next;
end;
$function$;

revoke all on function public.consume_assistant_quota(uuid, text, integer)
    from public, anon, authenticated;
revoke all on function public.release_assistant_quota(uuid, text)
    from public, anon, authenticated;
revoke all on function public.get_assistant_quota(uuid, text, integer)
    from public, anon, authenticated;
grant execute on function public.consume_assistant_quota(uuid, text, integer)
    to service_role;
grant execute on function public.release_assistant_quota(uuid, text)
    to service_role;
grant execute on function public.get_assistant_quota(uuid, text, integer)
    to service_role;
revoke all on function public.consume_rag_message_for_user(uuid, integer)
    from public, anon, authenticated;
revoke all on function public.release_rag_message_for_user(uuid)
    from public, anon, authenticated;
revoke all on function public.get_rag_usage_for_user(uuid, integer)
    from public, anon, authenticated;
grant execute on function public.consume_rag_message_for_user(uuid, integer)
    to service_role;
grant execute on function public.release_rag_message_for_user(uuid)
    to service_role;
grant execute on function public.get_rag_usage_for_user(uuid, integer)
    to service_role;
