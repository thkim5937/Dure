-- L1-05: DB-08 and P5, only the server writes collab requests
begin;

create unique index nook_collab_requests_pending_pair
  on public.collab_requests (
    least(sender_business_id, receiver_business_id),
    greatest(sender_business_id, receiver_business_id)
  )
  where status = 'pending';

drop policy "Owners can send collab requests" on public.collab_requests;
drop policy "Participants can update collab requests" on public.collab_requests;
drop policy "Senders can delete collab requests" on public.collab_requests;
revoke insert, update, delete on public.collab_requests from authenticated;

commit;
