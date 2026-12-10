begin;

create table if not exists public.ramjobs_workspace (
    owner_id uuid primary key references auth.users(id) on delete cascade,
    revision bigint not null default 0 check (revision >= 0),
    payload jsonb not null check (jsonb_typeof(payload) = 'object')
);
alter table public.ramjobs_workspace enable row level security;
alter table public.ramjobs_workspace force row level security;
revoke all on public.ramjobs_workspace from public, anon, authenticated;
grant select, insert, update on public.ramjobs_workspace to authenticated;
drop policy if exists "Authenticated owner workspace" on public.ramjobs_workspace;
create policy "Authenticated owner workspace" on public.ramjobs_workspace
    for all to authenticated
    using ((select auth.uid()) = owner_id)
    with check ((select auth.uid()) = owner_id);

commit;
