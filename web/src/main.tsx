import '@fontsource-variable/inter';
import './style.css';
import {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import { ArrowDownToLine, ArrowRight, Bell, BriefcaseBusiness, ChevronDown, CircleHelp, ClipboardCheck,
  Globe2, Home as HomeIcon, LogOut, Moon, PanelLeftClose, PanelLeftOpen, RefreshCw, Search,
  Settings as Gear, ShieldCheck, Sparkles, Sun, UserRound } from 'lucide-react';
import type { Dashboard, Job, Page, Session } from './types';
import { api, ApiError, formatDate, labelInitials } from './lib';
import { Applications } from './applications';
import { Home } from './dashboard';
import { JobDialog, Jobs, SourceDialog } from './jobs';
import { Profile } from './profile';
import { Studio } from './studio';
import { useApi } from './use-api';
import { Button, Empty, IconButton, LiveToast, Loading, Logo, Modal, type Icon, type Toast } from './ui';

const navigation: {id:Page; text:string; mobile:string; icon:Icon}[] = [
  {id:'home',text:'Overview',mobile:'Home',icon:HomeIcon},
  {id:'jobs',text:'Discover jobs',mobile:'Jobs',icon:BriefcaseBusiness},
  {id:'studio',text:'AI Resume Studio',mobile:'AI Studio',icon:Sparkles},
  {id:'apply',text:'Applications',mobile:'Apply',icon:ClipboardCheck},
  {id:'profile',text:'Profile & settings',mobile:'Profile',icon:UserRound},
];
function pageFromLocation():Page {
  const hash=location.hash.slice(1);
  return navigation.find(item=>item.id===hash)?.id || 'home';
}

function App() {
  const [page,setPage]=useState<Page>(pageFromLocation);
  const [session,setSession]=useState<Session>();
  const [auth,setAuth]=useState<'loading'|'login'|'ready'|'error'>('loading');
  const [revision,setRevision]=useState(0);
  const [dark,setDark]=useState(()=>localStorage.getItem('ramjobs-theme')==='dark' ||
    (!localStorage.getItem('ramjobs-theme')&&matchMedia('(prefers-color-scheme: dark)').matches));
  const [collapsed,setCollapsed]=useState(()=>localStorage.getItem('ramjobs-collapsed')==='yes');
  const [notification,setNotification]=useState(false);
  const [account,setAccount]=useState(false);
  const [sources,setSources]=useState(false);
  const [selected,setSelected]=useState<Job|null>(null);
  const [seedStudio,setSeedStudio]=useState<Job|null>(null);
  const [seedReview,setSeedReview]=useState<Job|null>(null);
  const [initialApply,setInitialApply]=useState<'pipeline'|'queue'>('pipeline');
  const [toast,setToast]=useState<{message:string;kind:'success'|'error'}>();
  const timer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
  const dashboard=useApi<Dashboard>(auth==='ready'?'/api/dashboard':null,revision);
  const lastDashboard=useRef<Dashboard|undefined>(undefined);
  if(dashboard.data) lastDashboard.current=dashboard.data;
  const currentDashboard=dashboard.data||lastDashboard.current;

  function loadSession() {
    return api<Session>('/api/session').then(data=>{setSession(data);setAuth('ready');}).catch(error=>{
      setAuth(error instanceof ApiError&&error.status===401?'login':'error');
    });
  }
  function refresh(){setRevision(value=>value+1);void loadSession();}
  const notify:Toast=(message,kind='success')=>{
    setToast({message,kind});clearTimeout(timer.current);timer.current=setTimeout(()=>setToast(undefined),5300);
  };
  function navigate(next:Page) {
    setPage(next);setAccount(false);
    if(location.hash!==`#${next}`) location.hash=next;
    window.scrollTo({top:0});
  }
  function change(next:Page) {
    setSeedStudio(null);setSeedReview(null);setInitialApply('pipeline');navigate(next);
  }
  function openStudio(job?:Job){setSeedStudio(job||null);setSelected(null);navigate('studio');}
  function openReview(job?:Job){setSeedReview(job||null);setInitialApply('queue');setSelected(null);navigate('apply');}
  function toggleDark(){setDark(value=>!value);}
  async function logout() {
    try {
      const response=await fetch('/auth/logout',{method:'POST',credentials:'same-origin'});
      if (!response.ok) throw new Error('Sign-out could not finish. Please try again.');
      lastDashboard.current=undefined;setSession(undefined);setAccount(false);setAuth('login');
    } catch(error){notify((error as Error).message,'error');}
  }
  useEffect(()=>{
    void loadSession();
    const changeHash=()=>setPage(pageFromLocation());
    const expire=()=>{lastDashboard.current=undefined;setSession(undefined);setAuth('login');};
    window.addEventListener('hashchange',changeHash);
    window.addEventListener('ramjobs:expired',expire);
    if('serviceWorker' in navigator&&import.meta.env.PROD) navigator.serviceWorker.register('/sw.js').catch(()=>{});
    return ()=>{window.removeEventListener('hashchange',changeHash);window.removeEventListener('ramjobs:expired',expire);clearTimeout(timer.current);};
  },[]);
  useEffect(()=>{document.documentElement.dataset.theme=dark?'dark':'light';localStorage.setItem('ramjobs-theme',dark?'dark':'light');},[dark]);
  useEffect(()=>{localStorage.setItem('ramjobs-collapsed',collapsed?'yes':'no');},[collapsed]);

  if(auth==='loading') return <div className="auth-layout"><div className="auth-card"><Logo/><Loading cards={1}/></div></div>;
  if(auth!=='ready'||!session) {
    const reason=new URLSearchParams(location.search).get('auth');
    const messages:Record<string,string>={setup:'Google sign-in needs server configuration.',owner:'Use the verified Google account configured for this workspace.',failed:'Google sign-in did not complete. Try again.'};
    return <div className="auth-layout"><section className="auth-card"><Logo/><span className="auth-symbol"><ShieldCheck size={33}/></span>
      <h1>Your UAE job workspace</h1><p>Sign in to access your vacancies, resumes, and application history.</p>
      {(reason||auth==='error')&&<p className="notice" role="alert">{messages[reason||'']||'The workspace could not connect.'}</p>}
      {auth==='error'?<Button variant="primary" onClick={loadSession}>Retry connection</Button>
        :<a className="btn btn-primary" href="/auth/google">Continue with Google <ArrowRight size={17}/></a>}
    </section></div>;
  }

  return <div className={`app-shell ${collapsed?'sidebar-collapsed':''}`}>
    <a className="skip-link" href="#workspace-content">Skip to workspace</a>
    <aside className="sidebar">
      <div className="sidebar-brand"><button type="button" aria-label="RamJobsUAE home" onClick={()=>change('home')}><Logo compact={collapsed}/></button>
        <IconButton label={collapsed?'Expand sidebar':'Collapse sidebar'} className="collapse-button"
          icon={collapsed?PanelLeftOpen:PanelLeftClose} onClick={()=>setCollapsed(!collapsed)}/></div>
      <nav aria-label="Desktop navigation" className="side-nav">
        {!collapsed&&<span className="nav-label">Workspace</span>}
        {navigation.map(({id,text,icon:Glyph})=><button key={id} type="button" className={`side-link ${id===page?'active':''}`}
          title={collapsed?text:undefined} aria-label={text} aria-current={id===page?'page':undefined} onClick={()=>change(id)}>
          <Glyph size={20} strokeWidth={1.85}/>{!collapsed&&<span>{text}</span>}
        </button>)}
      </nav>
      <div className="sidebar-foot">{!collapsed&&<div className="storage-tile">
        <div className="storage-icon"><Globe2 size={17}/></div><div><strong>Private workspace</strong>
          <span>{currentDashboard?.durable?'Supabase connected':'Owner access only'}</span></div></div>}
        <button type="button" className="side-link" aria-label="Settings and help" onClick={()=>change('profile')}>
          <CircleHelp size={20} strokeWidth={1.85}/>{!collapsed&&<span>Settings & help</span>}</button></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="desktop-crumb"><span>Workspace</span><span className="crumb-slash">/</span>
          <strong>{navigation.find(item=>item.id===page)?.text}</strong></div>
        <button className="mobile-brand" type="button" aria-label="RamJobsUAE home" onClick={()=>change('home')}><Logo/></button>
        <div className="top-actions">
          <IconButton icon={Search} label="Search vacancies" className="top-search" onClick={()=>change('jobs')}/>
          <IconButton icon={dark?Sun:Moon} label={dark?'Use light mode':'Use dark mode'} onClick={toggleDark}/>
          <IconButton icon={Bell} label="Notifications" onClick={()=>{setNotification(true);setAccount(false);}}/>
          <div className="account-wrap">
            <button className="account-button" type="button" aria-label="Account menu" aria-expanded={account} onClick={()=>setAccount(!account)}>
              <span className="avatar">{labelInitials(session.name)}</span><span className="account-name">{session.name}</span><ChevronDown size={15}/>
            </button>
            {account&&<div className="account-popover"><strong>{session.name}</strong><p>{session.email}</p>
              <Button variant="ghost" icon={Gear} onClick={()=>change('profile')}>Profile & settings</Button>
              <Button variant="ghost" icon={LogOut} onClick={logout}>Sign out</Button></div>}
          </div>
        </div>
      </header>
      <main id="workspace-content">
        {page==='home'&&<Home session={session} data={currentDashboard} error={dashboard.error} retry={refresh}
          jobs={()=>change('jobs')} studio={()=>openStudio()} tracker={()=>change('apply')} openJob={setSelected} refresh={()=>setSources(true)}/>}
        {page==='jobs'&&<Jobs hasCv={!!session.cv||!!session.roles} targetRole={session.roles} joobleEnabled={session.jooble} revision={revision} refresh={refresh} openJob={setSelected}
          tailor={openStudio} sources={()=>setSources(true)} notify={notify}/>}
        {page==='studio'&&<Studio session={session} selected={seedStudio} revision={revision} refresh={refresh} notify={notify} review={()=>openReview()}/>}
        {page==='apply'&&<Applications key={seedReview?.key||initialApply} session={session} seed={seedReview}
          revision={revision} refresh={refresh} notify={notify} viewJob={setSelected} initialMode={initialApply}/>}
        {page==='profile'&&<Profile session={session} dashboard={currentDashboard} refresh={refresh} notify={notify} dark={dark} toggle={toggleDark}/>}
      </main>
    </div>
    <nav aria-label="Mobile navigation" className="bottom-nav">{navigation.map(({id,mobile,icon:Glyph})=>
      <button key={id} type="button" aria-current={id===page?'page':undefined} className={id===page?'active':''} onClick={()=>change(id)}>
        <span><Glyph size={20} strokeWidth={1.85}/></span>{mobile}
      </button>)}</nav>
    {sources&&<SourceDialog close={()=>setSources(false)} refresh={refresh} notify={notify}/>}
    {selected&&<JobDialog job={selected} hasCv={!!session.cv||!!session.roles} close={()=>setSelected(null)}
      tailor={()=>openStudio(selected)} review={()=>openReview(selected)} notify={notify} refresh={refresh}/>}
    {notification&&<Modal title="Workspace notifications" close={()=>setNotification(false)}>
      {currentDashboard?.activity.length?<ul className="notifications">{currentDashboard.activity.map((item,index)=>
        <li key={`${item.date}-${index}`}><span className="section-icon">{item.title.includes('Vacancies')?<RefreshCw size={17}/>:<ArrowDownToLine size={17}/>}</span>
          <div><strong>{item.title}</strong><p>{item.count && item.count>1?`${item.count} items · `:''}{formatDate(item.date)}</p></div></li>)}</ul>:
        <Empty icon={Bell} title="You’re all caught up" text="Feed refreshes and resume activity appear here."/>}
    </Modal>}
    {toast&&<LiveToast {...toast} close={()=>setToast(undefined)}/>}
  </div>;
}

createRoot(document.getElementById('root')!).render(<App/>);
