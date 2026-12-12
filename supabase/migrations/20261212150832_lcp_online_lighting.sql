-- Additive opt-in lighting API. No changes to existing LCP tables, roles, push, or sensor workers.
begin;
create schema lcp_lighting;
revoke all on schema lcp_lighting from public, anon, authenticated;
grant usage on schema lcp_lighting to authenticated;
create table lcp_lighting.gateways(
 id uuid primary key, owner_id uuid not null, secret_hash bytea not null,
 last_seen timestamptz, enabled boolean not null default true, created_at timestamptz not null default now()
);
create index lcp_lights_gateway_owner_idx on lcp_lighting.gateways(owner_id);
create table lcp_lighting.devices(
 gateway_id uuid not null references lcp_lighting.gateways(id), device_id text not null check(device_id ~ '^0x[0-9a-f]{16}$'),
 name text not null check(char_length(name) between 1 and 80), state text not null check(state in ('ON','OFF','UNKNOWN')),
 available boolean not null default false, enabled boolean not null default true, reported_at timestamptz not null default now(),
 primary key(gateway_id, device_id)
);
create table lcp_lighting.commands(
 id uuid primary key default gen_random_uuid(), gateway_id uuid not null, device_id text not null,
 requested_by uuid not null, desired text not null check(desired in ('ON','OFF')),
 status text not null default 'pending' check(status in ('pending','claimed','applied','failed','expired')),
 created_at timestamptz not null default now(), expires_at timestamptz not null,
 claimed_at timestamptz, completed_at timestamptz,
 foreign key(gateway_id,device_id) references lcp_lighting.devices(gateway_id,device_id),
 check(expires_at>created_at and expires_at<=created_at+interval '30 seconds')
);
create index lcp_lights_claim_idx on lcp_lighting.commands(gateway_id,status,created_at) where status in('pending','claimed');
create index lcp_lights_commands_device_idx on lcp_lighting.commands(gateway_id,device_id,created_at desc);
alter table lcp_lighting.gateways enable row level security;
alter table lcp_lighting.devices enable row level security;
alter table lcp_lighting.commands enable row level security;
revoke all on all tables in schema lcp_lighting from public, anon, authenticated;

create function lcp_lighting.require_admin() returns uuid
language plpgsql stable security definer set search_path='' as $$
declare uid uuid:=auth.uid();
begin
 if uid is null or not exists(select 1 from public.lcp_members where user_id=uid and role='admin') then
  raise exception 'Geen toegang tot lichtbeheer.' using errcode='42501';
 end if;
 return uid;
end $$;
create function lcp_lighting.require_gateway(p_gateway uuid,p_secret text) returns uuid
language plpgsql security definer set search_path='' as $$
declare uid uuid:=lcp_lighting.require_admin();
begin
 if p_secret is null or p_secret !~ '^[a-f0-9]{64}$' or not exists(select 1 from lcp_lighting.gateways
   where id=p_gateway and owner_id=uid and enabled and secret_hash=pg_catalog.sha256(pg_catalog.convert_to(p_secret,'UTF8'))) then
  raise exception 'Ongeldige of uitgeschakelde ontvanger.' using errcode='42501';
 end if;
 -- Serialize gateway operations including revoke, request and claim.
 perform 1 from lcp_lighting.gateways where id=p_gateway and owner_id=uid and enabled
   and secret_hash=pg_catalog.sha256(pg_catalog.convert_to(p_secret,'UTF8')) for update;
 if not found then raise exception 'Ontvanger uitgeschakeld.' using errcode='42501'; end if;
 return uid;
end $$;
create function lcp_lighting.register(p_gateway uuid,p_secret text) returns boolean
language plpgsql security definer set search_path='' as $$
declare uid uuid:=lcp_lighting.require_admin();
begin
 if p_gateway is null or p_secret is null or p_secret !~ '^[a-f0-9]{64}$' then
  raise exception 'Ongeldige registratie.' using errcode='22023';
 end if;
 insert into lcp_lighting.gateways(id,owner_id,secret_hash)
 values(p_gateway,uid,pg_catalog.sha256(pg_catalog.convert_to(p_secret,'UTF8'))) on conflict(id) do nothing;
 perform lcp_lighting.require_gateway(p_gateway,p_secret);
 return true;
