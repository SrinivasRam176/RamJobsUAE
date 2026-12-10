import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Dashboard } from './types';

export default function ActivityChart({days}: {days:Dashboard['days']}) {
  return (
          <div className="activity-chart" role="img" aria-label={days.map(day =>
            `${day.day}: ${day.discovery} jobs, ${day.resumes} resumes, ${day.applications} email attempts`).join('; ')}>
            <ResponsiveContainer width="100%" height={205}>
              <AreaChart data={days} margin={{top:10, left:-23, right:6, bottom:2}}>
                <defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#7165f1" stopOpacity={.24}/><stop offset="100%" stopColor="#7165f1" stopOpacity={.02}/>
                </linearGradient></defs>
                <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 4"/>
                <XAxis dataKey="day" axisLine={false} tickLine={false} tick={{fill:'var(--muted)',fontSize:11}}/>
                <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{fill:'var(--muted)',fontSize:10}} domain={[0,'auto']}/>
                <Tooltip contentStyle={{background:'var(--surface)',border:'1px solid var(--line)',borderRadius:12,color:'var(--ink)'}}/>
                <Area name="Jobs refreshed" type="monotone" dataKey="discovery" stroke="#6d5df2" strokeWidth={2.5} fill="url(#chart-fill)" isAnimationActive={false}/>
                <Area name="Resumes" type="monotone" dataKey="resumes" stroke="#16866a" strokeWidth={2} fill="none" isAnimationActive={false}/>
                <Area name="Email attempts" type="monotone" dataKey="applications" stroke="#b77918" strokeWidth={2} fill="none" isAnimationActive={false}/>
              </AreaChart>
            </ResponsiveContainer>
          </div>
  );
}
