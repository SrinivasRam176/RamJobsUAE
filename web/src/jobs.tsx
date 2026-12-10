import { useEffect, useState, type FormEvent } from 'react';
import { BriefcaseBusiness, CircleMinus, ExternalLink, Globe2, ListFilter, Plus, RefreshCw, Search, Sparkles, Star } from 'lucide-react';
import { api, submit } from './lib';
import { portalSearchLinks, UAE_LOCATIONS } from './portal-search';
import { refreshFeeds, summarizeRefresh, type RefreshRequest } from './feed-refresh';
import type { Job, JobResults, Registry } from './types';
import { useApi } from './use-api';
import { Button, CompanyMark, Empty, ErrorState, Field, IconButton, LinkButton, Loading, Location, MatchPill, Modal,
  PageHeading, Pagination, Pill, Select, Timeline, type Toast } from './ui';

export function Jobs({hasCv, targetRole, joobleEnabled, revision, refresh, openJob, tailor, sources, notify}:
  {hasCv:boolean; targetRole:string; joobleEnabled:boolean; revision:number; refresh:()=>void; openJob:(job:Job)=>void; tailor:(job:Job)=>void; sources:()=>void; notify:Toast}) {
  const [search, setSearch] = useState('');
  const [roleOverride, setRoleOverride] = useState<string | null>(null);
  const [portalLocation, setPortalLocation] = useState(UAE_LOCATIONS[0]);
  const [searchingPortal, setSearchingPortal] = useState(false);
  const portalRole = roleOverride ?? targetRole.slice(0, 100);
  const [q, setQ] = useState('');
  const [filters, setFilters] = useState<Record<string,string>>({});
  const [page,setPage] = useState(1);
  const [more,setMore] = useState(false);
  const [manual,setManual] = useState(false);
  const [busy,setBusy] = useState('');
  const params = new URLSearchParams({q, page:String(page), ...filters});
  const result = useApi<JobResults>('/api/jobs?'+params, revision);
  const data = result.data;
  useEffect(() => {
    const timeout = setTimeout(() => {setQ(search); setPage(1);}, 250);
    return () => clearTimeout(timeout);
  }, [search]);
  const update = (key:string,value:string) => { setFilters(current=>({...current,[key]:value})); setPage(1); };
  async function action(job:Job, actionName:string) {
    setBusy(job.key);
    try { await submit('/api/job/action',{url:job.url,action:actionName}); notify(
      actionName==='shortlist'?'Added to your shortlist.':actionName==='restore'?'Vacancy restored.':'Vacancy dismissed.'); refresh(); }
    catch(error) { notify((error as Error).message,'error'); }
    finally { setBusy(''); }
  }
  return <div className="page">
    <PageHeading title="Discover jobs" subtitle="Explore public vacancies from UAE employers."
      action={<div className="button-row"><Button icon={Plus} onClick={()=>setManual(true)}>Add vacancy</Button>
        <Button variant="primary" icon={RefreshCw} onClick={sources}>Refresh sources</Button></div>}/>
    <section className="panel search-panel" aria-label="External job boards">
      <form className="form-grid" onSubmit={async event=>{
        event.preventDefault();
        if (searchingPortal || !joobleEnabled || !portalRole.trim()) return;
        setSearchingPortal(true);
        try {
          const result = await submit<{results:number;added:number;existing:number}>(
            '/api/discover/jooble',{keywords:portalRole,location:portalLocation});
          if (result.results) {
            setMore(true); setFilters({source:'Jooble'}); setSearch(''); setQ(''); setPage(1); refresh();
            notify(`${result.added} Jooble vacancies added · ${result.existing} refreshed`);
          } else {
            notify('Jooble returned no UAE vacancies for this search. Try a related title or a broader location.');
          }
        } catch(error) {notify((error as Error).message,'error');}
        finally {setSearchingPortal(false);}
      }}>
        <Field label="Role keywords for job boards"><input value={portalRole} maxLength={100}
          onChange={e=>setRoleOverride(e.target.value)} placeholder="Senior DevOps Engineer"/></Field>
        <Field label="Job board location"><Select value={portalLocation} onChange={e=>setPortalLocation(e.target.value)}>
          {UAE_LOCATIONS.map(location=><option key={location}>{location}</option>)}
        </Select></Field>
        {joobleEnabled && <div className="button-row"><Button type="submit" variant="primary" icon={Search}
          disabled={searchingPortal || !portalRole.trim()}>{searchingPortal?'Searching Jooble…':'Import matching jobs from Jooble'}</Button></div>}
      </form>
      <div className="button-row">
        {portalSearchLinks(portalRole,portalLocation).map(({name,url})=><LinkButton key={name} url={url}>Browse {name}</LinkButton>)}
      </div>
      <p className="muted caption">Open a board to search, then copy an individual vacancy into Add vacancy. Boards with city support use your selected location.</p>
    </section>
    <section className="panel search-panel" aria-label="Job filters" style={{marginTop:12}}>
      <div className="search-box"><Search size={21}/><input value={search} onChange={e=>setSearch(e.target.value)}
        type="search" placeholder="Search roles, companies, or locations" aria-label="Search jobs"/></div>
      <div className="quick-filters">
        <Field label="Location"><Select value={filters.location || ''} onChange={e=>update('location',e.target.value)}>
          <option value="">All locations</option>{['Dubai','Abu Dhabi','Sharjah','Ajman','Fujairah','Ras Al Khaimah','Al Ain'].map(v=><option key={v}>{v}</option>)}
        </Select></Field>
        <Field label="Seniority"><Select value={filters.seniority || ''} onChange={e=>update('seniority',e.target.value)}>
          <option value="">Any seniority</option>{['Entry level','Mid level','Senior','Leadership','Unspecified'].map(v=><option key={v}>{v}</option>)}
        </Select></Field>
        <Field label="Min. advertised AED/month"><Select value={filters.salary || ''} onChange={e=>update('salary',e.target.value)}>
          <option value="">Any salary</option>{[5000,10000,15000,20000,30000,40000].map(v=><option value={v} key={v}>AED {v.toLocaleString()} / month</option>)}
        </Select></Field>
        <Button variant={more ? 'primary' : 'secondary'} icon={ListFilter} aria-expanded={more} onClick={()=>setMore(!more)}>More filters</Button>
      </div>
      {more && <div className="quick-filters advanced">
        <Field label="Industry"><Select value={filters.industry || ''} onChange={e=>update('industry',e.target.value)}>
          <option value="">Any industry</option>{(data?.filters.industry || (filters.industry ? [filters.industry] : [])).map(v=><option key={v}>{v}</option>)}
        </Select></Field>
        <Field label="Source"><Select value={filters.source || ''} onChange={e=>update('source',e.target.value)}>
          <option value="">Any source</option>{['Greenhouse','Lever','SmartRecruiters','Workable','Ashby','LinkedIn','Naukrigulf','Bayt','Indeed','GulfTalent','Jooble','dubizzle','foundit Gulf','Dubai Careers','Manual'].map(v=><option key={v}>{v}</option>)}
        </Select></Field>
        <Field label="Overseas eligibility"><Select value={filters.eligibility || ''} onChange={e=>update('eligibility',e.target.value)}>
          <option value="">Any eligibility</option>{['Explicitly open','Restricted','Unstated'].map(v=><option key={v}>{v}</option>)}
        </Select></Field>
        <Field label="My years of experience"><input type="number" min="0" max="60" placeholder="Any" value={filters.years || ''} onChange={e=>update('years',e.target.value)}/></Field>
        <Field label="Visibility"><Select value={filters.listing || 'active'} onChange={e=>update('listing',e.target.value)}>
          <option value="active">Active</option><option value="dismissed">Dismissed</option><option value="all">All saved</option>
        </Select></Field>
        <Button variant="ghost" onClick={()=>{setSearch('');setQ('');setFilters({});setPage(1);}}>Clear filters</Button>
      </div>}
    </section>
    <div className="results-heading"><h2>{data ? `${data.total.toLocaleString()} ${data.total===1?'vacancy':'vacancies'}` : 'Vacancies'}</h2>
      <span>{hasCv ? 'Ranked by CV match' : 'Add a CV for match scores'}</span></div>
    {result.error ? <ErrorState message={result.error} retry={refresh}/> : !data ? <Loading cards={6}/> : !data.total ?
      <div className="panel"><Empty title="No vacancies match this view" text="Try different filters, add a vacancy, or refresh a public feed.">
        <Button variant="primary" onClick={sources}>Choose feeds</Button></Empty></div> :
      <><div className="job-grid">{data.items.map(job => <article key={job.key} className="panel job-card">
        <div className="job-card-top"><CompanyMark company={job.company} size="large"/><MatchPill score={job.match.score} hasCv={hasCv}/></div>
        <button type="button" className="job-title-link" onClick={()=>openJob(job)}>{job.title}</button>
        <p className="job-company">{job.company || 'Employer unstated'}</p>
        <Location value={job.location}/>
        <div className="job-tags"><Pill>{job.source || 'Saved'}</Pill><Pill color={job.details.eligibility==='Explicitly open'?'green':'slate'}>
          {job.details.eligibility==='Unstated'?'Eligibility unstated':job.details.eligibility}</Pill></div>
        {job.details.salary_evidence && <p className="job-pay">{job.details.salary_evidence}</p>}
        <div className="job-card-actions">
          <Button variant="ghost" icon={Sparkles} onClick={()=>tailor(job)}>Tailor resume</Button>
          <div>{job.hidden ? <IconButton icon={RefreshCw} label="Restore vacancy" disabled={busy===job.key} onClick={()=>action(job,'restore')}/> :
            <><IconButton icon={Star} label={job.stage==='Shortlisted'?'Shortlisted':'Shortlist vacancy'}
              className={job.stage==='Shortlisted'?'selected':''} disabled={busy===job.key} onClick={()=>action(job,'shortlist')}/>
            <IconButton icon={CircleMinus} label="Dismiss vacancy" disabled={busy===job.key} onClick={()=>action(job,'dismiss')}/></>}</div>
        </div>
      </article>)}</div><Pagination page={data.page} total={data.total} size={data.page_size} onPage={setPage}/></>}
    {manual && <Modal title="Add an employer vacancy" close={()=>setManual(false)}>
      <form className="stack" onSubmit={async e=>{
        e.preventDefault(); const fields=Object.fromEntries(new FormData(e.currentTarget));
        try {await submit('/api/job/manual',fields); setManual(false); notify('Vacancy saved.'); refresh();}
        catch(error){notify((error as Error).message,'error');}
      }}>
        <Field label="Original vacancy URL"><input name="url" required type="url" placeholder="https://"/></Field>
        <p className="muted caption">Supported portal links are labeled automatically.</p>
        <div className="form-grid"><Field label="Job title"><input name="title" maxLength={250} required/></Field>
          <Field label="Employer"><input name="company" maxLength={150}/></Field></div>
        <Field label="Location"><input name="location" maxLength={150}/></Field>
        <Field label="Job description"><textarea name="description" rows={5} maxLength={60000}/></Field>
        <Button variant="primary" type="submit">Save vacancy</Button>
      </form>
    </Modal>}
  </div>;
}

