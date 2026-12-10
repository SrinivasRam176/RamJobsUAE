import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BriefcaseBusiness, CalendarDays, ChartNoAxesColumnIncreasing,
  CheckCircle2, CircleDot, ClipboardCheck, FileText, Globe2, Search, Sparkles, Target } from 'lucide-react';
import { lazy, Suspense, useState } from 'react';
import type { Dashboard, Job, Session, Source } from './types';
import { formatDate, outcome } from './lib';
import { Button, CompanyMark, Empty, ErrorState, JobRow, Loading, Pill, SectionHeading } from './ui';

const ActivityChart = lazy(() => import('./activity-chart'));

function SourceHealth({sources, checked}: {sources: Source[]; checked: () => void}) {
  const [expanded,setExpanded] = useState(false);
  const view = expanded ? sources : sources.slice(0, 4);
  const checkedCount = sources.filter(source => source.date).length;
  return <section className="panel source-panel">
    <SectionHeading title="Source health" subtitle={`${checkedCount} of ${sources.length} feeds checked`} action={<span className="section-icon"><Globe2 size={18}/></span>}/>
    <div className="source-list">{view.map(source => <div className="source-row" key={`${source.company}-${source.provider}`}>
      <CompanyMark company={source.company} size="small"/><span><strong>{source.company}</strong><small>{source.provider}</small></span>
      {source.date ? <Pill color={source.error ? 'amber' : 'green'}><i className="status-dot"/>{source.error ? 'Check failed' : 'Healthy'}</Pill>
        : <Pill><i className="status-dot"/>Unchecked</Pill>}
    </div>)}</div>
    <div className="button-row">
      {sources.length > 4 && <Button variant="ghost" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}>
        {expanded?'Show fewer feeds':`Show all ${sources.length} feeds`}</Button>}
      <Button variant="ghost" onClick={checked}>Manage sources <ArrowRight size={15}/></Button>
    </div>
  </section>;
}

export function Home({session, data, error, retry, jobs, studio, tracker, openJob, refresh}:
  {session:Session; data?: Dashboard; error?: string; retry:()=>void; jobs:()=>void; studio:()=>void;
   tracker:()=>void; openJob:(job:Job)=>void; refresh:()=>void}) {
  const metrics = [
    {key:'jobs', title:'Jobs discovered', icon:BriefcaseBusiness, tone:'indigo', caption:'In your workspace'},
    {key:'eligible', title:'Eligible overseas', icon:Globe2, tone:'teal', caption:'Explicitly open'},
    {key:'matches', title:'High matches', icon:Target, tone:'green', caption:`${Math.max(70, data?.settings.match_threshold || 0)}% match and above`},
    {key:'resumes', title:'Tailored resumes', icon:FileText, tone:'rose', caption:'Files prepared'},
    {key:'applications', title:'Applications', icon:ClipboardCheck, tone:'blue', caption:'Recorded in tracker'},
    {key:'interviews', title:'Interviews', icon:CalendarDays, tone:'amber', caption:'In interview stage'},
  ] as const;
  const date = new Intl.DateTimeFormat('en', {weekday:'long', month:'short', day:'numeric'}).format(new Date());
  return <div className="page home-page">
    <div className="day-heading"><h1>Overview</h1><span><CalendarDays size={16}/> {date}</span></div>
    <section className="hero">
      <div className="hero-copy"><h2>Welcome back, {session.name}.</h2>
        <p>Find UAE roles that fit, tailor your resume, and keep every application in view.</p>
        <div className="button-row"><Button variant="primary" icon={Search} onClick={jobs}>Explore jobs</Button>
          <Button variant="ghost" icon={Sparkles} onClick={studio}>Open AI Studio <ArrowRight size={16}/></Button></div>
      </div>
      <div className="hero-art" aria-hidden="true">
        <div className="orbit orbit-1"/><div className="orbit orbit-2"/><div className="orbit orbit-3"/>
        <div className="hero-tile hero-main"><BriefcaseBusiness size={44} strokeWidth={1.4}/></div>
        <div className="hero-tile hero-tile-top"><Sparkles size={21}/></div>
        <div className="hero-tile hero-tile-end"><CheckCircle2 size={20}/></div>
        <i className="art-dot dot1"/><i className="art-dot dot2"/><i className="art-dot dot3"/>
      </div>
    </section>
    {error ? <ErrorState message={error} retry={retry}/> : !data ? <Loading cards={6}/> : <>
      <div className="metrics" aria-label="Workspace statistics">{metrics.map(({key,title,icon:Glyph,tone,caption}) => <article className="metric" key={key}>
        <div className={`metric-icon ${tone}`}><Glyph size={18} strokeWidth={1.9}/></div>
        <span className="metric-title">{title}</span><strong>{data.stats[key].toLocaleString('en')}</strong><small>{caption}</small>
      </article>)}</div>
      <div className="home-grid">
        <section className="panel recommend">
          <SectionHeading title="Recommended for you" subtitle={session.cv ? 'Ranked against your current CV and target role' : 'Add a CV to see personalised match scores'}
            action={<Button variant="ghost" className="subtle-action" onClick={jobs}>View all <ArrowUpRight size={15}/></Button>}/>
          {data.recommendations.length ? <div className="job-list">{data.recommendations.map(job =>
            <JobRow key={job.key} job={job} hasCv={!!session.cv} onClick={() => openJob(job)}/>)}</div>
            : <Empty icon={Target} title="Your recommendations start here" text="Refresh public employer feeds to find roles for your workspace.">
              <Button variant="primary" onClick={refresh}>Choose sources</Button></Empty>}
        </section>
        <section className="panel activity-panel">
          <SectionHeading title="Daily activity" subtitle="Workspace events over the last 7 days" action={<span className="section-icon"><ChartNoAxesColumnIncreasing size={17}/></span>}/>
          <div className="chart-legend"><span><i className="chart-dot discovery"/>Jobs refreshed</span><span><i className="chart-dot resumes"/>Resumes</span>
            <span><i className="chart-dot applications"/>Email attempts</span></div>
          <Suspense fallback={<Loading cards={1}/>}><ActivityChart days={data.days}/></Suspense>
        </section>
        <section className="panel recent-panel">
          <SectionHeading title="Recent applications" subtitle="Activity in your application pipeline"
            action={<Button variant="ghost" className="subtle-action" onClick={tracker}>Open tracker <ArrowUpRight size={15}/></Button>}/>
          {data.recent.length ? <div className="job-list">{data.recent.map(job => <button key={job.key} type="button" className="job-row" onClick={() => openJob(job)}>
            <CompanyMark company={job.company} size="small"/><span className="row-copy"><strong>{job.title}</strong>
              <span>{job.company} <i/> {formatDate(job.timeline[0]?.date)}</span></span>
            <Pill color={job.delivery === 'failed' ? 'red' : job.stage === 'Interview' ? 'green' : 'indigo'}>
              {outcome(job.delivery) || job.stage || 'In review'}</Pill><ArrowDownRight className="row-arrow" size={16}/>
          </button>)}</div> : <Empty icon={Activity} title="No recent applications" text="Shortlist a vacancy to start tracking your progress."/>}
        </section>
        <SourceHealth sources={data.sources} checked={refresh}/>
      </div>
      {!data.durable && <p className="workspace-status"><CircleDot size={13}/> SQLite workspace connected</p>}
    </>}
  </div>;
}
