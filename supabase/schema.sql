-- Таблиці бота заявок (Supabase, організація «Віконця», проєкт vikna-bot)
create table if not exists public.vikna_users (
  id bigint primary key,
  mode text not null default '',
  last_free bigint not null default 0,
  last_search bigint not null default 0
);
create table if not exists public.vikna_masters (
  user_id bigint primary key,
  name text not null,
  city text not null,
  districts text[] not null default '{}',
  district_text text not null default '',
  services text[] not null default '{}',
  service text not null default '',
  contact text not null default '',
  updated_at timestamptz not null default now()
);
-- Доступ лише з функції (service role). Для публічного API — закрито.
alter table public.vikna_users enable row level security;
alter table public.vikna_masters enable row level security;
revoke all on public.vikna_users, public.vikna_masters from anon, authenticated;
create table if not exists public.vikna_strikes (
  chat_id bigint not null,
  user_id bigint not null,
  count int not null default 0,
  updated bigint not null default 0,
  primary key (chat_id, user_id)
);
alter table public.vikna_strikes enable row level security;
revoke all on public.vikna_strikes from anon, authenticated;

-- 2026-12-23: чернетки відповідей у Threads (VinPass) на погодження власником
create table if not exists public.vikna_drafts (
  id bigserial primary key,
  created bigint not null default 0,
  thread_url text not null,
  author text not null default '',
  thread_text text not null default '',
  reply text not null,
  final text not null default '',
  status text not null default 'new',
  posted_url text not null default ''
);
create unique index if not exists vikna_drafts_url on public.vikna_drafts (thread_url);
alter table public.vikna_drafts enable row level security;
revoke all on public.vikna_drafts from anon, authenticated;
