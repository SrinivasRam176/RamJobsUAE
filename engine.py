import json, re, sqlite3, urllib.request, urllib.parse, os
from pathlib import Path
from html import unescape
DB=Path(os.environ.get('JOB_AGENT_DB',str(Path.home()/'.uae-job-agent'/'jobs.db')))
def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE IF NOT EXISTS jobs (url TEXT PRIMARY KEY,title TEXT,company TEXT,location TEXT,description TEXT,status TEXT DEFAULT "New", notes TEXT DEFAULT "")'); return c

def clean(s): return re.sub(r'\s+',' ',unescape(re.sub(r'<[^>]*>',' ',s or ''))).strip()
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'PersonalJobAgent/0.1'}),timeout=20) as r: return json.load(r)
def discover(provider,board,company):
    board=board.strip()
    if not re.fullmatch(r'[\w-]+',board): raise ValueError('Use only the public board slug, not a URL.')
    if provider=='Greenhouse':
        data=fetch(f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true')['jobs']
        return [dict(url=j['absolute_url'],title=j['title'],company=company,location=j.get('location',{}).get('name',''),description=clean(j.get('content',''))) for j in data]
    data=fetch(f'https://api.lever.co/v0/postings/{board}?mode=json')
    return [dict(url=j['hostedUrl'],title=j['text'],company=company,location=j.get('categories',{}).get('location',''),description=clean(j.get('descriptionPlain') or j.get('description',''))) for j in data]
def is_uae(location): return bool(re.search(r'\b(?:uae|united arab emirates|dubai|abu dhabi|sharjah|ajman|fujairah|ras al khaimah|umm al quwain|al ain)\b',location,re.I))
def save(job):
    with connect() as c: c.execute('INSERT INTO jobs(url,title,company,location,description) VALUES (:url,:title,:company,:location,:description) ON CONFLICT(url) DO UPDATE SET title=excluded.title,company=excluded.company,location=excluded.location,description=excluded.description',job)
def jobs():
    with connect() as c: return [dict(r) for r in c.execute('SELECT * FROM jobs')]
def update(url,status,notes):
    with connect() as c: c.execute('UPDATE jobs SET status=?,notes=? WHERE url=?',(status,notes,url))
STOP=set('the and with for you your our are will have from that this job work role years experience skills about into who what all can must their team using ability knowledge strong preferred required'.split())
def tokens(s): return set(re.findall(r'[a-z][a-z0-9+#.\-]{2,}',s.lower()))-STOP
def match(cv,roles,job):
    wanted=tokens(roles); resume=tokens(cv); title=tokens(job['title']); desc=tokens(job['description']); common=resume & desc
    title_score=len(wanted & title)/max(1,len(wanted)) if wanted else len(resume & title)/max(1,len(title))
    desc_score=len(common)/max(1,len(desc))
    return round(100*(.55*min(1,title_score)+.45*min(1,desc_score))),sorted(common),sorted(desc-resume)[:20]