export function SourceDialog({close,refresh,notify}: {close:()=>void; refresh:()=>void;notify:Toast}) {
  const response = useApi<Registry>('/api/sources');
  const [selection,setSelection] = useState<string[]>([]);
  const [busy,setBusy] = useState(false);
  const [progress,setProgress] = useState('');
  const [advanced,setAdvanced] = useState(false);
  const [report,setReport] = useState<string[]>([]);
  const [registrySearch,setRegistrySearch] = useState('');
  const feeds=response.data?.feeds || [];
  const registryEntries=response.data?.employers.filter(item=>`${item.employer} ${item.sector}`.toLowerCase().includes(registrySearch.trim().toLowerCase())) || [];
  const send:RefreshRequest = body=>submit('/api/discover',body);
  async function load(input:string[]|object) {
    setBusy(true); setReport([]); setProgress('Starting refresh…');
    try {
      const result = Array.isArray(input)
        ? await refreshFeeds(input,send,(checked,total)=>setProgress(`${checked} of ${total} feeds processed…`))
        : summarizeRefresh(await send(input));
      setReport(result.notes);
      refresh();
      const failures = result.failures ? ` · ${result.failures} failed` : '';
      notify(`${result.added} added · ${result.existing} refreshed${failures}`, result.failures?'error':'success');
    } catch(error){notify((error as Error).message,'error');}
    finally {setBusy(false);setProgress('');}
  }
  return <Modal title="Recruitment sources" close={close}>
    <p className="muted">{response.data ? `${response.data.employers.length} employers in the registry · ${response.data.feeds.length} verified feeds` : 'Choose verified public employer boards.'}</p>
    {response.error ? <ErrorState message={response.error}/> : !response.data ? <Loading cards={1}/> :
      <div className="feed-picker">{response.data.feeds.map(name=><label key={name} className="check-row">
        <input type="checkbox" checked={selection.includes(name)} disabled={busy}
          onChange={e=>setSelection(items=>e.target.checked?[...items,name]:items.filter(x=>x!==name))}/><Globe2 size={16}/>{name}
      </label>)}</div>}
    <div className="button-row">
      <Button variant="primary" icon={RefreshCw} disabled={busy || !feeds.length} onClick={()=>load(feeds)}>
        Refresh all verified feeds{feeds.length ? ` (${feeds.length})` : ''}</Button>
      <Button disabled={busy || !selection.length} onClick={()=>load(selection)}>Refresh selected feeds</Button>
      <Button variant="ghost" aria-expanded={advanced} onClick={()=>setAdvanced(!advanced)}>Custom public board</Button>
    </div>
    {progress && <p className="muted" role="status">{progress}</p>}
    {report.length>0 && <ul className="result-notes">{report.map(note=><li key={note}>{note}</li>)}</ul>}
    {advanced && <form className="stack inset" onSubmit={(e:FormEvent<HTMLFormElement>)=>{
      e.preventDefault(); const fields=new FormData(e.currentTarget);
      load({...Object.fromEntries(fields),uae_only:fields.get('uae_only')==='on'});
    }}>
      <Field label="Provider"><Select name="provider">{['Greenhouse','Lever','SmartRecruiters','Workable','Ashby'].map(x=><option key={x}>{x}</option>)}</Select></Field>
      <Field label="Public board slug"><input name="board" required maxLength={80}/></Field>
      <Field label="Employer name"><input name="employer" maxLength={150}/></Field>
      <label className="check-row"><input name="uae_only" type="checkbox" defaultChecked/>UAE listings only</label>
      <Button type="submit" disabled={busy}>Check public board</Button>
    </form>}
    <details className="well"><summary>Browse the employer registry</summary>
      <div className="stack"><Field label="Search employers or sectors"><input value={registrySearch} onChange={e=>setRegistrySearch(e.target.value)}/></Field>
      <p className="muted caption">{registryEntries.length} employer records. Open the employer site to browse vacancies manually.</p>
      <div className="registry-list">{registryEntries.map(item=><div className="source-row" key={item.employer}>
        <CompanyMark company={item.employer} size="small"/><span><strong>{item.employer}</strong><small>{item.sector}{item.link_check==='unconfirmed'?' · Access unconfirmed':''}</small></span>
        <Pill color={item.state==='validated'?'green':'slate'}>{item.state==='validated'?'Verified UAE feed':'Manual discovery'}</Pill>
        <div className="registry-link">
          {item.careers_url ? <LinkButton url={item.careers_url}>Careers</LinkButton>
            : item.website_url ? <LinkButton url={item.website_url}>Employer site</LinkButton>
            : <span className="muted caption">Link pending review</span>}
        </div>
      </div>)}</div></div>
    </details>
  </Modal>;
}

