-- Hiring app schema (PostgreSQL 15+ / Supabase).
-- The ETL pipeline loads into these tables, and the Next.js app reads and writes them.
-- Safe to run more than once.

create table if not exists departments (
  id serial primary key,
  name text not null unique
);

create table if not exists locations (
  id serial primary key,
  name text not null unique
);

create table if not exists team_members (
  id serial primary key,
  full_name text not null,
  email text not null unique,
  role text not null default 'interviewer'
    check (role in ('admin', 'recruiter', 'hiring_manager', 'interviewer')),
  title text,
  auth_user_id uuid unique,             -- links to Supabase auth.users when the person signs in
  created_at timestamptz not null default now()
);

create table if not exists sources (
  id serial primary key,
  name text not null unique,
  category text not null default 'other'
    check (category in ('job_board', 'referral', 'agency', 'career_site', 'social', 'community_partner', 'other'))
);

create table if not exists pipeline_stages (
  key text primary key,
  label text not null,
  sort_order int not null unique,
  is_terminal boolean not null default false
);

insert into pipeline_stages (key, label, sort_order, is_terminal) values
  ('applied',   'Applied',            1, false),
  ('screen',    'Phone screen',       2, false),
  ('hm_review', 'Hiring manager review', 3, false),
  ('interview', 'Interview',          4, false),
  ('offer',     'Offer',              5, false),
  ('hired',     'Hired',              6, true)
on conflict (key) do update set label = excluded.label, sort_order = excluded.sort_order,
  is_terminal = excluded.is_terminal;

create table if not exists jobs (
  id serial primary key,
  code text not null unique,            -- requisition ID from the old system, e.g. REQ-2026-014
  title text not null,
  department_id int references departments(id),
  location_id int references locations(id),
  employment_type text not null default 'full_time'
    check (employment_type in ('full_time', 'part_time', 'casual', 'contract', 'temporary')),
  status text not null default 'open'
    check (status in ('draft', 'open', 'on_hold', 'filled', 'closed')),
  openings int not null default 1 check (openings > 0),
  hiring_manager_id int references team_members(id),
  recruiter_id int references team_members(id),
  salary_min numeric(10, 2),
  salary_max numeric(10, 2),
  description text,
  skills text[] not null default '{}',
  opened_at date,
  target_fill_date date,
  closed_at date,
  created_at timestamptz not null default now(),
  check (salary_min is null or salary_max is null or salary_min <= salary_max)
);

create table if not exists candidates (
  id serial primary key,
  first_name text not null,
  last_name text not null,
  email text unique,
  phone text,
  city text,
  current_title text,
  current_company text,
  linkedin_url text,
  years_experience numeric(4, 1),
  skills text[] not null default '{}',
  created_at timestamptz not null default now(),
  check (email is not null or phone is not null)
);

create table if not exists applications (
  id serial primary key,
  candidate_id int not null references candidates(id) on delete cascade,
  job_id int not null references jobs(id) on delete cascade,
  source_id int references sources(id),
  stage text not null default 'applied' references pipeline_stages(key),
  status text not null default 'active'
    check (status in ('active', 'hired', 'rejected', 'withdrawn')),
  match_score int check (match_score between 0 and 100),
  applied_at timestamptz not null default now(),
  stage_changed_at timestamptz not null default now(),
  rejected_reason text,
  owner_id int references team_members(id),
  unique (candidate_id, job_id)
);

create table if not exists stage_events (
  id bigserial primary key,
  application_id int not null references applications(id) on delete cascade,
  from_stage text references pipeline_stages(key),
  to_stage text not null,                -- a stage key, or 'rejected' / 'withdrawn'
  changed_at timestamptz not null default now(),
  changed_by int references team_members(id),
  note text
);

-- The swipe review: right advances, left rejects, up flags for a second look.
create table if not exists swipe_decisions (
  id bigserial primary key,
  application_id int not null references applications(id) on delete cascade,
  reviewer_id int not null references team_members(id),
  direction text not null check (direction in ('right', 'left', 'up')),
  decided_at timestamptz not null default now(),
  unique (application_id, reviewer_id)
);

create table if not exists interviews (
  id serial primary key,
  application_id int not null references applications(id) on delete cascade,
  interviewer_id int references team_members(id),
  kind text not null default 'video' check (kind in ('phone_screen', 'video', 'onsite', 'panel')),
  scheduled_at timestamptz not null,
  duration_min int not null default 45 check (duration_min between 10 and 480),
  status text not null default 'scheduled'
    check (status in ('scheduled', 'completed', 'cancelled', 'no_show')),
  location text
);

create table if not exists scorecards (
  id serial primary key,
  interview_id int not null unique references interviews(id) on delete cascade,
  overall int not null check (overall between 1 and 4),
  recommendation text not null check (recommendation in ('strong_yes', 'yes', 'no', 'strong_no')),
  ratings jsonb not null default '{}',
  notes text,
  submitted_at timestamptz not null default now()
);

create table if not exists offers (
  id serial primary key,
  application_id int not null references applications(id) on delete cascade,
  salary numeric(10, 2),
  start_date date,
  status text not null default 'draft'
    check (status in ('draft', 'pending_approval', 'sent', 'accepted', 'declined', 'rescinded')),
  created_at timestamptz not null default now(),
  sent_at timestamptz,
  responded_at timestamptz
);

create table if not exists notes (
  id serial primary key,
  candidate_id int not null references candidates(id) on delete cascade,
  application_id int references applications(id) on delete set null,
  author_id int references team_members(id),
  body text not null check (length(body) between 1 and 5000),
  created_at timestamptz not null default now()
);

-- Employee records from the HRIS, linked back to the candidate they were hired from.
create table if not exists employees (
  id serial primary key,
  employee_number text not null unique,
  candidate_id int references candidates(id) on delete set null,
  full_name text not null,
  email text,
  department_id int references departments(id),
  hire_date date not null,
  termination_date date,
  termination_reason text,
  check (termination_date is null or termination_date >= hire_date)
);

create index if not exists applications_job_stage on applications (job_id, stage);
create index if not exists applications_candidate on applications (candidate_id);
create index if not exists stage_events_app on stage_events (application_id, changed_at);
create index if not exists interviews_time on interviews (scheduled_at);
create index if not exists employees_candidate on employees (candidate_id);
