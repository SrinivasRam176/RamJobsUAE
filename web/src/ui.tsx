import { useEffect, useRef, type ReactNode, type ButtonHTMLAttributes, type ComponentType } from 'react';
import { ArrowLeft, ArrowRight, BriefcaseBusiness, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, CircleAlert,
  Clock3, ExternalLink, MapPin, X } from 'lucide-react';
import type { Job } from './types';
import { labelInitials, safeLink } from './lib';

export type Icon = ComponentType<{size?: number; strokeWidth?: number; className?: string; 'aria-hidden'?: boolean}>;
export type Toast = (message: string, kind?: 'success' | 'error') => void;

export function Button({children, icon: Glyph, variant = 'secondary', className = '', ...props}:
  ButtonHTMLAttributes<HTMLButtonElement> & {icon?: Icon; variant?: 'primary' | 'secondary' | 'ghost'; children: ReactNode}) {
  return <button type="button" className={`btn btn-${variant} ${className}`} {...props}>
    {Glyph && <Glyph size={17} aria-hidden/>}{children}
  </button>;
}

export function IconButton({icon: Glyph, label, className = '', ...props}:
  ButtonHTMLAttributes<HTMLButtonElement> & {icon: Icon; label: string}) {
  return <button type="button" className={`icon-button ${className}`} aria-label={label} title={label} {...props}>
    <Glyph size={19} aria-hidden/>
  </button>;
}

export function Logo({compact = false}: {compact?: boolean}) {
  return <span className="brand"><img src="/icon.svg" width="38" height="38" alt=""/>
    {!compact && <span>RamJobs<span className="brand-uae">UAE</span></span>}
  </span>;
}

export function CompanyMark({company, size = 'standard'}: {company: string; size?: 'standard' | 'small' | 'large'}) {
  const tones = ['lavender', 'teal', 'orange', 'blue', 'pink'];
  const color = Array.from(company || 'RamJobsUAE').reduce((total, char) => total + char.charCodeAt(0), 0) % tones.length;
  return <span className={`company-mark ${tones[color]} ${size}`} aria-hidden>{labelInitials(company || 'Job')}</span>;
}

export function Pill({children, color = 'slate'}: {children: ReactNode; color?: 'slate' | 'green' | 'indigo' | 'amber' | 'red'}) {
  return <span className={`pill pill-${color}`}>{children}</span>;
}

export function MatchPill({score, hasCv}: {score: number; hasCv: boolean}) {
  if (!hasCv) return <Pill>CV needed</Pill>;
  return <Pill color={score >= 70 ? 'green' : score >= 40 ? 'indigo' : 'slate'}>{score}% match</Pill>;
}

export function LinkButton({url, children, className = ''}: {url?: string; children: ReactNode; className?: string}) {
  const href = safeLink(url);
  return href ? <a className={`btn btn-secondary ${className}`} href={href} target="_blank" rel="noreferrer noopener">
    {children}<ExternalLink size={14} aria-hidden/>
  </a> : null;
}

export function SectionHeading({title, subtitle, action}: {title: string; subtitle?: string; action?: ReactNode}) {
  return <div className="section-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>;
}

export function PageHeading({title, subtitle, action}: {title: string; subtitle?: string; action?: ReactNode}) {
  return <header className="page-heading"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{action}</header>;
}

export function Empty({title, text, children, icon: Glyph = BriefcaseBusiness}:
  {title: string; text: string; children?: ReactNode; icon?: Icon}) {
  return <div className="empty"><span className="empty-icon"><Glyph size={24} aria-hidden/></span>
    <h3>{title}</h3><p>{text}</p>{children}
  </div>;
}

export function Loading({cards = 3}: {cards?: number}) {
  return <div className="loading-grid" role="status" aria-label="Loading workspace">
    {Array.from({length: cards}, (_, index) => <div className="skeleton" key={index}/>)}
  </div>;
}

export function ErrorState({message, retry}: {message: string; retry?: () => void}) {
  return <div className="inline-error" role="alert"><CircleAlert size={20} aria-hidden/>
    <div><strong>Couldn’t load this view</strong><p>{message}</p></div>{retry && <Button onClick={retry}>Retry</Button>}
  </div>;
}

export function Field({label, children}: {label: string; children: ReactNode}) {
  return <label className="field"><span>{label}</span>{children}</label>;
}

export function Select({children, ...props}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <span className="select-wrap"><select {...props}>{children}</select><ChevronDown size={15} aria-hidden/></span>;
}

export function Pagination({page, total, size, onPage}: {page: number; total: number; size: number; onPage: (value:number) => void}) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (pages <= 1) return null;
  return <div className="pagination"><span>Page {page} of {pages}</span>
    <div><IconButton icon={ChevronLeft} label="Previous page" disabled={page <= 1} onClick={() => onPage(page-1)}/>
      <IconButton icon={ChevronRight} label="Next page" disabled={page >= pages} onClick={() => onPage(page+1)}/></div>
  </div>;
}

export function Modal({title, children, close, wide = false}: {title: string; children: ReactNode; close: () => void; wide?: boolean}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      dialog?.close();
      document.body.style.overflow = previous;
    };
  }, []);
  return <dialog ref={ref} aria-labelledby="dialog-heading" className={wide ? 'modal wide' : 'modal'}
    onCancel={event => {event.preventDefault(); close();}}
    onClick={event => {if (event.target === event.currentTarget) close();}}>
    <div className="modal-inner"><div className="modal-heading"><h2 id="dialog-heading">{title}</h2>
      <IconButton icon={X} label="Close dialog" onClick={close}/></div>{children}</div>
  </dialog>;
}

export function Location({value}: {value?: string}) {
  return <span className="location"><MapPin size={14} aria-hidden/>{value || 'Location unstated'}</span>;
}

export function JobRow({job, hasCv, onClick}: {job: Job; hasCv: boolean; onClick: () => void}) {
  return <button type="button" className="job-row" onClick={onClick}>
    <CompanyMark company={job.company}/><span className="row-copy"><strong>{job.title}</strong>
      <span>{job.company} <i/> {job.location || 'Location unstated'}</span></span>
    <MatchPill score={job.match.score} hasCv={hasCv}/><ArrowRight size={17} className="row-arrow" aria-hidden/>
  </button>;
}

export function LiveToast({message, kind, close}: {message: string; kind: 'success' | 'error'; close: () => void}) {
  const Glyph = kind === 'error' ? CircleAlert : CheckCircle2;
  return <aside className={`toast ${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
    <Glyph size={20} aria-hidden/><span>{message}</span><IconButton icon={X} label="Dismiss notification" onClick={close}/>
  </aside>;
}

export function Timeline({entries}: {entries: {date:string; title:string}[]}) {
  if (!entries.length) return <p className="muted">No recorded events for this vacancy.</p>;
  return <ol className="timeline">{entries.map((entry,index) => <li key={`${entry.date}-${index}`}>
    <Clock3 size={15} aria-hidden/><span>{entry.title}</span>
    <time dateTime={entry.date}>{new Date(entry.date).toLocaleString('en', {dateStyle:'medium', timeStyle:'short'})}</time>
  </li>)}</ol>;
}

export function Back({children, onClick}: {children: ReactNode; onClick: () => void}) {
  return <Button variant="ghost" icon={ArrowLeft} onClick={onClick}>{children}</Button>;
}
