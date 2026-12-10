import streamlit as st
from engine import *
from io import BytesIO
st.set_page_config(page_title='UAE Job Agent',layout='wide')
st.title('UAE Job Agent'); st.caption('Local MVP • Review before applying • No paid AI required')
with st.sidebar:
    st.header('Your profile'); roles=st.text_input('Target roles / keywords'); uploaded=st.file_uploader('CV (PDF, DOCX or TXT)',type=['pdf','docx','txt']); cv=st.text_area('Or paste CV text',height=150)
    if uploaded:
        try:
            if uploaded.name.lower().endswith('.pdf'):
                from pypdf import PdfReader
                cv='\n'.join(p.extract_text() or '' for p in PdfReader(uploaded).pages)
            elif uploaded.name.lower().endswith('.docx'):
                from docx import Document
                cv='\n'.join(p.text for p in Document(uploaded).paragraphs)
            else: cv=uploaded.getvalue().decode('utf-8',errors='replace')
            st.caption(f'Extracted {len(cv)} characters. Scanned PDFs may need pasted text.')
        except Exception as e: st.error(str(e))
    uae_only=st.checkbox('Only UAE locations',True)
    st.caption('CV stays in session memory; job records and your notes are saved locally.')
a,b=st.tabs(['Discover / import','Review / track'])
with a:
    st.subheader('Public company job boards')
    st.write('Enter a company’s public Greenhouse or Lever board slug. No accounts or scraping of restricted portals.')
    with st.form('discover'):
        provider=st.selectbox('Provider',['Greenhouse','Lever']); board=st.text_input('Board slug'); company=st.text_input('Company name'); go=st.form_submit_button('Fetch vacancies')
        if go:
            try:
                result=discover(provider,board,company or board); selected=[j for j in result if not uae_only or is_uae(j['location'])]
                for j in selected: save(j)
                st.success(f'Imported {len(selected)} of {len(result)} public vacancies (duplicates merged).')
            except Exception as e: st.error(f'Fetch failed: {e}')
    st.subheader('Add a vacancy from any job site')
    with st.form('manual'):
        url=st.text_input('Original application URL'); title=st.text_input('Job title'); co=st.text_input('Employer'); loc=st.text_input('Location'); desc=st.text_area('Job description'); add=st.form_submit_button('Save job')
        if add:
            if urllib.parse.urlparse(url).scheme not in ('https','http') or not urllib.parse.urlparse(url).netloc or not title: st.error('Enter a valid web URL and job title.')
            else: save(dict(url=url,title=title,company=co,location=loc,description=desc)); st.success('Saved.')
with b:
    alljobs=jobs(); filtered=[j for j in alljobs if not uae_only or is_uae(j['location'])]; ranked=sorted(filtered,key=lambda j:match(cv,roles,j)[0],reverse=True)
    cols=st.columns(3); cols[0].metric('Saved jobs',len(alljobs)); cols[1].metric('UAE / filtered',len(filtered)); cols[2].metric('Marked applied',sum(j['status']=='Applied' for j in alljobs))
    st.caption('Match score is a simple keyword heuristic, not a hiring probability or an AI assessment.')
    import csv
    out=__import__('io').StringIO(); fields=['title','company','location','url','status','notes','description']; writer=csv.DictWriter(out,fieldnames=fields); writer.writeheader(); writer.writerows(alljobs); st.download_button('Export tracker CSV',out.getvalue(),'applications.csv','text/csv')
    for j in ranked:
        score,common,missing=match(cv,roles,j)
        with st.expander(f"{j['title']} | {j['company']} | {score}% keyword score | {j['status']}"):
            st.write(j['location']); st.write(j['description']); st.write('CV keyword overlap: '+', '.join(common)); st.caption('Other job terms to review (not necessarily missing skills): '+', '.join(missing))
            st.link_button('Open original application',j['url']); statuses=['New','Shortlisted','Applied','Interview','Rejected','Skipped']; key=j['url']; status=st.selectbox('Status',statuses,index=statuses.index(j['status']),key='s'+key); notes=st.text_area('Notes / submission confirmation',j['notes'],key='n'+key)
            if st.button('Save status',key='b'+key): update(key,status,notes); st.rerun()
