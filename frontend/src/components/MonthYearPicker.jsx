const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

const SELECT_CLASS = "bg-panel2 border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink outline-none focus:border-signal";

export default function MonthYearPicker({ year, month, onChange }) {
  const currentYear = new Date().getFullYear();
  const years = [currentYear, currentYear - 1];
  return (
    <div className="flex items-center gap-1.5">
      <select aria-label="Month" value={month} onChange={(e) => onChange(year, Number(e.target.value))} className={SELECT_CLASS}>
        {MONTH_NAMES.map((m, i) => (
          <option key={m} value={i + 1}>{m}</option>
        ))}
      </select>
      <select aria-label="Year" value={year} onChange={(e) => onChange(Number(e.target.value), month)} className={SELECT_CLASS}>
        {years.map((y) => (
          <option key={y} value={y}>{y}</option>
        ))}
      </select>
    </div>
  );
}