export function JobDialog({job, close, hasCv, tailor, review, notify, refresh}:
  {job:Job;close:()=>void;hasCv:boolean;tailor:()=>void;review:()=>void;notify:Toast;refresh:()=>void}) {
  const response = useApi<Job>('/api/job?'+new URLSearchParams({url:job.url}));
  const full = response.data;
  const [notes,setNotes] = useState<string|null>(null);
  const [busy,setBusy] = useState(false);
  async function save(action:string) {
    setBusy(true);
    try {await api('/api/job/action',{method:'POST',body:JSON.stringify({url:job.url,action,notes:notes ?? full?.notes ?? ''})});
      notify(action==='notes'?'Notes saved.':`${action} recorded.`); refresh(); if(action!=='notes') close();
    } catch(error){notify((error as Error).message,'error');}
    finally{setBusy(false);}
  }
  return <Modal title={job.title} close={close} wide>
    <div className="detail-company"><CompanyMark company={job.company} size="large"/><div><strong>{job.company || 'Employer unstated'}</strong>
      <Location value={job.location}/></div><MatchPill score={job.match.score} hasCv={hasCv}/></div>
    <div className="button-row detail-actions"><Button variant="primary" icon={Sparkles} onClick={tailor}>Tailor resume</Button>
      <Button icon={BriefcaseBusiness} onClick={review}>Review application</Button><LinkButton url={job.url}>Employer listing</LinkButton></div>
    {response.error ? <ErrorState message={response.error}/> : !full ? <Loading cards={1}/> : <div className="stack">
      <div className="detail-evidence"><div><strong>Overseas eligibility</strong><p>{full.details.eligibility_evidence || full.details.eligibility}</p></div>
        <div><strong>Experience</strong><p>{full.details.experience_evidence || 'Unstated'}</p></div>
        <div><strong>Salary</strong><p>{full.details.salary_evidence || 'Unstated'}</p></div></div>
      {hasCv && <div className="inset"><strong>Match evidence</strong><p className="muted">
        Title {full.match.title_points ?? 0}/55 · CV overlap {full.match.description_points ?? 0}/45</p>
        <div className="job-tags">{full.match.overlap?.slice(0,12).map(x=><Pill color="green" key={x}>{x}</Pill>)}</div></div>}
      <div><h3>Job description</h3><p className="description">{full.description || 'The source did not include a job description.'}</p></div>
      {full.stage && <div><h3>Application timeline</h3><Timeline entries={full.timeline ?? []}/>
        <Field label="Private notes"><textarea maxLength={4000} rows={3} value={notes ?? full.notes ?? ''} onChange={e=>setNotes(e.target.value)}/></Field>
        <div className="button-row"><Button disabled={busy} onClick={()=>save('notes')}>Save notes</Button>
          {['Applied','Interview','Rejected','Offer'].includes(full.stage) && ['Interview','Rejected','Offer'].map(stage=>
            <Button key={stage} disabled={busy} onClick={()=>save(stage)}>Mark {stage}</Button>)}</div></div>}
    </div>}
  </Modal>;
}
