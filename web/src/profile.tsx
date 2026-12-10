import {useState} from 'react';
import { BookOpen, Database, Download, HardDriveUpload, Mail, Moon, ShieldCheck, SlidersHorizontal, Sun } from 'lucide-react';
import type {Dashboard, Session, Settings} from './types';
import {download, labelInitials, submit, upload} from './lib';
import {useApi} from './use-api';
import {Button, Field, LinkButton, PageHeading, Pill, SectionHeading, type Toast} from './ui';

export function Profile({session,dashboard,refresh,notify,dark,toggle}:
  {session:Session;dashboard?:Dashboard;refresh:()=>void;notify:Toast;dark:boolean;toggle:()=>void}) {
  const [code,setCode]=useState('');
  const [backup,setBackup]=useState<File|null>(null);
  const [autofill,setAutofill]=useState(false);
  const [formValues,setFormValues]=useState("");
  const config=useApi<{enabled:boolean;script?:string;permission?:string}>('/api/autofill');
  async function mailbox(action:string) {
    try{
      const result=await submit<{code?:string;connected:boolean}>('/api/microsoft/'+action,{});
      if(result.code) setCode(result.code);
      else if(result.connected || action==='disconnect'){setCode('');refresh();notify(result.connected?'Microsoft account connected.':'Microsoft account disconnected.');}
      else notify('Complete the code verification on Microsoft’s page.','error');
    }catch(error){notify((error as Error).message,'error');}
  }
  return <div className="page">
    <PageHeading title="Profile & settings" subtitle="Manage your account, connections, and application controls."/>
    <section className="panel profile-card"><div className="avatar large">{labelInitials(session.name)}</div>
      <div><h2>{session.name}</h2><p>{session.email}</p></div><Pill color="green"><ShieldCheck size={14}/>Verified owner</Pill></section>
    <div className="settings-grid">
      <section className="panel settings-panel"><SectionHeading title="Connections" subtitle="Private services used by this workspace" action={<span className="section-icon"><Mail size={19}/></span>}/>
        <div className="connection"><div><strong>Google sign-in</strong><p>Owner identity for this dashboard</p></div><Pill color="green">Connected</Pill></div>
        <div className="connection"><div><strong>Gemini</strong><p>Cloud evidence selection with consent</p></div><Pill color={session.gemini?'green':'slate'}>{session.gemini?'Configured':'Local mode'}</Pill></div>
        <div className="connection"><div><strong>Microsoft mailbox</strong><p>Personal Hotmail, Outlook.com, or Live.com</p></div><Pill color={session.microsoft_connected?'green':'slate'}>{session.microsoft_connected?'Connected':'Disconnected'}</Pill></div>
        {session.microsoft_connected?<Button onClick={()=>mailbox('disconnect')}>Disconnect Microsoft</Button>:
          <Button variant="primary" icon={Mail} disabled={!session.microsoft_configured} onClick={()=>mailbox('connect')}>Connect Hotmail Account</Button>}
        {!session.microsoft_configured&&<p className="muted caption">Add the Microsoft public client settings on the server to connect a mailbox.</p>}
        {code&&<div className="stack inset"><code className="device-code">{code}</code>
          <LinkButton url="https://www.microsoft.com/link">Open Microsoft verification</LinkButton>
          <Button onClick={()=>mailbox('finish')}>Finish connection</Button></div>}
      </section>
      <section className="panel settings-panel"><SectionHeading title="Automation limits" subtitle="Counters reset daily at 00:00 UTC"
        action={<span className="section-icon"><SlidersHorizontal size={18}/></span>}/>
        {dashboard&&<LimitsForm key={JSON.stringify(dashboard.settings)} settings={dashboard.settings} usage={dashboard.usage} notify={notify} refresh={refresh}/>}
      </section>
      <section className="panel settings-panel"><SectionHeading title="Data and backups"
        subtitle={dashboard?.durable?'Supabase owner workspace':'SQLite on the application host'} action={<span className="section-icon"><Database size={18}/></span>}/>
        <Button icon={Download} onClick={()=>download('/api/backup','ramjobs-workspace.json').then(()=>notify('Private backup downloaded.')).catch(e=>notify(e.message,'error'))}>Export private backup</Button>
        <Button icon={Download} onClick={()=>download('/api/tracker.csv','ramjobs-tracker.csv').catch(e=>notify(e.message,'error'))}>Export tracker CSV</Button>
        {dashboard?.durable&&<Button variant="ghost" icon={HardDriveUpload} onClick={()=>submit<{jobs:number}>('/api/migrate',{}).then(result=>{
          notify(`Cloud workspace contains ${result.jobs} vacancies.`);refresh();
        }).catch(e=>notify(e.message,'error'))}>Import local SQLite records</Button>}
        <details className="well"><summary>Restore a private backup</summary><div className="stack">
          <p className="muted">Existing records keep priority during restore.</p>
          <Field label="Workspace JSON"><input type="file" accept=".json" onChange={e=>setBackup(e.target.files?.[0]||null)}/></Field>
          <Button disabled={!backup} onClick={async()=>{if(!backup)return;
            try{const result=await upload<{jobs:number}>('/api/backup',backup);notify(`Workspace now contains ${result.jobs} vacancies.`);refresh();}
            catch(error){notify((error as Error).message,'error');}
          }}>Merge this backup</Button></div>
        </details>
      </section>
      <section className="panel settings-panel"><SectionHeading title="Appearance and tools" subtitle="Adjust your workspace on this device"
        action={<span className="section-icon">{dark?<Moon size={18}/>:<Sun size={18}/>}</span>}/>
        <Button icon={dark?Sun:Moon} onClick={toggle}>Switch to {dark?'light':'dark'} mode</Button>
        <LinkButton url="https://github.com/SrinivasRam176/RamJobsUAE/blob/main/docs/phase2.md"><BookOpen size={15}/> Setup guide</LinkButton>
        <details className="well"><summary>Permitted browser autofill</summary>
          {config.data?.enabled?<div className="stack"><LinkButton url={config.data.permission}>Review employer permission</LinkButton>
            <label className="check-row"><input type="checkbox" checked={autofill} onChange={e=>setAutofill(e.target.checked)}/>I confirmed this form permits autofill</label>
            {autofill&&<><Field label="Bookmarklet"><textarea readOnly rows={6} value={config.data.script || ''}/></Field>
              <p className="caption muted">Install it as a bookmark URL, then run it on the configured employer page.</p>
              <form className="stack" onSubmit={e=>{e.preventDefault();setFormValues(JSON.stringify(Object.fromEntries(new FormData(e.currentTarget))));}}>
                <Field label="Name"><input name="name" maxLength={120}/></Field>
                <Field label="Email"><input name="email" type="email" maxLength={254}/></Field>
                <Field label="Phone"><input name="phone" type="tel" maxLength={50}/></Field>
                <Field label="Summary"><textarea name="summary" maxLength={5000} rows={3}/></Field>
                <Field label="Cover letter"><textarea name="cover_letter" maxLength={12000} rows={4}/></Field>
                <Button type="submit">Prepare field values</Button>
              </form>
              {formValues&&<Field label="Copy these values into the adapter"><textarea readOnly rows={4} value={formValues}/></Field>}</>}</div>
            :<p className="muted">{config.error || 'Configure a permitted employer form to use browser autofill.'}</p>}
        </details>
      </section>
    </div>
  </div>;
}

function LimitsForm({settings,usage,notify,refresh}: {settings:Settings;usage:Record<string,number>;notify:Toast;refresh:()=>void}) {
  const [values,setValues]=useState(settings);
  const change=(key:keyof Settings,value:number)=>setValues({...values,[key]:value});
  return <form className="stack" onSubmit={e=>{e.preventDefault();submit('/api/settings',values,'PUT').then(()=>{
    notify('Limits saved.');refresh();
  }).catch(e=>notify(e.message,'error'));}}>
    <Field label={`Studio minimum match · ${values.match_threshold}%`}><input type="range" min="0" max="100"
      value={values.match_threshold} onChange={e=>change('match_threshold',Number(e.target.value))}/></Field>
    <Field label={`Daily email attempts · ${usage.send_attempts || 0} used`}><input required type="number" min="1" max="20"
      value={values.daily_send_limit} onChange={e=>change('daily_send_limit',Number(e.target.value))}/></Field>
    <Field label={`Daily Gemini requests · ${usage.ai_attempts || 0} used`}><input required type="number" min="0" max="20"
      value={values.daily_ai_limit} onChange={e=>change('daily_ai_limit',Number(e.target.value))}/></Field>
    <Button variant="primary" type="submit">Save limits</Button>
  </form>;
}
