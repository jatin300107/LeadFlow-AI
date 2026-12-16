create table if not exists leads (
  id bigint generated always as identity primary key,
  contact_id text not null unique,
  stage text not null default 'New' check (stage in ('New', 'Engaged', 'Booked')),
  first_message text,
  last_message text,
  last_reply text,
  booking_details text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists processed_messages (
  message_sid text primary key,
  created_at timestamptz not null default now()
);