begin;

create table public.ai_daily_usage (
  user_id uuid not null references auth.users (id) on delete cascade,
  usage_date date not null,
  kind text not null check (kind in ('generation', 'photo_analysis')),
  call_count integer not null check (call_count >= 1),
  primary key (user_id, usage_date, kind)
);

alter table public.ai_daily_usage enable row level security;
revoke all on table public.ai_daily_usage from public, anon, authenticated, service_role;
grant select, insert, update on table public.ai_daily_usage to service_role;

create function public.nook_consume_ai_call(
  p_user_id uuid, p_usage_date date, p_kind text, p_limit integer)
returns boolean
language plpgsql
security invoker
set search_path = ''
as $$
begin
  if p_limit is null or p_limit <= 0 then
    return false;
  end if;

  insert into public.ai_daily_usage as u (user_id, usage_date, kind, call_count)
  values (p_user_id, p_usage_date, p_kind, 1)
  on conflict (user_id, usage_date, kind)
  do update set call_count = u.call_count + 1
   where u.call_count < p_limit;

  return found;
end;
$$;

revoke all on function public.nook_consume_ai_call(uuid, date, text, integer) from public, anon, authenticated;
grant execute on function public.nook_consume_ai_call(uuid, date, text, integer) to service_role;

commit;
