-- =====================================
-- DAILY RAG MESSAGE QUOTA
-- Limit: configurable by RAG_DAILY_MESSAGE_LIMIT
-- Reset: 00:00 UTC
-- =====================================

create table if not exists public.rag_usage (
    user_id uuid not null
        references auth.users(id)
        on delete cascade,
    usage_date date not null,
    message_count integer not null default 0
        check (message_count >= 0),
    updated_at timestamptz not null default now(),
    primary key (user_id, usage_date)
);

alter table public.rag_usage enable row level security;

create or replace function public.consume_rag_message(p_limit integer default 15)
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
set search_path = public, pg_temp
as $$
declare
    v_user_id uuid := auth.uid();
    v_usage_date date := (now() at time zone 'utc')::date;
    v_limit integer := greatest(1, p_limit);
    v_used integer;
begin
    if v_user_id is null then
        allowed := false;
        used := 0;
        remaining := 0;
        daily_limit := v_limit;
        usage_date := v_usage_date;
        reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
        return next;
        return;
    end;

    insert into public.rag_usage (
        user_id,
        usage_date,
        message_count,
        updated_at
    )
    values (
        v_user_id,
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

    if v_used is null then
        select public.rag_usage.message_count
        into v_used
        from public.rag_usage
        where public.rag_usage.user_id = v_user_id
          and public.rag_usage.usage_date = v_usage_date;
    end if;

    allowed := v_used <= v_limit;
    used := v_used;
    remaining := greatest(0, v_limit - v_used);
    daily_limit := v_limit;
    usage_date := v_usage_date;
    reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
    return next;
end;
$$;

create or replace function public.release_rag_message()
returns integer
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
    v_user_id uuid := auth.uid();
    v_usage_date date := (now() at time zone 'utc')::date;
    v_used integer;
begin
    if v_user_id is null then
        return 0;
    end if;

    update public.rag_usage
    set message_count = greatest(0, message_count - 1),
        updated_at = now()
    where user_id = v_user_id
      and usage_date = v_usage_date
    returning message_count into v_used;

    return coalesce(v_used, 0);
end;
$$;

create or replace function public.get_rag_usage(p_limit integer default 15)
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
set search_path = public, pg_temp
as $$
declare
    v_user_id uuid := auth.uid();
    v_usage_date date := (now() at time zone 'utc')::date;
    v_limit integer := greatest(1, p_limit);
    v_used integer := 0;
begin
    if v_user_id is not null then
        select coalesce(public.rag_usage.message_count, 0)
        into v_used
        from public.rag_usage
        where public.rag_usage.user_id = v_user_id
          and public.rag_usage.usage_date = v_usage_date;
    end if;

    allowed := v_used < v_limit;
    used := v_used;
    remaining := greatest(0, v_limit - v_used);
    daily_limit := v_limit;
    usage_date := v_usage_date;
    reset_at := ((v_usage_date + 1)::timestamp at time zone 'utc');
    return next;
end;
$$;

revoke all on function public.consume_rag_message(integer) from public;
revoke all on function public.release_rag_message() from public;
revoke all on function public.get_rag_usage(integer) from public;
grant execute on function public.consume_rag_message(integer) to authenticated;
grant execute on function public.release_rag_message() to authenticated;
grant execute on function public.get_rag_usage(integer) to authenticated;
