-- Recruiting metrics as SQL views. The dashboard and reports read these directly.

-- How far each application got (rejected/withdrawn ones count up to the stage they reached).
create or replace view v_application_reach as
select a.id as application_id, a.job_id, a.source_id, a.status,
       greatest(
         coalesce((select max(ps.sort_order) from stage_events se
                   join pipeline_stages ps on ps.key = se.to_stage
                   where se.application_id = a.id), 1),
         (select sort_order from pipeline_stages where key = a.stage)
       ) as reached_order
from applications a;

-- Funnel: how many applications reached each stage, overall and per job.
create or replace view v_funnel as
select r.job_id, ps.key as stage, ps.label, ps.sort_order,
       count(*) filter (where r.reached_order >= ps.sort_order) as reached
from v_application_reach r
cross join pipeline_stages ps
group by r.job_id, ps.key, ps.label, ps.sort_order;

-- Time to fill: days from the job opening to the first hire, per job.
create or replace view v_time_to_fill as
select j.id as job_id, j.code, j.title, d.name as department, j.opened_at,
       min(se.changed_at)::date as filled_on,
       (min(se.changed_at)::date - j.opened_at) as days_to_fill
from jobs j
left join departments d on d.id = j.department_id
join applications a on a.job_id = j.id and a.status = 'hired'
join stage_events se on se.application_id = a.id and se.to_stage = 'hired'
where j.opened_at is not null
group by j.id, j.code, j.title, d.name, j.opened_at;

-- Time to hire: days from application to hire, per hired application.
create or replace view v_time_to_hire as
select a.id as application_id, a.job_id, a.source_id,
       (min(se.changed_at)::date - a.applied_at::date) as days_to_hire
from applications a
join stage_events se on se.application_id = a.id and se.to_stage = 'hired'
where a.status = 'hired'
group by a.id, a.job_id, a.source_id, a.applied_at;

-- Source quality: volume, how far candidates get, and whether hires stay 90 days.
create or replace view v_source_quality as
with reach as (
  select source_id,
         count(*) as applications,
         count(*) filter (where reached_order >= 4) as interviewed,
         count(*) filter (where reached_order >= 5) as offered,
         count(*) filter (where status = 'hired') as hired
  from v_application_reach group by source_id
),
retention as (
  select a.source_id,
         count(*) filter (where e.hire_date <= current_date - 90) as hires_90_days_ago,
         count(*) filter (where e.hire_date <= current_date - 90
                          and (e.termination_date is null or e.termination_date > e.hire_date + 90)) as stayed_90
  from applications a
  join employees e on e.candidate_id = a.candidate_id
  where a.status = 'hired'
  group by a.source_id
)
select s.id as source_id, s.name as source, s.category,
       coalesce(r.applications, 0) as applications,
       coalesce(r.interviewed, 0) as interviewed,
       coalesce(r.offered, 0) as offered,
       coalesce(r.hired, 0) as hired,
       round(100.0 * coalesce(r.hired, 0) / nullif(r.applications, 0), 1) as hire_rate_pct,
       round(100.0 * t.stayed_90 / nullif(t.hires_90_days_ago, 0), 1) as retention_90_pct
from sources s
left join reach r on r.source_id = s.id
left join retention t on t.source_id = s.id;

-- Offer acceptance by month.
create or replace view v_offer_acceptance as
select date_trunc('month', coalesce(responded_at, sent_at))::date as month,
       count(*) filter (where status = 'accepted') as accepted,
       count(*) filter (where status = 'declined') as declined,
       round(100.0 * count(*) filter (where status = 'accepted')
             / nullif(count(*) filter (where status in ('accepted', 'declined')), 0), 1) as acceptance_pct
from offers
where status in ('accepted', 'declined')
group by 1;

-- Swipe review throughput per reviewer.
create or replace view v_reviewer_throughput as
select t.id as reviewer_id, t.full_name,
       count(sd.*) as decisions,
       count(*) filter (where sd.direction = 'right') as advanced,
       count(*) filter (where sd.direction = 'left') as rejected,
       count(*) filter (where sd.direction = 'up') as flagged,
       max(sd.decided_at) as last_decision_at
from team_members t
join swipe_decisions sd on sd.reviewer_id = t.id
group by t.id, t.full_name;