end $$;
create function lcp_lighting.exchange(p_gateway uuid,p_secret text,p_devices jsonb,p_claim boolean) returns jsonb
language plpgsql security definer set search_path='' as $$
declare item jsonb; cmd lcp_lighting.commands; now_at timestamptz:=clock_timestamp(); seen_ids text[]:=array[]::text[];
begin
 perform lcp_lighting.require_gateway(p_gateway,p_secret);
 now_at:=clock_timestamp();
 if p_devices is null or jsonb_typeof(p_devices)<>'array' then raise exception 'Ongeldige apparatenlijst.' using errcode='22023'; end if;
 if jsonb_array_length(p_devices)>3 then raise exception 'Maximaal drie lichtgroepen.' using errcode='22023'; end if;
 for item in select value from jsonb_array_elements(p_devices) loop
  if jsonb_typeof(item)<>'object' or coalesce(item->>'id','') !~ '^0x[0-9a-f]{16}$'
    or coalesce(char_length(item->>'name'),0) not between 1 and 80 or coalesce(item->>'state','') not in('ON','OFF','UNKNOWN')
    or jsonb_typeof(item->'available') is distinct from 'boolean' or (item->>'id')=any(seen_ids)
   then raise exception 'Ongeldige lichtgroep.' using errcode='22023'; end if;
  seen_ids:=array_append(seen_ids,item->>'id');
  insert into lcp_lighting.devices(gateway_id,device_id,name,state,available,enabled,reported_at)
  values(p_gateway,item->>'id',item->>'name',item->>'state',(item->>'available')::boolean and item->>'state'<>'UNKNOWN',true,now_at)
  on conflict(gateway_id,device_id) do update set name=excluded.name,state=excluded.state,available=excluded.available,enabled=true,reported_at=excluded.reported_at;
 end loop;
 update lcp_lighting.devices set enabled=false,available=false where gateway_id=p_gateway and not(device_id=any(seen_ids)) and enabled;
 update lcp_lighting.gateways set last_seen=now_at where id=p_gateway;
 update lcp_lighting.commands c set status='expired',completed_at=now_at
 where c.gateway_id=p_gateway and c.status in('pending','claimed') and (c.expires_at<=now_at or not exists(
  select 1 from lcp_lighting.devices d where d.gateway_id=p_gateway and d.device_id=c.device_id and d.enabled));
 if p_claim is true then
  select c.* into cmd from lcp_lighting.commands c join lcp_lighting.devices d on d.gateway_id=c.gateway_id and d.device_id=c.device_id
  where c.gateway_id=p_gateway and c.status='pending' and c.expires_at>now_at+interval '8 seconds' and d.enabled and d.available
  order by c.created_at for update of c skip locked limit 1;
  if found then
   update lcp_lighting.commands set status='claimed',claimed_at=now_at where id=cmd.id;
   return jsonb_build_object('command',jsonb_build_object('id',cmd.id,'device_id',cmd.device_id,'desired',cmd.desired,
    'expires_at',cmd.expires_at,'remaining_ms',floor(extract(epoch from (cmd.expires_at-now_at))*1000)));
  end if;
 end if;
 return jsonb_build_object('command',null);
end $$;
create function lcp_lighting.complete(p_gateway uuid,p_secret text,p_id uuid,p_confirmed text) returns boolean
language plpgsql security definer set search_path='' as $$
declare cmd lcp_lighting.commands; stamp timestamptz:=clock_timestamp();
begin
 perform lcp_lighting.require_gateway(p_gateway,p_secret);
 stamp:=clock_timestamp();
 if p_confirmed is null or p_confirmed not in('ON','OFF','UNKNOWN') then raise exception 'Ongeldige bevestiging.' using errcode='22023'; end if;
 select * into cmd from lcp_lighting.commands where id=p_id and gateway_id=p_gateway for update;
 if not found or cmd.status<>'claimed' then return false; end if;
 if cmd.expires_at<=stamp then update lcp_lighting.commands set status='expired',completed_at=stamp where id=p_id;return false;end if;
 update lcp_lighting.commands set status=case when p_confirmed=cmd.desired then 'applied' else 'failed' end,completed_at=stamp where id=p_id;
 -- The next signed gateway heartbeat reports actual observed state independently.
 return p_confirmed=cmd.desired;
end $$;
create function lcp_lighting.dashboard() returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare uid uuid:=lcp_lighting.require_admin(); data jsonb;
begin
 select coalesce(jsonb_agg(jsonb_build_object('id',g.id,'online',coalesce(g.enabled and g.last_seen>statement_timestamp()-interval '15 seconds',false),
  'enabled',g.enabled,'last_seen',g.last_seen,'devices',coalesce((
   select jsonb_agg(jsonb_build_object('id',d.device_id,'name',d.name,'state',d.state,'available',coalesce(d.available and g.enabled and g.last_seen>statement_timestamp()-interval '15 seconds' and d.reported_at>statement_timestamp()-interval '15 seconds',false),
    'latest',coalesce((select jsonb_build_object('id',c.id,'desired',c.desired,'status',case when c.status in('pending','claimed') and c.expires_at<=statement_timestamp() then 'expired' else c.status end)
     from lcp_lighting.commands c where c.gateway_id=g.id and c.device_id=d.device_id order by c.created_at desc limit 1),'null'::jsonb)) order by d.name,d.device_id)
    from lcp_lighting.devices d where d.gateway_id=g.id and d.enabled),'[]'::jsonb)) order by g.created_at),'[]'::jsonb)
 into data from lcp_lighting.gateways g where g.owner_id=uid;
 return data;
