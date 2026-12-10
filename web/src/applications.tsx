import { useEffect, useState } from 'react';
import { ArrowUpRight, Check, ClipboardList, Columns3, ExternalLink, FileText, LayoutList, Search, Send, ShieldCheck } from 'lucide-react';
import type { Job, JobResults, QueueItem, Session, Stage } from './types';
import { stages } from './types';
import { download, formatDate, outcome, submit, upload } from './lib';
import { useApi } from './use-api';
import { Button, CompanyMark, Empty, ErrorState, Field, LinkButton, Loading, Modal, PageHeading, Pagination,
  Pill, SectionHeading, Select, type Toast } from './ui';

const colors:Record<Stage,'slate'|'indigo'|'green'|'amber'|'red'>={
  Shortlisted:'slate','CV Ready':'indigo',Approved:'indigo',Applied:'green',Interview:'amber',Rejected:'red',Offer:'green',
};

export function Applications({session,revision,refresh,seed,notify,viewJob,initialMode}:
  {session:Session;revision:number;refresh:()=>void;seed:Job|null;notify:Toast;viewJob:(job:Job)=>void;initialMode?:'pipeline'|'queue'}) {
  const [mode,setMode]=useState<'pipeline'|'queue'|'history'>(initialMode||'pipeline');
  const [layout,setLayout]=useState<'board'|'list'>(()=>matchMedia('(min-width: 850px)').matches?'board':'list');
  const [q,setQ]=useState('');
  const [query,setQuery]=useState('');
  const [stage,setStage]=useState('');
  const [page,setPage]=useState(1);
  const [selected,setSelected]=useState<string|null>(null);
  const [manual,setManual]=useState<Job|null>(seed);
  useEffect(()=>{const timeout=setTimeout(()=>{setQuery(q);setPage(1);},250);return ()=>clearTimeout(timeout);},[q]);
  const records=useApi<JobResults>(mode==='pipeline'?'/api/jobs?'+new URLSearchParams({listing:'tracker',q:query,stage,page:String(page)}):null,revision);
  const queue=useApi<{items:QueueItem[]}>('/api/queue',revision);
  const item=queue.data?.items.find(entry=>entry.key===selected);
  const pending=(queue.data?.items||[]).filter(entry=>['draft','approved'].includes(entry.display_status));
  const history=(queue.data?.items||[]).filter(entry=>!['draft','approved'].includes(entry.display_status));
  return <div className="page">
    <PageHeading title="Application tracker" subtitle="Review drafts, record evidence, and follow each opportunity."/>
    <div className="application-nav switcher">
      <Button variant={mode==='pipeline'?'primary':'ghost'} onClick={()=>setMode('pipeline')}>Pipeline</Button>
      <Button variant={mode==='queue'?'primary':'ghost'} onClick={()=>setMode('queue')}>Review queue{pending.length? ` (${pending.length})`:''}</Button>
      <Button variant={mode==='history'?'primary':'ghost'} onClick={()=>setMode('history')}>Submission history</Button>
    </div>
    {mode==='pipeline' ? <>
      <section className="panel tracker-toolbar"><div className="search-box compact"><Search size={18}/><input type="search"
        aria-label="Search applications" placeholder="Search applications" value={q} onChange={e=>setQ(e.target.value)}/></div>
        <Field label="Filter stage"><Select value={stage} onChange={e=>{setStage(e.target.value);setPage(1);}}><option value="">All stages</option>
          {stages.map(value=><option key={value}>{value}</option>)}</Select></Field>
        <div className="switcher layout-toggle"><Button icon={Columns3} variant={layout==='board'?'primary':'ghost'} onClick={()=>setLayout('board')}>Board</Button>
          <Button icon={LayoutList} variant={layout==='list'?'primary':'ghost'} onClick={()=>setLayout('list')}>List</Button></div>
      </section>
      {records.error?<ErrorState message={records.error} retry={refresh}/>:!records.data?<Loading/>:!records.data.total?
        <div className="panel"><Empty icon={ClipboardList} title="Your pipeline is empty" text="Shortlist a vacancy, prepare a resume, or add a vacancy to the review queue."/></div>:
        <>{layout==='board'?<div className="kanban" aria-label="Application stage board">
          {(stage?stages.filter(value=>value===stage):stages).map(column=>{
            const cards=records.data?.items.filter(entry=>entry.stage===column)||[];
            return <section className="kanban-column" key={column}><div className="kanban-heading"><Pill color={colors[column]}>{column}</Pill>
              <small>{cards.length}</small></div>{cards.length?cards.map(entry=><button key={entry.key} className="kanban-card" type="button" onClick={()=>viewJob(entry)}>
                <CompanyMark company={entry.company} size="small"/><strong>{entry.title}</strong><span>{entry.company}</span>
                <small>{formatDate(entry.timeline[0]?.date)}</small></button>):<p>No roles in this stage</p>}</section>;
          })}</div>:<div className="panel job-list">{records.data.items.map(entry=><button type="button" className="job-row" key={entry.key} onClick={()=>viewJob(entry)}>
            <CompanyMark company={entry.company}/><span className="row-copy"><strong>{entry.title}</strong><span>{entry.company} <i/> {entry.location}</span></span>
            <Pill color={entry.stage?colors[entry.stage]:'slate'}>{entry.stage||outcome(entry.delivery)||'In review'}</Pill>
            <ArrowUpRight size={16} className="row-arrow"/></button>)}</div>}
          <Pagination page={records.data.page} total={records.data.total} size={records.data.page_size} onPage={setPage}/></>}
    </>:queue.error?<ErrorState message={queue.error} retry={refresh}/>:!queue.data?<Loading/>:
      <div className="panel review-list"><SectionHeading title={mode==='queue'?'Ready for review':'Submission evidence'}
        subtitle={mode==='queue'?'Approval and final live-send confirmation are separate steps.':'Microsoft acceptance and employer confirmations are recorded separately.'}/>
        {(mode==='queue'?pending:history).length?(mode==='queue'?pending:history).map(entry=><button type="button" className="job-row" key={entry.key} onClick={()=>setSelected(entry.key)}>
          <CompanyMark company={entry.company}/><span className="row-copy"><strong>{entry.title}</strong><span>{entry.company} <i/> {entry.channel==='email'?'Microsoft email':'Employer portal'}</span></span>
          <Pill color={entry.display_status==='failed'?'red':entry.display_status==='unconfirmed'?'amber':'indigo'}>{outcome(entry.display_status)}</Pill>
        </button>):<Empty icon={ClipboardList} title={mode==='queue'?'Nothing waiting for approval':'No submissions recorded'}
          text={mode==='queue'?'Create a draft in AI Studio or queue a manual application from a vacancy.':'Submission attempts and receipt evidence will appear here.'}/>}
      </div>}
    {manual&&<Modal title="Review employer application" close={()=>setManual(null)}>
      <div className="stack"><div className="detail-company"><CompanyMark company={manual.company}/><div><strong>{manual.title}</strong><p>{manual.company}</p></div></div>
      <p className="muted">Queue this role for approval and record the confirmation you receive on the employer’s site.</p>
      <div className="button-row"><LinkButton url={manual.url}>Open employer page</LinkButton><Button variant="primary" onClick={async()=>{
        try{await submit('/api/queue',{url:manual.url});setManual(null);setMode('queue');refresh();notify('Manual application queued.');}
        catch(error){notify((error as Error).message,'error');}
      }}>Queue manual application</Button></div></div>
    </Modal>}
    {item&&<QueueDialog item={item} close={()=>setSelected(null)} session={session} refresh={refresh} notify={notify}/>}
  </div>;
}

