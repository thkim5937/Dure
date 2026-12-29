begin;

create unique index nook_collab_contents_one_selected_idea
  on public.collab_contents (collab_request_id)
  where content_type = 'collab_idea' and is_selected;

create function public.nook_select_collab_idea(
  p_request_id bigint,
  p_idea_id bigint
)
returns jsonb
language plpgsql
security invoker
set search_path to ''
as $function$
declare
  v_row public.collab_contents%rowtype;
begin
  perform 1 from public.collab_requests where id = p_request_id for update;
  if not found then
    return jsonb_build_object('result', 'not_found');
  end if;

  perform 1 from public.collab_contents
   where id = p_idea_id
     and collab_request_id = p_request_id
     and content_type = 'collab_idea';
  if not found then
    return jsonb_build_object('result', 'not_found');
  end if;

  update public.collab_contents
     set is_selected = false
   where collab_request_id = p_request_id
     and content_type = 'collab_idea'
     and is_selected
     and id <> p_idea_id;

  update public.collab_contents
     set is_selected = true
   where id = p_idea_id
  returning * into v_row;

  return jsonb_build_object(
    'result', 'ok',
    'id', v_row.id,
    'collab_request_id', v_row.collab_request_id,
    'title', v_row.title,
    'idea_text', v_row.idea_text,
    'is_selected', v_row.is_selected
  );
end;
$function$;

revoke all on function public.nook_select_collab_idea(bigint, bigint)
  from public, anon, authenticated;
grant execute on function public.nook_select_collab_idea(bigint, bigint)
  to service_role;

commit;
