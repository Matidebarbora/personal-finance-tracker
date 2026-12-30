import { useCallback, useEffect, useState } from "react";
import { api, money } from "./api.js";
import Dashboard from "./Dashboard.jsx";
import TransactionDialog, { ConfirmDialog } from "./Dialogs.jsx";

const shortDate = (iso) =>
  iso ? new Date(iso + "T12:00:00").toLocaleDateString("es-CL", { day: "2-digit", month: "short" }) : "";

const monthName = (period) => {
  const text = new Date(period + "-15T12:00:00").toLocaleDateString("es-CL", { month: "long", year: "numeric" });
  return text[0].toUpperCase() + text.slice(1);
};

function useTheme() {
  const [theme, setTheme] = useState(
    () => localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"),
  );
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }, [theme]);
  return [theme, setTheme];
}

export default function App() {
  const [theme, setTheme] = useTheme();
  const [view, setView] = useState(() => (location.hash === "#dashboard" ? "dashboard" : "movements"));
  useEffect(() => {
    history.replaceState(null, "", view === "dashboard" ? "#dashboard" : " ");
  }, [view]);
  const [meta, setMeta] = useState(null);
  const [period, setPeriod] = useState(null);
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState("all");
  const [editing, setEditing] = useState(null); // transaction, or {} for a new one
  const [deleting, setDeleting] = useState(null);
  const [error, setError] = useState("");

  const fail = (e) => setError(e.message);

  useEffect(() => {
    api("/meta").then((m) => {
      setMeta(m);
      setPeriod(m.current);
    }, fail);
  }, []);

  useEffect(() => {
    if (!period) return;
    let stale = false;
    setError("");
    api(`/period/${period}/open`, "POST").then((d) => !stale && setData(d), fail);
    return () => {
      stale = true;
    };
  }, [period]);

  const reload = useCallback(() => api(`/period/${period}`).then(setData, fail), [period]);
  const act = (path, method = "POST") => api(path, method).then(reload, fail);

  if (!data) return <p className="loading">{error || "Cargando…"}</p>;

  const index = meta.periods.indexOf(period);
  const selected = data.tree.find((n) => n.key === filter) || data.tree[0];
  const ids = new Set(selected.ids);
  const rows = data.transactions.filter((t) => ids.has(t.id));
  const b = data.balances;

  return (
    <div className="layout">
      <nav aria-label="Principal">
        <div className="brand">Wallet</div>
        <div className="theme" role="group" aria-label="Tema">
          {[["dark", "Oscuro"], ["light", "Claro"]].map(([value, label]) => (
            <button key={value} aria-pressed={theme === value} onClick={() => setTheme(value)}>
              {label}
            </button>
          ))}
        </div>
        {[["movements", "Movimientos"], ["dashboard", "Dashboard"]].map(([value, label]) => (
          <button key={value} className="node screen" aria-current={view === value} onClick={() => setView(value)}>
            {label}
          </button>
        ))}
        {view === "movements" && <div className="section">Cuentas y grupos</div>}
        {view === "movements" && data.tree.map((n) => (
          <button
            key={n.key}
            className={`node level-${n.level}`}
            aria-current={n.key === selected.key}
            onClick={() => setFilter(n.key)}
          >
            <span>{n.name}</span>
            <span className="pos">{n.checked ? "✓" : ""}</span>
          </button>
        ))}
      </nav>

      <main>
        <header>
          <div>
            <h1>{monthName(period)}</h1>
            <div className="muted">
              {data.window.map(shortDate).join(" – ")} · {data.checked} de {data.transactions.length} revisados
            </div>
          </div>
          <div className="actions">
            <button aria-label="Período anterior" disabled={index <= 0} onClick={() => setPeriod(meta.periods[index - 1])}>
              ‹
            </button>
            <select aria-label="Período" value={period} onChange={(e) => setPeriod(e.target.value)}>
              {meta.periods.map((p) => (
                <option key={p} value={p}>
                  {monthName(p)}
                </option>
              ))}
            </select>
            <button
              aria-label="Período siguiente"
              disabled={index >= meta.periods.length - 1}
              onClick={() => setPeriod(meta.periods[index + 1])}
            >
              ›
            </button>
            {view === "movements" && (
              <button className="primary" onClick={() => setEditing({})}>
                + Agregar movimiento
              </button>
            )}
          </div>
        </header>

        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}

        {view === "dashboard" ? (
          <Dashboard data={data} theme={theme} monthName={monthName} />
        ) : (
          <>
            <section className="kpis">
              <Kpi label="Saldo actual" value={b.current_bcc} note="Solo lo ya pagado" />
              <Kpi label="Ingresos pendientes" value={b.income_unpaid} note="Por recibir" />
              <Kpi
                label="Comprometido"
                value={b.committed}
                tone="warn"
                note={`Nacional ${money(b.tcn)} · Internac. ${money(b.tci)} · Egresos ${money(b.cc_unpaid)}`}
              />
              <Kpi
                label="Real esperado"
                value={b.real_expected}
                tone={b.real_expected < 0 ? "neg" : "pos"}
                note={b.real_expected < 0 ? "⚠ Usarías el sueldo siguiente" : "Al cierre del período"}
              />
            </section>

            <div className="summary">
              <strong>{selected.name}</strong> — Actual {money(selected.actual)} / Esperado {money(selected.expected)}
            </div>

            <div className="card table">
              <table>
                <thead>
                  <tr>
                    <th>Fecha</th>
                    <th>Descripción</th>
                    <th>Estado</th>
                    <th className="num">Monto</th>
                    <th>Revisado</th>
                    <th>
                      <span className="sr">Acciones</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((t) => (
                    <tr key={t.id}>
                      <td className="muted nowrap">{shortDate(t.date)}</td>
                      <td>
                        {t.desc}
                        <div className="muted small">
                          {[meta.accounts[t.acc], t.cat, t.note, t.installments_left ? `cuotas: ${t.installments_left}` : ""].filter(Boolean).join(" · ")}
                        </div>
                      </td>
                      <td>
                        <button
                          className={`pill ${t.status === "Paid" ? "pos" : "warn"}`}
                          title="Cambiar estado"
                          onClick={() => act(`/transactions/${t.id}/toggle-paid`)}
                        >
                          {t.status === "Paid" ? "Pagado" : "Pendiente"}
                        </button>
                      </td>
                      <td className={`num ${t.type === "Income" ? (t.amt < 0 ? "neg" : "pos") : ""}`}>{money(t.amt)}</td>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Revisado: ${t.desc}`}
                          checked={!!t.checked}
                          onChange={() => act(`/transactions/${t.id}/toggle-checked`)}
                        />
                      </td>
                      <td className="row-actions">
                        <button aria-label={`Editar ${t.desc}`} title="Editar" onClick={() => setEditing(t)}>✎</button>
                        <button aria-label={`Eliminar ${t.desc}`} title="Eliminar" onClick={() => setDeleting(t)}>✕</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!rows.length && <p className="muted empty">No hay movimientos aquí.</p>}
            </div>
          </>
        )}
      </main>

      {editing && (
        <TransactionDialog
          tx={editing}
          meta={meta}
          defaultItem={selected}
          onClose={() => setEditing(null)}
          onSaved={(savedPeriod) => {
            setEditing(null);
            api("/meta").then(setMeta, fail);
            if (savedPeriod === period) reload();
            else setPeriod(savedPeriod);
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          text={`¿Eliminar “${deleting.desc}” por ${money(deleting.amt)}?`}
          onCancel={() => setDeleting(null)}
          onConfirm={() => {
            act(`/transactions/${deleting.id}`, "DELETE");
            setDeleting(null);
          }}
        />
      )}
    </div>
  );
}

function Kpi({ label, value, note, tone = "" }) {
  return (
    <div className="card kpi">
      <div className="muted small">{label}</div>
      <div className={`value ${tone}`}>{money(value)}</div>
      <div className="muted small">{note}</div>
    </div>
  );
}
