import { useEffect, useState } from "react";
import { api, money } from "./api.js";

export default function Breakdown({ data, shortDate }) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let stale = false;
    setError("");
    api(`/period/${data.period}/breakdown`).then(
      (d) => !stale && setDetail(d),
      (e) => !stale && setError(e.message),
    );
    return () => {
      stale = true;
    };
  }, [data]);

  if (error)
    return (
      <p role="alert" className="error">
        {error}
      </p>
    );
  if (!detail) return <p className="muted">Cargando…</p>;

  const b = detail.balances;
  const section = (s, sign = "") => <Section key={s.key} section={s} sign={sign} shortDate={shortDate} />;

  return (
    <div className="breakdown">
      <Card title="Saldo actual" total={b.current_bcc} note="Cuenta corriente, solo lo ya pagado.">
        {section(detail.income_paid, "+")}
        {section(detail.expense_paid, "−")}
      </Card>

      <Card title="Ingresos pendientes" total={b.income_unpaid} note="Por recibir en este período.">
        {section(detail.income_unpaid)}
      </Card>

      <Card
        title="Comprometido"
        total={b.committed}
        tone="warn"
        note="Lo ingresado en las tarjetas (pagado o no) más los egresos pendientes. Cada grupo cuenta lo mayor entre su gasto esperado y lo ingresado."
      >
        {section(detail.tcn)}
        {section(detail.tci)}
        {section(detail.cc_unpaid)}
        {detail.ignored.total !== 0 && (
          <>
            <p className="warn small">⚠ Gastos pendientes de cuenta corriente fuera de “Egresos”: no se están sumando.</p>
            {section(detail.ignored)}
          </>
        )}
      </Card>

      <Card
        title="Real esperado"
        total={b.real_expected}
        tone={b.real_expected < 0 ? "neg" : "pos"}
        note={b.real_expected < 0 ? "⚠ Usarías el sueldo siguiente." : "Lo que quedaría al cierre del período."}
      >
        <Line label="Saldo actual" value={b.current_bcc} />
        <Line label="+ Ingresos pendientes" value={b.income_unpaid} />
        <Line label="− Comprometido" value={b.committed} />
      </Card>
    </div>
  );
}

function Card({ title, total, tone = "", note, children }) {
  return (
    <section className="card panel">
      <div className="card-head">
        <h2>{title}</h2>
        <strong className={tone}>{money(total)}</strong>
      </div>
      <p className="muted small">{note}</p>
      {children}
    </section>
  );
}

function Line({ label, hint, value }) {
  return (
    <div className="line">
      <span>
        {label}
        {hint && <div className="muted small">{hint}</div>}
      </span>
      <span>{money(value)}</span>
    </div>
  );
}

// A subtotal that opens into its groups, and each group into its rows.
function Section({ section, sign, shortDate }) {
  return (
    <details open={section.groups.length > 0}>
      <summary>
        <span>
          {sign} {section.label}
        </span>
        <span>{money(section.total)}</span>
      </summary>
      {section.groups.map((g) =>
        !g.rows.length ? (
          <div key={g.cat} className="line assumed">
            <span>
              {g.cat} <span className="muted small">(gasto esperado)</span>
            </span>
            <span>{money(g.total)}</span>
          </div>
        ) : (
          <details key={g.cat} className="sub">
            <summary>
              <span>
                {g.cat} <span className="muted small">({g.extra ? "gasto esperado" : g.rows.length})</span>
              </span>
              <span>{money(g.total)}</span>
            </summary>
            {g.rows.map((r) => (
              <Line
                key={r.id}
                label={r.desc}
                hint={[shortDate(r.date), r.status === "Paid" ? "pagado" : "pendiente", r.note].filter(Boolean).join(" · ")}
                value={r.amt}
              />
            ))}
            {g.extra && <Line label="Aún sin ingresar" hint="Hasta completar el gasto esperado" value={g.extra} />}
          </details>
        ),
      )}
      {!section.groups.length && <p className="muted small">Nada ingresado.</p>}
    </details>
  );
}
