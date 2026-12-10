export const UAE_LOCATIONS = [
  'United Arab Emirates', 'Dubai', 'Abu Dhabi', 'Sharjah', 'Ajman', 'Fujairah',
  'Ras Al Khaimah', 'Umm Al Quwain', 'Al Ain',
];

export function portalSearchLinks(role: string, location = UAE_LOCATIONS[0]) {
  const keywords = role.trim().replace(/\s+/g, ' ');
  const slug = keywords.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const linkedin = new URLSearchParams({location});
  if (keywords) linkedin.set('keywords', keywords);
  const indeed = new URLSearchParams({q: keywords, l: location});
  const jooble = new URLSearchParams({ukw: keywords, rgn: location});
  const bayt = keywords ? '?' + new URLSearchParams({q: keywords}) : '';
  return [
    {name: 'Naukrigulf UAE', url: `https://www.naukrigulf.com/${slug ? slug + '-' : ''}jobs-in-uae`},
    {name: 'LinkedIn UAE', url: `https://www.linkedin.com/jobs/search/?${linkedin}`},
    {name: 'Indeed UAE', url: `https://ae.indeed.com/jobs?${indeed}`},
    {name: 'Bayt UAE', url: `https://www.bayt.com/en/uae/jobs/${bayt}`},
    {name: 'Jooble UAE', url: `https://ae.jooble.org/SearchResult?${jooble}`},
    {name: 'GulfTalent UAE', url: 'https://www.gulftalent.com/uae/jobs'},
    {name: 'dubizzle Jobs', url: 'https://www.dubizzle.com/jobs/'},
    {name: 'foundit Gulf', url: 'https://www.founditgulf.com/'},
    {name: 'Dubai Careers', url: 'https://dubaicareers.ae/en/Pages/default.aspx'},
  ];
}
