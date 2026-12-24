-- Safe to run more than once, on a new or an existing database.
begin;
create schema if not exists wizard_data;
create table if not exists wizard_data.resume_template (
 id uuid primary key default gen_random_uuid(), profile_name text unique not null default 'default',
 personal_info jsonb not null, base_summary text not null, base_skills jsonb not null,
 education jsonb not null, certifications jsonb not null, other_sections jsonb, updated_at timestamptz default now()
);
create table if not exists wizard_data.projects (
 id uuid primary key default gen_random_uuid(), project_name text not null, description text not null,
 impact text, tech_stack text[] not null, project_type text not null check(project_type in ('professional','personal')),
 repo_url text check(repo_url is null or (project_type='personal' and repo_url ~ '^https?://[^[:space:]]+$')),
 company_name text, role_title text, start_date text, end_date text, created_at timestamptz default now()
);
create table if not exists wizard_data.tailoring_sessions (
 id uuid primary key default gen_random_uuid(), thread_id text unique not null, raw_jd_text text not null,
 page_count integer default 1,
 status text check(status in ('analyzing','hitl_1','extracting','hitl_2','drafting','hitl_3','exported')),
 created_at timestamptz default now(), updated_at timestamptz default now()
);
create table if not exists wizard_data.usage_events (
 id uuid primary key default gen_random_uuid(), thread_id text not null references wizard_data.tailoring_sessions(thread_id) on delete cascade,
 stage text not null, model text not null, input_tokens int, cached_tokens int, output_tokens int, thinking_tokens int,
 cost_usd numeric(16,10), created_at timestamptz default now()
);
-- Columns added by later versions.
alter table wizard_data.resume_template add column if not exists password_hash text;
alter table wizard_data.resume_template add column if not exists employment jsonb not null default '{}'::jsonb;
alter table wizard_data.resume_template add column if not exists jobs jsonb not null default '[]'::jsonb;
alter table wizard_data.projects add column if not exists owner_id uuid references wizard_data.resume_template(id) on delete set null;
alter table wizard_data.tailoring_sessions add column if not exists profile_id uuid;
alter table wizard_data.tailoring_sessions add column if not exists title text;
alter table wizard_data.tailoring_sessions add column if not exists state jsonb;
update wizard_data.tailoring_sessions set title = left(split_part(raw_jd_text, E'\n', 1), 100) where title is null;
create index if not exists session_profile_idx on wizard_data.tailoring_sessions(profile_id, updated_at desc);
create index if not exists usage_thread_idx on wizard_data.usage_events(thread_id);
-- Private: only a direct database login can reach these tables, never the public web API.
revoke all on schema wizard_data from public, anon, authenticated;
alter table wizard_data.projects enable row level security;
alter table wizard_data.resume_template enable row level security;
alter table wizard_data.tailoring_sessions enable row level security;
alter table wizard_data.usage_events enable row level security;
revoke all on wizard_data.projects, wizard_data.resume_template, wizard_data.tailoring_sessions, wizard_data.usage_events from anon, authenticated;
commit;
