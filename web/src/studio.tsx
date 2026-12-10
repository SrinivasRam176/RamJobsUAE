import { useEffect, useState } from 'react';
import { Download, FileText, Layers3, ScanText, Search, Send, Sparkles, Upload } from 'lucide-react';
import { download, downloadText, submit, upload } from './lib';
import type { Draft, Job, JobResults, Session } from './types';
import { useApi } from './use-api';
import { Button, Empty, ErrorState, Field, LinkButton, Loading, MatchPill, Modal, PageHeading, Pagination,
  Pill, SectionHeading, Select, type Toast } from './ui';

export function Studio({session, selected, refresh, notify, review, revision}:
  {session:Session;selected:Job|null;refresh:()=>void;notify:Toast;review:()=>void;revision:number}) {
  const [cv,setCv]=useState(session.cv);
  const [roles,setRoles]=useState(session.roles);
  const [search,setSearch]=useState('');
  const [query,setQuery]=useState('');
  const [page,setPage]=useState(1);
  const [choices,setChoices]=useState<Record<string,Job>>(selected?{[selected.url]:selected}:{});
  const [consent,setConsent]=useState(false);
  const [busy,setBusy]=useState(false);
  const [drafts,setDrafts]=useState<Draft[]>([]);
  const [current,setCurrent]=useState(0);
  const [queue,setQueue]=useState(false);
  const [format,setFormat]=useState('pdf');
  const [letter,setLetter]=useState('');
  const [email,setEmail]=useState('');
  const [subject,setSubject]=useState('');
  const [preview,setPreview]=useState<'compare'|'letter'|'email'>('compare');
  const draft=drafts[current];
  const records=useApi<JobResults>('/api/jobs?'+new URLSearchParams({q:query,page:String(page)}),revision);
  const job=Object.values(choices)[0];
  const full=useApi<Job>(job?'/api/job?'+new URLSearchParams({url:job.url}):null,revision);
  useEffect(()=>{
    const timeout=setTimeout(()=>{setQuery(search);setPage(1);},250);
    return ()=>clearTimeout(timeout);
  },[search]);
  useEffect(()=>{if(draft){setLetter(draft.letter);setEmail(draft.email);setSubject(draft.subject);}},[draft]);
  async function persist(silent=false) {
    await submit('/api/profile',{cv,roles},'PUT');
    if (!silent){notify('CV profile saved for this session.');refresh();}
  }
  async function generate() {
    setBusy(true);
    try {
      await persist(true);
      const value=await submit<{drafts:Draft[]}>('/api/tailor',{urls:Object.keys(choices),consent});
      setDrafts(value.drafts);setCurrent(0);setPreview('compare');refresh();
      notify(`${value.drafts.length} resume draft${value.drafts.length===1?'':'s'} prepared.`);
    } catch(error){notify((error as Error).message,'error');}
    finally{setBusy(false);}
  }
  return <div className="page">
    <PageHeading title="AI Resume Studio" subtitle="Tailor from real CV evidence, then review every application before sending."/>
    <div className="studio-grid">
      <div className="stack">
        <section className="panel studio-panel">
          <SectionHeading title="Master CV" subtitle="Upload a document or edit extracted text" action={<span className="section-icon"><FileText size={19}/></span>}/>
          <label className="file-label"><Upload size={17}/><span>Upload PDF, DOCX or TXT</span>
            <input type="file" accept=".pdf,.docx,.txt" aria-label="Upload master CV" onChange={async e=>{
              const file=e.target.files?.[0];if(!file)return;
              try{const value=await upload<{cv:string}>('/api/cv',file);setCv(value.cv);setDrafts([]);notify('CV text extracted.');refresh();}
              catch(error){notify((error as Error).message,'error');}e.target.value='';
            }}/>
          </label>
          <Field label="CV text"><textarea rows={6} value={cv} maxLength={60000} onChange={e=>setCv(e.target.value)} placeholder="Paste your master CV here"/></Field>
          <Field label="Target role"><input value={roles} maxLength={200} onChange={e=>setRoles(e.target.value)} placeholder="e.g. Data Analyst"/></Field>
          <Button onClick={()=>persist().catch(e=>notify(e.message,'error'))}>Save CV profile</Button>
        </section>
        <section className="panel studio-panel">
          <SectionHeading title="Target vacancies" subtitle={`${Object.keys(choices).length} of 5 selected`} action={<span className="section-icon"><Layers3 size={18}/></span>}/>
          <div className="search-box compact"><Search size={16}/><input type="search" aria-label="Filter target vacancies"
            value={search} onChange={e=>setSearch(e.target.value)} placeholder="Find a saved vacancy"/></div>
          {records.error ? <ErrorState message={records.error}/> : !records.data ? <Loading cards={1}/> : !records.data.items.length ?
            <p className="muted">Save vacancies from Jobs to select them here.</p> :
            <><div className="studio-picker">{records.data.items.map(jobItem=><label className="check-row job-check" key={jobItem.key}>
              <input type="checkbox" checked={!!choices[jobItem.url]} disabled={Object.keys(choices).length>=5&&!choices[jobItem.url]}
                onChange={e=>{const next={...choices}; if(e.target.checked) next[jobItem.url]=jobItem;else delete next[jobItem.url];setChoices(next);}}/>
              <span><strong>{jobItem.title}</strong><small>{jobItem.company}</small></span>
            </label>)}</div><Pagination page={records.data.page} total={records.data.total} size={records.data.page_size} onPage={setPage}/></>}
          <label className="check-row consent"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>
            <span>Allow Gemini to process fixed skill labels and anonymous evidence IDs.</span></label>
          <p className="muted caption">{session.gemini ? 'The app uses local selection whenever Gemini is unavailable.' : 'Gemini is unconfigured. Local resume selection is available.'}</p>
          <Button variant="primary" icon={Sparkles} disabled={busy||!cv.trim()||!Object.keys(choices).length} onClick={generate}>
            {busy?'Selecting CV evidence…':'Tailor selected resumes'}</Button>
        </section>
      </div>
      <div className="stack">
        {full.data && <section className="panel studio-panel">
          <SectionHeading title={full.data.title} subtitle={full.data.company} action={<MatchPill score={full.data.match.score} hasCv={!!session.cv}/>}/>
          <div className="job-tags">{full.data.match.overlap?.slice(0,8).map(term=><Pill color="green" key={term}>{term}</Pill>)}</div>
          {full.data.match.missing_skills?.length ? <details className="well"><summary>Skills to verify</summary>
            <p className="muted caption">The job description mentions these skills and the master CV does not.</p>
            <div className="job-tags">{full.data.match.missing_skills.map(term=><Pill key={term}>{term}</Pill>)}</div></details> : null}
          {full.data.details.experience_evidence && <p className="muted caption">{full.data.details.experience_evidence}</p>}
          <details className="well"><summary>Job description</summary><p className="description compact-description">{full.data.description || 'The feed did not provide a description.'}</p></details>
          <LinkButton url={full.data.url}>View employer listing</LinkButton>
        </section>}
        <section className="panel studio-panel document-workspace">
          <SectionHeading title="Document workspace" subtitle="Review source evidence and personalise your application"
            action={<span className="section-icon"><ScanText size={20}/></span>}/>
          {!draft ? busy ? <Loading cards={2}/> : <Empty icon={FileText} title="Your tailored draft will appear here"
            text="Select a vacancy and add your master CV to create a source-backed draft."/> : <>
            {drafts.length>1&& <Field label="Current draft"><Select value={current} onChange={e=>setCurrent(Number(e.target.value))}>
              {drafts.map((value,index)=><option key={value.url} value={index}>{value.title} · {value.company}</option>)}</Select></Field>}
            <div className="document-toolbar"><Pill color={draft.result.method.startsWith('Gemini')?'indigo':'green'}>{draft.result.method}</Pill>
              <div className="button-row"><Button icon={Download} onClick={()=>download('/api/document','Resume.pdf',{url:draft.url,format:'pdf'}).then(refresh).catch(e=>notify(e.message,'error'))}>PDF</Button>
                <Button icon={Download} onClick={()=>download('/api/document','Resume.docx',{url:draft.url,format:'docx'}).then(refresh).catch(e=>notify(e.message,'error'))}>DOCX</Button></div></div>
            {['quota_or_rate_limit','failed'].includes(draft.result.ai_outcome) && <p className="notice">Gemini was unavailable. This draft uses local evidence selection.</p>}
            <div className="switcher" aria-label="Document view">
              <Button variant={preview==='compare'?'primary':'ghost'} onClick={()=>setPreview('compare')}>Compare</Button>
              <Button variant={preview==='letter'?'primary':'ghost'} onClick={()=>setPreview('letter')}>Cover letter</Button>
              <Button variant={preview==='email'?'primary':'ghost'} onClick={()=>setPreview('email')}>Email draft</Button>
            </div>
            {preview==='compare'&&<div className="comparison"><div><h3>Original CV</h3><pre>{draft.result.original}</pre></div>
              <div><h3>Tailored resume</h3><div className="document-text">
                <h4>Professional summary</h4><p>{draft.result.summary.join(' ')||'No matching evidence selected.'}</p>
                <h4>Skills</h4><div className="job-tags">{draft.result.skills.map(skill=><Pill key={skill} color="indigo">{skill}</Pill>)}</div>
                <h4>Experience highlights</h4><ul>{draft.result.bullets.map((bullet,index)=><li key={index}>{bullet}</li>)}</ul>
              </div></div></div>}
            {preview==='letter'&&<div className="stack"><Field label="Editable cover letter"><textarea rows={13} maxLength={12000} value={letter} onChange={e=>setLetter(e.target.value)}/></Field>
              <Button icon={Download} onClick={()=>downloadText(letter,'cover-letter.txt')}>Download cover letter</Button></div>}
            {preview==='email'&&<div className="stack"><Field label="Email subject"><input maxLength={250} value={subject} onChange={e=>setSubject(e.target.value)}/></Field>
              <Field label="Editable recruiter email"><textarea rows={12} maxLength={12000} value={email} onChange={e=>setEmail(e.target.value)}/></Field></div>}
            <Button variant="primary" icon={Send} onClick={()=>setQueue(true)}>Add to review queue</Button>
          </>}
        </section>
      </div>
    </div>
    {queue&&draft&&<Modal title="Queue a reviewed application" close={()=>setQueue(false)}>
      <form className="stack" onSubmit={async e=>{
        e.preventDefault();const values=new FormData(e.currentTarget);
        try{await submit('/api/queue',{url:draft.url,recipient:values.get('recipient'),evidence_url:values.get('evidence'),
          verified:values.get('verified')==='on',body:email,subject,format});setQueue(false);notify('Application queued for approval.');refresh();review();}
        catch(error){notify((error as Error).message,'error');}
      }}>
        <p className="muted">Provide the address published by the employer and attach the exact resume you want to review.</p>
        <Field label="Recruitment email"><input name="recipient" type="email" required maxLength={254}/></Field>
        <Field label="Official source URL"><input name="evidence" type="url" placeholder="https://" required maxLength={1000}/></Field>
        <label className="check-row"><input name="verified" type="checkbox" required/>I verified the address with the employer’s official source</label>
        <Field label="Resume format"><Select value={format} onChange={e=>setFormat(e.target.value)}><option value="pdf">PDF</option><option value="docx">DOCX</option></Select></Field>
        <div className="inset"><strong>{subject}</strong><p className="description compact-description">{email}</p></div>
        <Button variant="primary" type="submit">Queue for approval</Button>
      </form>
    </Modal>}
  </div>;
}
