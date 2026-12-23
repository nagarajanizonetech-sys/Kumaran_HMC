import { useEffect, useMemo, useState } from 'react';
import { addDays, format, isSameDay, startOfDay, subDays } from 'date-fns';
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Activity, CalendarDays, CreditCard, Users } from 'lucide-react';
import type { ReportSummary } from '../../services/api/contracts';
import { DATA_MODE } from '../../services/repositories/mode';
import { useHospitalData } from '../../services/mock/DemoProvider';
import { money, patientInvoiceTotals } from '../../utils/format';
import { PageHeading, PatientCell } from '../../components/shared/Primitives';
import { Badge, statusTone } from '../../components/ui/Badge';
import { Card, SectionHeading, StatCard } from '../../components/ui/Card';
import { EmptyState } from '../../components/ui/EmptyState';
import { TablePagination, usePagination } from '../../components/ui/Pagination';

export function ReportsPage() {
  const { state, repository } = useHospitalData();
  const [from, setFrom] = useState(format(subDays(new Date(), 6), 'yyyy-MM-dd'));
  const [to, setTo] = useState(format(new Date(), 'yyyy-MM-dd'));
  const [apiSummary, setApiSummary] = useState< (ReportSummary & { departmentBreakdown?: { name: string; completed: number }[]; daily?: any[] }) | null>(null);

  useEffect(() => {
    if (DATA_MODE !== 'api' || !repository.getReportSummary) return;
    let active = true;
    repository
      .getReportSummary({ from, to, department: 'orthopaedics' })
      .then((res: any) => {
        if (active) setApiSummary(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [from, to, repository, state.invoices.length, state.queue.length]);
  const start = startOfDay(new Date(`${from}T00:00:00`));
  const end = addDays(startOfDay(new Date(`${to}T00:00:00`)), 1);
  const inRange = (value: string) => { const date = new Date(value); return date >= start && date < end; };
  const patients = state.patients.filter((patient) => inRange(patient.registeredAt));
  const queueEntries = state.queue.filter((item) => inRange(item.arrivalAt));
  const completedVisits = queueEntries.filter((item) => item.status === 'Completed').length;
  const invoices = state.invoices.filter((invoice) => inRange(invoice.date));
  const collections = invoices.reduce((sum, invoice) => sum + invoice.payments.filter((payment) => inRange(payment.paidAt)).reduce((subtotal, payment) => subtotal + payment.amount, 0), 0);
  const outstanding = invoices.reduce((sum, invoice) => sum + patientInvoiceTotals(invoice).balance, 0);
  const followups = state.followUps.filter((item) => inRange(`${item.date}T00:00:00`));
  const followupCompletion = followups.length ? Math.round(followups.filter((item) => item.status === 'Completed').length / followups.length * 100) : 0;
  const trend = useMemo(() => {
    const days = Math.min(14, Math.max(1, Math.round((end.getTime() - start.getTime()) / 86_400_000)));
    return Array.from({ length: days }, (_, index) => {
      const day = addDays(start, index); const label = format(day, 'd MMM');
      const registrations = state.patients.filter((item) => isSameDay(new Date(item.registeredAt), day)).length;
      const queueCount = state.queue.filter((item) => isSameDay(new Date(item.arrivalAt), day)).length;
      const collected = state.invoices.flatMap((invoice) => invoice.payments).filter((item) => isSameDay(new Date(item.paidAt), day)).reduce((sum, item) => sum + item.amount, 0);
      return { day: label, registrations, queue: queueCount, collections: collected };
    });
  }, [end, start, state.queue, state.invoices, state.patients]);
  const methodData = useMemo(() => {
    const methods = ['Cash', 'UPI', 'GPay', 'PhonePe', 'Card', 'Other'] as const;
    const palette = ['#17324D', '#177E89', '#58A7A9', '#7E9DB1', '#BED9DB', '#D9E4E7'];
    return methods.map((method, index) => ({ name: method, value: invoices.flatMap((invoice) => invoice.payments).filter((payment) => payment.method === method).reduce((sum, payment) => sum + payment.amount, 0), color: palette[index] })).filter((item) => item.value > 0);
  }, [invoices]);
  const visitTypeActivity = (['New', 'Follow-up', 'Walk-in'] as const).map((visitType) => ({
    name: visitType,
    queued: queueEntries.filter((item) => item.visitType === visitType).length,
    completed: queueEntries.filter((item) => item.visitType === visitType && item.status === 'Completed').length,
  }));
  const openInvoices = useMemo(() => invoices.filter((invoice) => patientInvoiceTotals(invoice).balance > 0), [invoices]);
  const { page, setPage, pageSize, setPageSize, pagedItems, total } = usePagination(openInvoices, 5);
  return <>
    <PageHeading eyebrow="Reception · Insights" title="Reports" description="Operational summaries and analytics for registrations, visits, and revenue." />
    <Card className="report-filters"><div className="report-filter-grid"><div className="field"><label htmlFor="report-from">From</label><input id="report-from" className="control" type="date" value={from} onChange={(event) => setFrom(event.target.value)} /></div><div className="field"><label htmlFor="report-to">To</label><input id="report-to" className="control" type="date" min={from} value={to} onChange={(event) => setTo(event.target.value)} /></div><div className="report-range-label"><CalendarDays size={14} /> {from} — {to}</div></div></Card>
    <div className="stats-grid"><StatCard label="Patient registrations" value={apiSummary ? apiSummary.registrations : patients.length} hint="In selected period" icon={<Users size={16} />} /><StatCard label="Completed visits" value={apiSummary ? apiSummary.completedVisits : completedVisits} hint="Queue entries completed" icon={<Activity size={16} />} /><StatCard label="Collections" value={money(apiSummary ? apiSummary.collections : collections)} hint="Payments in selected period" icon={<CreditCard size={16} />} /><StatCard label="Outstanding invoices" value={money(apiSummary ? apiSummary.outstandingBalance : outstanding)} hint="Balance within date range" icon={<CreditCard size={16} />} /><StatCard label="Follow-up completion" value={`${apiSummary ? apiSummary.followUpCompletion : followupCompletion}%`} hint={`${followups.filter((item) => item.status === 'Completed').length} completed in period`} icon={<Activity size={16} />} /></div>
    <div className="content-grid">
      <Card><SectionHeading title="Registrations & queue visits" subtitle="Daily activity within the selected date range" /><div className="chart-box"><ResponsiveContainer width="100%" height="100%"><LineChart data={trend} margin={{ top: 7, right: 8, left: -18, bottom: 0 }}><CartesianGrid stroke="#EAF0F2" vertical={false} /><XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: '#64748B', fontSize: 9 }} /><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: '#64748B', fontSize: 9 }} /><Tooltip contentStyle={{ borderRadius: 10, borderColor: '#DCE5E9', fontSize: 10 }} /><Legend wrapperStyle={{ fontSize: 10 }} /><Line type="monotone" dataKey="registrations" stroke="#177E89" strokeWidth={2.5} dot={{ r: 3 }} /><Line type="monotone" dataKey="queue" name="Queue visits" stroke="#17324D" strokeWidth={2.5} dot={{ r: 3 }} /></LineChart></ResponsiveContainer></div></Card>
      <Card><SectionHeading title="Collections over time" subtitle="Captured payments by day" /><div className="chart-box"><ResponsiveContainer width="100%" height="100%"><BarChart data={trend} margin={{ top: 7, right: 5, left: -15, bottom: 0 }}><CartesianGrid stroke="#EAF0F2" vertical={false} /><XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: '#64748B', fontSize: 9 }} /><YAxis tickFormatter={(value: number) => `${Math.round(value / 1000)}k`} axisLine={false} tickLine={false} tick={{ fill: '#64748B', fontSize: 9 }} /><Tooltip formatter={(value) => money(Number(value))} contentStyle={{ borderRadius: 10, borderColor: '#DCE5E9', fontSize: 10 }} /><Bar dataKey="collections" name="Collected" fill="#177E89" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div></Card>
    </div>
    <div className="content-grid equal">
      <Card><SectionHeading title="Visit type activity" subtitle="Orthopaedics queue entries and completed visits" /><div className="chart-box"><ResponsiveContainer width="100%" height="100%"><BarChart data={visitTypeActivity} margin={{ top: 5, right: 5, left: -16, bottom: 0 }}><CartesianGrid stroke="#EAF0F2" vertical={false} /><XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: '#64748B', fontSize: 10 }} /><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: '#64748B', fontSize: 9 }} /><Tooltip contentStyle={{ borderRadius: 10, borderColor: '#DCE5E9', fontSize: 10 }} /><Legend wrapperStyle={{ fontSize: 10 }} /><Bar dataKey="queued" name="Queued" fill="#177E89" radius={[5, 5, 0, 0]} /><Bar dataKey="completed" name="Completed" fill="#17324D" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div></Card>
      <Card><SectionHeading title="Payment methods" subtitle="Amount recorded by tender type" />{methodData.length ? <><div className="chart-box"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={methodData} dataKey="value" nameKey="name" innerRadius={48} outerRadius={76} paddingAngle={2}>{methodData.map((entry) => <Cell key={entry.name} fill={entry.color} />)}</Pie><Tooltip formatter={(value) => money(Number(value))} contentStyle={{ borderRadius: 10, borderColor: '#DCE5E9', fontSize: 10 }} /></PieChart></ResponsiveContainer></div><div className="chart-legend">{methodData.map((item) => <span key={item.name}><i className="legend-dot" style={{ background: item.color }} />{item.name} · {money(item.value)}</span>)}</div></> : <EmptyState title="No payments in this period" message="Recorded payment methods will appear when dates include a payment." />}</Card>
    </div>
    <Card padded={false}><div style={{ padding: '18px 20px 0' }}><SectionHeading title="Outstanding invoices" subtitle="Open balances from the selected period" /></div>{openInvoices.length ? <><div className="table-wrap responsive-cards"><table className="data-table"><thead><tr><th className="serial-col">S.No</th><th>Invoice</th><th>Patient</th><th>Department</th><th>Balance</th><th style={{ textAlign: 'center', width: 110 }}>Status</th></tr></thead><tbody>{pagedItems.map((invoice, index) => { const patient = state.patients.find((person) => person.id === invoice.patientId); const totals = patientInvoiceTotals(invoice); const serialNo = (page - 1) * pageSize + index + 1; return <tr key={invoice.id}><td className="serial-cell">{serialNo}</td><td>{invoice.id}</td><td><PatientCell name={patient?.fullName ?? 'Patient'} id={patient?.id ?? invoice.patientId} /></td><td>Orthopaedics</td><td>{money(totals.balance)}</td><td style={{ textAlign: 'center' }}><Badge tone={statusTone(totals.status)}>{totals.status}</Badge></td></tr>; })}</tbody></table></div>
    <TablePagination page={page} pageSize={pageSize} total={total} onPageChange={setPage} onPageSizeChange={setPageSize} />
    </> : <EmptyState title="No outstanding invoices" message="No unpaid balances fall within the selected date range." />}</Card>
  </>;
}