function QueueDialog({item,close,session,refresh,notify}: {item:QueueItem;close:()=>void;session:Session;refresh:()=>void;notify:Toast}) {
  const [evidence,setEvidence]=useState('');
  const [confirm,setConfirm]=useState(false);
  const [busy,setBusy]=useState(false);
  const link='/api/queue/file?'+new URLSearchParams({key:item.key});
  const status=item.display_status;
  async function action(name:string) {
    setBusy(true);
    try {
      await submit('/api/queue/action?'+new URLSearchParams({key:item.key}),{action:name,evidence,confirm});
      if(name!=='dry-run') close();
      refresh();
      const messages:Record<string,string>={approve:'Application approved.',remove:'Application removed.',receipt:'Employer receipt recorded.',
        'sent-evidence':'Sent Items evidence saved.', 'dry-run':'Dry run passed. No email was sent.', send:'Attempt recorded. See Submission history.'};
      notify(messages[name]||'Application updated.');
    } catch(error){notify((error as Error).message,'error');}
    finally{setBusy(false);}
  }
  return <Modal title={item.title} close={close} wide><div className="stack">
    <div className="detail-company"><CompanyMark company={item.company}/><div><strong>{item.company}</strong>
      <p>{item.channel==='email'?'Microsoft email':'Employer portal'}</p></div><Pill color={status==='failed'?'red':status==='unconfirmed'?'amber':'indigo'}>{outcome(status)}</Pill></div>
    {item.channel==='email' ? <><div className="inset"><p><strong>To:</strong> {item.recipient}</p><p><strong>Subject:</strong> {item.subject}</p>
      <p className="description">{item.body}</p><LinkButton url={item.evidence_url}>Official recruitment source</LinkButton></div>
      {item.attachment_available ? <Button icon={FileText} onClick={()=>download(link,`Resume.${item.attachment_format}`).catch(e=>notify(e.message,'error'))}>Review attached resume</Button> :
        (status==='draft'||status==='approved')&&<label className="file-label"><FileText size={17}/>Reattach the exact reviewed resume<input type="file"
          accept={`.${item.attachment_format}`} aria-label="Reattach approved resume" onChange={async e=>{
            const file=e.target.files?.[0];if(!file)return;
            try{await upload(link,file);notify('Approved resume reattached.');refresh();}catch(error){notify((error as Error).message,'error');}
          }}/></label>}
      {item.attachment_sha256&&<p className="muted caption">Attachment fingerprint {item.attachment_sha256.slice(0,20)}…</p>}
    </>:<LinkButton url={item.job_url}>Open employer application</LinkButton>}
    {status==='draft'&&<div className="button-row"><Button variant="primary" icon={ShieldCheck} disabled={busy} onClick={()=>action('approve')}>Approve application</Button>
      <Button variant="ghost" disabled={busy} onClick={()=>action('remove')}>Remove from queue</Button></div>}
    {status==='approved'&&(item.channel==='email'?<>
      <div className="button-row"><Button icon={Check} disabled={busy||!item.attachment_available} onClick={()=>action('dry-run')}>Run dry run</Button>
        <Button variant="ghost" disabled={busy} onClick={()=>action('remove')}>Remove from queue</Button></div>
      {session.live_enabled&&session.microsoft_connected ? <div className="notice"><label className="check-row">
        <input type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)}/>I approve sending this exact email to {item.recipient} now</label>
        <Button variant="primary" icon={Send} disabled={!confirm||busy||!item.attachment_available} onClick={()=>action('send')}>Send one email</Button></div>:
        <p className="notice">Live delivery requires an enabled Microsoft connection and durable Supabase storage.</p>}
    </>:<><Field label="Employer confirmation reference"><input maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)}/></Field>
      <Button variant="primary" icon={ExternalLink} disabled={busy||evidence.trim().length<5} onClick={()=>action('receipt')}>Record confirmed submission</Button></>)}
    {item.receipt&&<div className="inset"><strong>Employer receipt</strong><p>{item.receipt}</p></div>}
    {item.http_status&&<p className="muted">Microsoft HTTP status {item.http_status}{item.graph_request_id?` · ${item.graph_request_id}`:''}</p>}
    {item.sent_items_evidence&&<div className="inset"><strong>Owner’s Sent Items observation</strong><p>{item.sent_items_evidence}</p></div>}
    {item.channel==='email'&&['accepted','unconfirmed'].includes(status)&&<>
      <p className="muted">Check Microsoft Sent Items to reconcile this attempt. Graph acceptance does not confirm delivery.</p>
      <Field label="Sent Items evidence"><input maxLength={500} value={evidence} onChange={e=>setEvidence(e.target.value)}/></Field>
      <Button disabled={busy||evidence.trim().length<5} onClick={()=>action('sent-evidence')}>Record Sent Items evidence</Button>
    </>}
  </div></Modal>;
}
