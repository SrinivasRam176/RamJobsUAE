-- Optional preparation for a future Supabase Auth-backed tracker.
begin;

create table if not exists public.applications (
    user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
    canonical_url text not null,
    listing_url text not null,
    title text not null,
    company text not null default '',
    location text not null default '',
    description text not null default '',
    source text not null default '',
    status text not null default 'New' check (
        status in ('New','Shortlisted','Applied','Interview','Offer','Rejected','Skipped','Withdrawn')
    ),
    notes text not null default '',
    applied_at timestamptz,
    status_updated_at timestamptz,
    created_at timestamptz not null default now(),
    primary key (user_id, canonical_url)
);

alter table public.applications enable row level security;
revoke all on public.applications from public, anon, authenticated;
grant select, insert, update, delete on public.applications to authenticated;

drop policy if exists "Owner manages applications" on public.applications;
create policy "Owner manages applications" on public.applications
    for all to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

commit;
