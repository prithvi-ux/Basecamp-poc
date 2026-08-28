-- Basecamp reporting pipeline: raw data schema
-- Run this once in Supabase Dashboard -> SQL Editor.

-- Single source of truth for who may sign in to the dashboard. Google OAuth
-- alone would let any prodbrew.com account authenticate (the app is set up
-- as Internal, org-wide) -- this table is the actual allow-list, checked by
-- both the Next.js login gate and the Flask API on every request.
create table if not exists allowed_users (
  email text primary key,
  added_at timestamptz not null default now()
);
alter table allowed_users enable row level security;

create table if not exists people (
  id bigint primary key,
  name text not null,
  email_address text,
  title text,
  avatar_url text,
  company_name text,
  created_at timestamptz,
  updated_at timestamptz,
  synced_at timestamptz not null default now()
);

create table if not exists projects (
  id bigint primary key,
  name text not null,
  description text,
  status text,
  app_url text,
  created_at timestamptz,
  updated_at timestamptz,
  synced_at timestamptz not null default now()
);

create table if not exists card_tables (
  id bigint primary key,
  project_id bigint not null references projects(id) on delete cascade,
  title text not null,
  app_url text,
  synced_at timestamptz not null default now()
);

create table if not exists card_columns (
  id bigint primary key,
  card_table_id bigint not null references card_tables(id) on delete cascade,
  title text not null,
  type text,
  position int,
  synced_at timestamptz not null default now()
);

create table if not exists cards (
  id bigint primary key,
  card_table_id bigint not null references card_tables(id) on delete cascade,
  project_id bigint not null references projects(id) on delete cascade,
  column_id bigint references card_columns(id) on delete set null,
  title text not null,
  content text,
  status text,
  completed boolean not null default false,
  due_on date,
  position int,
  app_url text,
  creator_id bigint references people(id),
  created_at timestamptz,
  updated_at timestamptz,
  synced_at timestamptz not null default now()
);

create table if not exists card_assignees (
  card_id bigint not null references cards(id) on delete cascade,
  person_id bigint not null references people(id) on delete cascade,
  primary key (card_id, person_id)
);

create table if not exists comments (
  id bigint primary key,
  card_id bigint not null references cards(id) on delete cascade,
  author_id bigint references people(id),
  content text,
  created_at timestamptz,
  updated_at timestamptz,
  synced_at timestamptz not null default now()
);

-- Attachments come embedded in a card's `description_attachments` or a
-- comment's `content_attachments` arrays -- no separate Basecamp API call.
create table if not exists attachments (
  id bigserial primary key,
  card_id bigint references cards(id) on delete cascade,
  comment_id bigint references comments(id) on delete cascade,
  source text not null check (source in ('description', 'comment')),
  filename text,
  content_type text,
  url text,
  byte_size bigint,
  synced_at timestamptz not null default now(),
  constraint attachments_parent_check check (card_id is not null or comment_id is not null)
);

-- Native Basecamp Timesheet entries (GET /reports/timesheet.json).
-- project_id/card_id are plain ids, not FKs: an entry can be logged against
-- an archived project or a non-card recording (message, to-do, the project
-- itself), so we can't guarantee the referenced row already exists locally.
create table if not exists time_entries (
  id bigint primary key,
  project_id bigint,
  card_id bigint,
  person_id bigint references people(id),
  hours numeric(6, 2) not null,
  entry_date date not null,
  description text,
  created_at timestamptz,
  updated_at timestamptz,
  synced_at timestamptz not null default now()
);

create table if not exists sync_runs (
  id bigserial primary key,
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  status text not null default 'running',
  projects_synced int not null default 0,
  cards_synced int not null default 0,
  comments_synced int not null default 0,
  time_entries_synced int not null default 0,
  error text
);

create index if not exists idx_cards_project_id on cards (project_id);
create index if not exists idx_cards_column_id on cards (column_id);
create index if not exists idx_card_columns_table_id on card_columns (card_table_id);
create index if not exists idx_card_tables_project_id on card_tables (project_id);
create index if not exists idx_comments_card_id on comments (card_id);
create index if not exists idx_attachments_card_id on attachments (card_id);
create index if not exists idx_attachments_comment_id on attachments (comment_id);
create index if not exists idx_time_entries_person_id on time_entries (person_id);
create index if not exists idx_time_entries_card_id on time_entries (card_id);
create index if not exists idx_time_entries_project_date on time_entries (project_id, entry_date);
create index if not exists idx_card_assignees_person_id on card_assignees (person_id);

-- Lock every table down from the public/anon API key by default.
-- The Flask backend talks to Supabase with the sb_secret_ key, which
-- bypasses RLS entirely -- so this only blocks the publishable/anon key
-- (used by a future frontend) from reading this data directly, with no
-- policies defined. Add explicit policies later if the Next.js app ends up
-- querying Supabase directly instead of going through Flask.
alter table people enable row level security;
alter table projects enable row level security;
alter table card_tables enable row level security;
alter table card_columns enable row level security;
alter table cards enable row level security;
alter table card_assignees enable row level security;
alter table comments enable row level security;
alter table attachments enable row level security;
alter table time_entries enable row level security;
alter table sync_runs enable row level security;
