// Team extensions (spec 2026-12-23-team-editor): the admin adds a new employee's extension and work hours here,
// then creates the login. Of the extensions in the config files only the hours can be changed.
import { useEffect, useState } from "react";
import { api, type TeamHours, type TeamPage, type TeamRow } from "./api";
import { formatDateTime } from "./format";
import { TEAM_LABEL } from "./KpiPage";

const DAYS: [string, string][] = [["saturday", "السبت"], ["sunday", "الأحد"], ["monday", "الاثنين"], ["tuesday", "الثلاثاء"],
  ["wednesday", "الأربعاء"], ["thursday", "الخميس"], ["friday", "الجمعة"]];
const DAY_LABEL = Object.fromEntries(DAYS);
const TIMES: [keyof Omit<TeamHours, "days_off">, string][] = [["start", "بداية العمل"], ["day_end", "آخر وقت لمكالمات اليوم"],
  ["missed_until", "آخر وقت لاحتساب الفائتة"], ["form_due", "آخر موعد للنماذج"]];
const EMPTY: TeamHours = { start: "", day_end: "", missed_until: "", form_due: "", days_off: [] };

interface Props { team: TeamPage; run: (f: () => Promise<unknown>) => Promise<boolean>; error: string }

export function TeamPanel({ team, run, error }: Props) {
  const [ext, setExt] = useState("");
  const [name, setName] = useState(team.hours_team);
  const [hours, setHours] = useState<TeamHours>(EMPTY);
  const [edit, setEdit] = useState<{ ext: string; since: string | null; hours: TeamHours } | null>(null);
  const [note, setNote] = useState("");
  const [failed, setFailed] = useState(false);   // the last action here was refused: show why here, not only at the page top
  // the chosen extension can leave the list after a refresh
  useEffect(() => { if (ext && !team.phones.some((p) => p.ext === ext)) setExt(""); }, [team, ext]);

  const label = (t: string) => TEAM_LABEL[t] ?? t;
  const full = (h: TeamHours) => TIMES.every(([k]) => h[k]);
  const needHours = name === team.hours_team;
  const say = async (f: () => Promise<string>) => {
    setNote("");
    setFailed(false);
    setFailed(!(await run(async () => setNote(await f()))));
  };
  const message = failed && error ? <div className="error" role="alert">{error}</div>
    : note ? <p className="muted" role="status">{note}</p> : null;

  const add = () => {
    const who = team.phones.find((p) => p.ext === ext)?.name;
    if (!window.confirm(`إضافة التحويلة ${ext}${who ? ` (${who})` : ""} إلى ${label(name)}؟ ستُحفظ مكالماتها وتسجيلاتها من اليوم ويراها المشرفون.`)) return;
    say(async () => {
    const r = await api.addTeamExt(ext, name, needHours ? hours : null);
    setExt(""); setHours(EMPTY);
    return `أُضيفت التحويلة ${r.ext}. ` + (r.loading ? "يجري تحميل مكالمات اليوم. " : "تعذر بدء تحميل مكالمات اليوم؛ اضغط «تحميل مكالمات اليوم». ")
      + "الخطوة التالية: أنشئ حساب الموظف من «مستخدم جديد».";
    });
  };
  const rejudged = (since: string | null) => `ستُحسب المكالمات الفائتة والنماذج ونسبة الأداء من جديد بهذه المواعيد لكل الأيام${since ? ` منذ ${since}` : " السابقة"}، وليس من اليوم فقط. التقارير المحفوظة سابقًا لا تتغير.`;
  const saveHours = () => {
    if (!edit || !window.confirm(`تغيير مواعيد ${edit.ext}؟ ${rejudged(edit.since)}`)) return;
    say(async () => {
      await api.saveTeamHours(edit.ext, edit.hours);
      setEdit(null);
      return `حُفظت مواعيد ${edit.ext}.`;
    });
  };
  const undo = (r: TeamRow) => {
    if (!window.confirm(`التراجع عن إضافة التحويلة ${r.ext}؟ مكالماته تخرج من أرقام الفريق ولا تُحمَّل بقية تسجيلاتها، وما حُمّل يبقى في السجل حتى تحذفه.`)) return;
    say(async () => { await api.undoTeamExt(r.ext); return `أُلغيت إضافة ${r.ext}.`; });
  };

  return (
    <section className="panel">
      <h2>تحويلات الفريق</h2>
      {message}
      <div className="table-wrap"><table>
        <thead><tr><th>التحويلة</th><th>الاسم</th><th>الفريق</th><th>من يوم</th><th>المواعيد</th><th>الراحة</th><th></th></tr></thead>
        <tbody>{team.rows.map((r) => (
          <tr key={r.ext}>
            <td className="num">{r.ext}</td><td>{r.name || "–"}</td><td>{label(r.team)}</td>
            <td className="num nowrap">{r.joined ?? "–"}</td>
            <td className="nowrap">{r.hours ? <>البداية {r.hours.start}، مكالمات اليوم حتى {r.hours.day_end}<br />
              <span className="muted small">الفائتة تُحتسب حتى {r.hours.missed_until}، النماذج حتى {r.hours.form_due}{r.changed && " (عُدّلت من هذه الصفحة)"}</span></> : "–"}</td>
            <td>{r.hours?.days_off.map((d) => DAY_LABEL[d] ?? d).join("، ") || "–"}</td>
            <td>
              {r.can_edit && <button className="link" onClick={() => setEdit({ ext: r.ext, since: r.hours_since, hours: r.hours ?? EMPTY })}>تعديل المواعيد</button>}
              {r.today && <button className="link" onClick={() => say(async () => { await api.loadTeamToday(r.ext); return "طُلب تحميل مكالمات اليوم."; })}>تحميل مكالمات اليوم</button>}
              {r.today && <button className="link" onClick={() => undo(r)}>تراجع عن الإضافة</button>}
              {!r.can_edit && !r.page && <span className="muted small">بلا مواعيد</span>}
            </td>
          </tr>
        ))}</tbody>
      </table></div>

      {edit && (
        <form onSubmit={(e) => { e.preventDefault(); saveHours(); }}>
          <h3>مواعيد {edit.ext}</h3>
          <HoursFields value={edit.hours} onChange={(h) => setEdit({ ...edit, hours: h })} />
          {failed && message}
          <p className="muted small">{rejudged(edit.since)}</p>
          <div className="filter-actions">
            <button className="primary" disabled={!full(edit.hours)}>حفظ المواعيد</button>
            <button type="button" onClick={() => setEdit(null)}>إلغاء</button>
          </div>
        </form>
      )}

      <h3>إضافة تحويلة موظف جديد</h3>
      <form onSubmit={(e) => { e.preventDefault(); add(); }}>
        <div className="filters">
          <label>التحويلة
            <select value={ext} onChange={(e) => setExt(e.target.value)}>
              <option value="">اختر التحويلة</option>
              {team.phones.map((p) => <option key={p.ext} value={p.ext}>{p.ext}{p.name ? ` – ${p.name}` : ""}</option>)}
            </select>
          </label>
          <label>الفريق
            <select value={name} onChange={(e) => setName(e.target.value)}>
              {team.teams.map((t) => <option key={t} value={t}>{label(t)}</option>)}
            </select>
          </label>
        </div>
        {needHours ? <>
          <p className="small">نفس مواعيد:{" "}
            {team.rows.filter((r) => r.hours).map((r) => (
              <button key={r.ext} type="button" className="link" onClick={() => setHours(r.hours!)}>{r.ext}{r.name ? ` ${r.name}` : ""}</button>
            ))}
          </p>
          <HoursFields value={hours} onChange={setHours} />
          <p className="muted small">يجب أن تكون التحويلة ضمن طابور خدمة العملاء في السنترال: المكالمات التي تُغلق في الانتظار أثناء مواعيده تُحتسب عليه.</p>
        </> : <p className="muted small">بلا مواعيد: النماذج حتى 21:30 كل يوم، ولا تظهر له نسبة الأداء (مثل 116).</p>}
        <p className="muted small">يبدأ الاحتساب من الساعة 00:00 اليوم. المكالمات الأقدم لا يُطلب لها نموذج.</p>
        <div className="filter-actions"><button className="primary" disabled={!ext || (needHours && !full(hours))}>إضافة إلى الفريق</button></div>
        {failed && message}
      </form>
      <p className="muted small">
        لا تجد التحويلة؟ أضفها في السنترال أولًا ثم{" "}
        <button className="link" onClick={() => say(async () => { await api.refreshPhones(); return "طُلب تحديث القائمة. أعد فتح الصفحة بعد دقيقة."; })}>حدّث القائمة من السنترال</button>
        {" "}(آخر تحديث: {team.synced_at ? formatDateTime(team.synced_at) : "–"}؛ آخر تحميل لمكالمات يوم الإضافة: {team.loaded_at ? formatDateTime(team.loaded_at) : "–"}).
        تحويلات مشرفي الفروع وحسابات المشرفين لا تظهر هنا.
      </p>
    </section>
  );
}

function HoursFields({ value, onChange }: { value: TeamHours; onChange: (h: TeamHours) => void }) {
  const toggle = (d: string) => onChange({ ...value,
    days_off: value.days_off.includes(d) ? value.days_off.filter((x) => x !== d) : [...value.days_off, d] });
  return <>
    <div className="filters">
      {TIMES.map(([k, text]) => (
        <label key={k}>{text} <input type="time" value={value[k]} onChange={(e) => onChange({ ...value, [k]: e.target.value })} /></label>
      ))}
    </div>
    <p className="muted small">«آخر وقت لمكالمات اليوم» ليس موعد الانصراف: نموذج المكالمة التي تأتي بعده يُطلب في يوم العمل التالي، ومعاودة الاتصال بالفائتة تُحتسب إذا تمت قبله.</p>
    <p className="small days">أيام راحته (الجمعة إجازة للجميع):{" "}
      {DAYS.filter(([d]) => d !== "friday").map(([d, text]) => (
        <label key={d}><input type="checkbox" checked={value.days_off.includes(d)} onChange={() => toggle(d)} /> {text}{" "}</label>
      ))}
    </p>
  </>;
}
