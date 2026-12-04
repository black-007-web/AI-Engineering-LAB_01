-- =====================================
-- ASSISTANT MEMORY
-- Conversation history and saved analyses.
-- Every row is owned by one user; RLS limits access to the owner.
-- =====================================

create table if not exists public.conversations (
    id uuid primary key default gen_random_uuid(),

    owner_id uuid not null
        references auth.users(id)
        on delete cascade,

    title text not null default 'New conversation'
        check (char_length(title) between 1 and 200),

    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.conversation_messages (
    id uuid primary key default gen_random_uuid(),

    conversation_id uuid not null
        references public.conversations(id)
        on delete cascade,

    owner_id uuid not null
        references auth.users(id)
        on delete cascade,

    role text not null
        check (role in ('user', 'assistant')),

    content text not null
        check (char_length(content) between 1 and 20000),

    -- chat | rag | history | csv | ocr | vision
    route text,

    -- provider, model and small structured extras; never raw files
    metadata jsonb not null default '{}'::jsonb,

    created_at timestamptz not null default now()
);

create table if not exists public.saved_analyses (
    id uuid primary key default gen_random_uuid(),

    owner_id uuid not null
        references auth.users(id)
        on delete cascade,

    conversation_id uuid
        references public.conversations(id)
        on delete set null,

    document_id uuid
        references public.documents(id)
        on delete set null,

    kind text not null
        check (kind in ('csv', 'vision', 'ocr', 'chat', 'rag')),

    title text not null
        check (char_length(title) between 1 and 200),

    question text,

    result jsonb not null,

    created_at timestamptz not null default now()
);

create index if not exists conversations_owner_updated_idx
    on public.conversations(owner_id, updated_at desc);

create index if not exists conversation_messages_conversation_idx
    on public.conversation_messages(conversation_id, created_at);

create index if not exists conversation_messages_owner_idx
    on public.conversation_messages(owner_id);

create index if not exists saved_analyses_owner_created_idx
    on public.saved_analyses(owner_id, created_at desc);


-- =====================================
-- ROW LEVEL SECURITY
-- =====================================

alter table public.conversations enable row level security;
alter table public.conversation_messages enable row level security;
alter table public.saved_analyses enable row level security;


-- conversations

create policy "conversation_owner_select"
on public.conversations
for select
to authenticated
using ((select auth.uid()) = owner_id);

create policy "conversation_owner_insert"
on public.conversations
for insert
to authenticated
with check ((select auth.uid()) = owner_id);

create policy "conversation_owner_update"
on public.conversations
for update
to authenticated
using ((select auth.uid()) = owner_id)
with check ((select auth.uid()) = owner_id);

create policy "conversation_owner_delete"
on public.conversations
for delete
to authenticated
using ((select auth.uid()) = owner_id);


-- conversation messages
-- Inserts must also point at a conversation the user owns, so a user
-- cannot write messages into someone else's conversation.

create policy "conversation_message_owner_select"
on public.conversation_messages
for select
to authenticated
using ((select auth.uid()) = owner_id);

create policy "conversation_message_owner_insert"
on public.conversation_messages
for insert
to authenticated
with check (
    (select auth.uid()) = owner_id
    and exists (
        select 1
        from public.conversations c
        where c.id = conversation_id
          and c.owner_id = (select auth.uid())
    )
);

create policy "conversation_message_owner_delete"
on public.conversation_messages
for delete
to authenticated
using ((select auth.uid()) = owner_id);


-- saved analyses
-- Linked conversation/document must belong to the same user.

create policy "saved_analysis_owner_select"
on public.saved_analyses
for select
to authenticated
using ((select auth.uid()) = owner_id);

create policy "saved_analysis_owner_insert"
on public.saved_analyses
for insert
to authenticated
with check (
    (select auth.uid()) = owner_id
    and (
        conversation_id is null
        or exists (
            select 1
            from public.conversations c
            where c.id = conversation_id
              and c.owner_id = (select auth.uid())
        )
    )
    and (
        document_id is null
        or exists (
            select 1
            from public.documents d
            where d.id = document_id
              and d.owner_id = (select auth.uid())
        )
    )
);

create policy "saved_analysis_owner_delete"
on public.saved_analyses
for delete
to authenticated
using ((select auth.uid()) = owner_id);