end $$;
create function lcp_lighting.request(p_gateway uuid,p_device text,p_desired text) returns uuid
language plpgsql security definer set search_path='' as $$
declare uid uuid:=lcp_lighting.require_admin(); cmd uuid; stamp timestamptz:=clock_timestamp(); g lcp_lighting.gateways; d lcp_lighting.devices;
begin
 if p_desired is null or p_desired not in('ON','OFF') or p_device is null or p_device !~ '^0x[0-9a-f]{16}$' then raise exception 'Ongeldige lichtopdracht.' using errcode='22023'; end if;
 select * into g from lcp_lighting.gateways where id=p_gateway and owner_id=uid for update;
 stamp:=clock_timestamp();
 if not found or not g.enabled or g.last_seen is null or g.last_seen<=stamp-interval '15 seconds' then raise exception 'Ontvanger offline.' using errcode='55000'; end if;
 select * into d from lcp_lighting.devices where gateway_id=p_gateway and device_id=p_device and enabled and available and reported_at>stamp-interval '15 seconds';
 if not found then raise exception 'Lichtgroep niet beschikbaar.' using errcode='55000';end if;
 if exists(select 1 from lcp_lighting.commands where gateway_id=p_gateway and device_id=p_device and status in('pending','claimed') and expires_at>stamp) then
  raise exception 'Er loopt al een lichtopdracht.' using errcode='55000';end if;
 insert into lcp_lighting.commands(gateway_id,device_id,requested_by,desired,created_at,expires_at)
 values(p_gateway,p_device,uid,p_desired,stamp,stamp+interval '25 seconds') returning id into cmd;
 return cmd;
end $$;
create function lcp_lighting.revoke_gateway(p_gateway uuid) returns boolean
language plpgsql security definer set search_path='' as $$
declare uid uuid:=lcp_lighting.require_admin();
begin
 update lcp_lighting.gateways set enabled=false where id=p_gateway and owner_id=uid and enabled;
 return found;
end $$;
-- Private helpers contain all authorization. Public Data API exposes only invoker wrappers.
create function public.lcp_lights_register(p_gateway uuid,p_secret text) returns boolean language sql security invoker set search_path='' as $$select lcp_lighting.register(p_gateway,p_secret)$$;
create function public.lcp_lights_exchange(p_gateway uuid,p_secret text,p_devices jsonb,p_claim boolean) returns jsonb language sql security invoker set search_path='' as $$select lcp_lighting.exchange(p_gateway,p_secret,p_devices,p_claim)$$;
create function public.lcp_lights_complete(p_gateway uuid,p_secret text,p_id uuid,p_confirmed text) returns boolean language sql security invoker set search_path='' as $$select lcp_lighting.complete(p_gateway,p_secret,p_id,p_confirmed)$$;
create function public.lcp_lights_dashboard() returns jsonb language sql security invoker set search_path='' as $$select lcp_lighting.dashboard()$$;
create function public.lcp_lights_request(p_gateway uuid,p_device text,p_desired text) returns uuid language sql security invoker set search_path='' as $$select lcp_lighting.request(p_gateway,p_device,p_desired)$$;
create function public.lcp_lights_revoke(p_gateway uuid) returns boolean language sql security invoker set search_path='' as $$select lcp_lighting.revoke_gateway(p_gateway)$$;
revoke all on all functions in schema lcp_lighting from public, anon, authenticated;
grant execute on function lcp_lighting.register(uuid,text),lcp_lighting.exchange(uuid,text,jsonb,boolean),lcp_lighting.complete(uuid,text,uuid,text),lcp_lighting.dashboard(),lcp_lighting.request(uuid,text,text),lcp_lighting.revoke_gateway(uuid) to authenticated;
revoke all on function public.lcp_lights_register(uuid,text),public.lcp_lights_exchange(uuid,text,jsonb,boolean),public.lcp_lights_complete(uuid,text,uuid,text),public.lcp_lights_dashboard(),public.lcp_lights_request(uuid,text,text),public.lcp_lights_revoke(uuid) from public,anon,authenticated;
grant execute on function public.lcp_lights_register(uuid,text),public.lcp_lights_exchange(uuid,text,jsonb,boolean),public.lcp_lights_complete(uuid,text,uuid,text),public.lcp_lights_dashboard(),public.lcp_lights_request(uuid,text,text),public.lcp_lights_revoke(uuid) to authenticated;
notify pgrst,'reload schema';
commit;
