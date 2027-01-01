import { useCallback, useEffect, useState } from "react";
import { api, money } from "./api.js";
import Breakdown from "./Breakdown.jsx";
import Dashboard from "./Dashboard.jsx";
import TransactionDialog, { ConfirmDialog, ItemDialog, NameDialog } from "./Dialogs.jsx";

const shortDate = (iso) =>
  iso ? new Date(iso + "T12:00:00").toLocaleDateString("es-CL", { day: "2-digit", month: "short" }) : "";

const monthName = (period) => {
  const text = new Date(period + "-15T12:00:00").toLocaleDateString("es-CL", { month: "long", year: "numeric" });
  return text[0].toUpperCase() + text.slice(1);
};

const plain = (text) => text.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

// A query made of digits ("30.000", "$4490") searches the amount; any query also searches the text.
function matches(t, query, accounts) {
  const q = plain(query.trim());
  if (!q) return true;
  const digits = /^[$\d.,\s−-]+$/.test(q) ? q.replace(/\D/g, "") : "";
  if (digits && String(Math.abs(Math.round(t.amt))).includes(digits)) return true;
  return plain([t.desc, t.cat, t.note, accounts[t.acc], shortDate(t.date)].join(" ")).includes(q);
}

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
  const [view, setView] = useState(() => ({ "#dashboard": "dashboard", "#resumen": "summary" })[location.hash] || "movements");
  useEffect(() => {
    history.replaceState(null, "", { dashboard: "#dashboard", summary: "#resumen" }[view] || " ");
  }, [view]);
  const [meta, setMeta] = useState(null);
  const [period, setPeriod] = useState(null);
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState("all");
  const [editing, setEditing] = useState(null); // transaction, or {} for a new one
  const [confirm, setConfirm] = useState(null); // { text, run }
  const [naming, setNaming] = useState(null); // { title, initial, save }
  const [addingItem, setAddingItem] = useState(false);
  const [picked, setPicked] = useState(() => new Set());
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [movedTo, setMovedTo] = useState(null); // period of a save that landed off screen
  const [collapsed, setCollapsed] = useState(() => new Set(JSON.parse(localStorage.getItem("collapsed") || "[]")));
  useEffect(() => localStorage.setItem("collapsed", JSON.stringify([...collapsed])), [collapsed]);

  const fail = (e) => setError(e.message);

  useEffect(() => {
    api("/meta").then((m) => {
      setMeta(m);
      setPeriod(m.current);
    }, fail);
  }, []);

  useEffect(() => {
    setPicked(new Set());
    setQuery("");
  }, [period, filter]);
  useEffect(() => setMovedTo(null), [period]);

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
  const listed = data.transactions.filter((t) => ids.has(t.id));
  const rows = listed.filter((t) => matches(t, query, meta.accounts));
  const b = data.balances;

  // Ids still on screen: a row deleted one by one must not stay selected.
  const chosen = rows.filter((t) => picked.has(t.id)).map((t) => t.id);
  const pick = (id) => {
    const next = new Set(picked);
    next.has(id) ? next.delete(id) : next.add(id);
    setPicked(next);
  };

  const toggleNode = (key) => {
    const next = new Set(collapsed);
    next.has(key) ? next.delete(key) : next.add(key);
    setCollapsed(next);
  };
  // The tree is a flat list: a node has children if the next one is deeper.
  let hiddenBelow = Infinity;
  const treeRows = data.tree.flatMap((n, i) => {
    if (n.level > hiddenBelow) return [];
    const parent = data.tree[i + 1]?.level > n.level;
    const closed = parent && collapsed.has(n.key);
    hiddenBelow = closed ? n.level : Infinity;
    return [{ ...n, parent, closed }];
  });

  const refreshTree = () => Promise.all([api("/meta").then(setMeta), reload()]).catch(fail);

  // Sidebar selection: "all", "CC", "CC/Group" or "CC/Group/itemId".
  const [selAcc, selCat, selItem] = selected.key === "all" ? [] : selected.key.split("/");
  const groupItems = meta.items.filter((i) => i.acc === selAcc && i.cat === selCat);
  const item = selItem ? groupItems.find((i) => String(i.id) === selItem) : null;

  const rename = () =>
    setNaming({
      title: item ? "Renombrar ítem" : "Renombrar grupo",
      initial: item ? item.desc : selCat,
      save: async (name) => {
        if (item) await api(`/items/${item.id}`, "PATCH", { name });
        else {
          await api("/groups/rename", "POST", { acc: selAcc, cat: selCat, name });
          setFilter(`${selAcc}/${name}`);
        }
        setNaming(null);
        await refreshTree();
      },
    });

  const removeNode = () =>
    setConfirm({
      text: `¿Quitar ${item ? "el ítem" : "el grupo"} “${item ? item.desc : selCat}” del árbol? Sus movimientos se conservan.`,
      run: async () => {
        if (item) await api(`/items/${item.id}`, "DELETE");
        else await api("/groups/delete", "POST", { acc: selAcc, cat: selCat });
        setFilter("all");
        await refreshTree();
      },
    });

  const reviewed = rows.filter((t) => t.checked).map((t) => t.id);
  const uncheckAll = () =>
    setConfirm({
      text: `¿Destildar ${reviewed.length === 1 ? "1 movimiento revisado" : `${reviewed.length} movimientos revisados`} de “${selected.name}”?`,
      action: "Destildar",
      run: async () => {
        await api("/transactions/uncheck", "POST", { ids: reviewed });
        await reload();
      },
    });

  // "Gasto esperado": one figure per expense group; accounts and "Todo" show the sum.
  const isGroup = !!selCat && !selItem;
  const expenseGroup = isGroup && groupItems.some((i) => i.type === "Expense");
  const inScope = data.budgets.filter((x) => !selAcc || x.acc === selAcc);
  const budget = isGroup ? inScope.find((x) => x.cat === selCat)?.amt : undefined;
  const budgetSum = inScope.reduce((sum, x) => sum + x.amt, 0);
  const spent = listed.reduce((sum, t) => sum + t.amt, 0);
  const saveBudget = (amt) =>
    api(`/period/${period}/budget`, "PUT", { acc: selAcc, cat: selCat, amt }).then(reload, fail);

  const removeAll = () =>
    setConfirm({
      text: `¿Borrar ${listed.length === 1 ? "el movimiento" : `los ${listed.length} movimientos`} de “${selected.name}” en ${monthName(period)}? No se puede deshacer.`,
      action: "Borrar",
      run: async () => {
        await api("/transactions/delete", "POST", { ids: listed.map((t) => t.id) });
        await reload();
      },
    });

  const removePicked = () =>
    setConfirm({
      text: `¿Eliminar ${chosen.length === 1 ? "1 movimiento" : `${chosen.length} movimientos`}? No se puede deshacer.`,
      run: async () => {
        await api("/transactions/delete", "POST", { ids: chosen });
        setPicked(new Set());
        await reload();
      },
    });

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
        {view === "movements" && (
          <>
            <div className="section">Cuentas y grupos</div>
            <div className="tree-tools">
              <button onClick={() => setAddingItem(true)}>+ Ítem</button>
              <button onClick={rename} disabled={!selCat}>
                Renombrar
              </button>
              <button onClick={removeNode} disabled={!selCat}>
                Quitar
              </button>
            </div>
          </>
        )}
        {view === "movements" && treeRows.map((n) => (
          <div key={n.key} className={`tree-row level-${n.level}`}>
            {n.parent ? (
              <button
                className="chevron"
                aria-expanded={!n.closed}
                aria-label={`${n.closed ? "Expandir" : "Colapsar"} ${n.name}`}
                onClick={() => toggleNode(n.key)}
              >
                {n.closed ? "▸" : "▾"}
              </button>
            ) : (
              <span className="chevron" />
            )}
            <button className="node" aria-current={n.key === selected.key} onClick={() => setFilter(n.key)}>
              <span>{n.name}</span>
              <span className="pos">{n.checked ? "✓" : ""}</span>
            </button>
          </div>
        ))}
      </nav>

      <main className={view === "movements" ? "fill" : ""}>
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

        {movedTo && (
          <p role="status" className="moved">
            <span>El movimiento se guardó en <strong>{monthName(movedTo)}</strong>.</span>
            <button onClick={() => setPeriod(movedTo)}>Ir a ese mes</button>
            <button onClick={() => setMovedTo(null)}>Cerrar</button>
          </p>
        )}

        {view === "summary" ? (
          <>
            <button className="back" onClick={() => setView("movements")}>
              ← Volver a movimientos
            </button>
            <Breakdown data={data} shortDate={shortDate} />
          </>
        ) : view === "dashboard" ? (
          <Dashboard data={data} theme={theme} monthName={monthName} />
        ) : (
          <>
            {chosen.length > 0 && (
              <div className="bulk">
                <span>{chosen.length === 1 ? "1 seleccionado" : `${chosen.length} seleccionados`}</span>
                <button onClick={() => setPicked(new Set())}>Quitar selección</button>
                <button className="danger" onClick={removePicked}>
                  Eliminar
                </button>
              </div>
            )}

            <div className="card table-card">
              <div className="table-title">
                <strong>{selected.name}</strong>
                <div className="search">
                  <input
                    type="search"
                    aria-label="Buscar por monto o texto"
                    placeholder="Buscar monto o texto…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                  {query.trim() && <span className="muted small">{rows.length} de {listed.length}</span>}
                </div>
                <div className="title-buttons">
                  <button onClick={uncheckAll} disabled={!reviewed.length}>
                    Destildar revisados
                  </button>
                  {selected.key !== "all" && (
                    <button className="danger" onClick={removeAll} disabled={!listed.length}>
                      Borrar entradas
                    </button>
                  )}
                </div>
                <div className="title-totals">
                  <span className="muted">
                    {selected.key.includes("/") ? "Pagado" : "Neto pagado"} {money(selected.actual)} de{" "}
                    {money(selected.expected)} ingresado
                  </span>
                  {expenseGroup ? (
                    <>
                      <BudgetInput key={`${period}/${selected.key}`} value={budget} onSave={saveBudget} />
                      {budget != null && (
                        <span className={budget < spent ? "neg" : "pos"}>
                          {budget < spent ? `Excedido en ${money(spent - budget)}` : `Queda ${money(budget - spent)}`}
                        </span>
                      )}
                    </>
                  ) : (
                    !isGroup && !selItem && budgetSum > 0 && <span>Gasto esperado {money(budgetSum)}</span>
                  )}
                </div>
                {expenseGroup && budget > 0 && <BudgetBar spent={spent} budget={budget} />}
              </div>
              <div className="table">
                <table>
                  <thead>
                    <tr>
                      <th>
                        <input
                          type="checkbox"
                          aria-label="Seleccionar todos"
                          checked={rows.length > 0 && chosen.length === rows.length}
                          onChange={() => setPicked(new Set(chosen.length === rows.length ? [] : rows.map((t) => t.id)))}
                        />
                      </th>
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
                        <td>
                          <input
                            type="checkbox"
                            className="select"
                            aria-label={`Seleccionar ${t.desc}`}
                            checked={picked.has(t.id)}
                            onChange={() => pick(t.id)}
                          />
                        </td>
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
                            className="reviewed"
                            aria-label={`Revisado: ${t.desc}`}
                            checked={!!t.checked}
                            onChange={() => act(`/transactions/${t.id}/toggle-checked`)}
                          />
                        </td>
                        <td className="row-actions">
                          <button aria-label={`Editar ${t.desc}`} title="Editar" onClick={() => setEditing(t)}>✎</button>
                          <button aria-label={`Eliminar ${t.desc}`} title="Eliminar" onClick={() => setConfirm({ text: `¿Eliminar “${t.desc}” por ${money(t.amt)}?`, run: () => act(`/transactions/${t.id}`, "DELETE") })}>✕</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!rows.length && (
                  <p className="muted empty">{listed.length ? "Ningún movimiento coincide." : "No hay movimientos aquí."}</p>
                )}
              </div>
            </div>
          </>
        )}

        {view !== "summary" && (
          <footer aria-label="Resumen del mes">
            <button title="Ver el desglose completo" onClick={() => setView("summary")}>
              <span className="footer-title">Mes</span>
              <Total label="Saldo actual" value={b.current_bcc} />
              <Total label="Ingresos pendientes" value={b.income_unpaid} />
              <Total label="Comprometido" value={b.committed} tone="warn" />
              <Total
                label={b.real_expected < 0 ? "⚠ Real esperado" : "Real esperado"}
                value={b.real_expected}
                tone={b.real_expected < 0 ? "neg" : "pos"}
              />
              <span className="muted">Ver desglose ›</span>
            </button>
          </footer>
        )}
      </main>

      {editing && (
        <TransactionDialog
          tx={editing}
          meta={meta}
          defaultItem={selected}
          span={data.window}
          spanName={monthName(period)}
          onClose={() => setEditing(null)}
          onSaved={(savedPeriod) => {
            setEditing(null);
            api("/meta").then(setMeta, fail);
            // Stay on the month being filled in, even if the row went to another one.
            setMovedTo(savedPeriod === period ? null : savedPeriod);
            reload();
          }}
        />
      )}
      {confirm && (
        <ConfirmDialog
          text={confirm.text}
          action={confirm.action}
          onCancel={() => setConfirm(null)}
          onConfirm={() => {
            setConfirm(null);
            Promise.resolve(confirm.run()).catch(fail);
          }}
        />
      )}
      {naming && (
        <NameDialog title={naming.title} initial={naming.initial} onSave={naming.save} onClose={() => setNaming(null)} />
      )}
      {addingItem && (
        <ItemDialog
          meta={meta}
          defaults={{ acc: selAcc, cat: selCat }}
          onClose={() => setAddingItem(false)}
          onSaved={() => {
            setAddingItem(false);
            refreshTree();
          }}
        />
      )}
    </div>
  );
}

function BudgetInput({ value, onSave }) {
  const format = (n) => (n == null ? "" : Math.round(n).toLocaleString("es-CL"));
  const [text, setText] = useState(() => format(value));
  const save = () => {
    const digits = text.replace(/\D/g, "");
    const next = digits ? Number(digits) : null;
    setText(format(next));
    if (next !== (value ?? null)) onSave(next);
  };
  return (
    <label className="budget">
      Gasto esperado
      <input
        inputMode="numeric"
        placeholder="$"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      />
    </label>
  );
}

// Full width = the expected amount; it fills as entries are added (paid or not).
function BudgetBar({ spent, budget }) {
  const pct = Math.round((spent / budget) * 100);
  return (
    <div className="budget-bar">
      <div
        className={`bar ${spent > budget ? "over" : ""}`}
        role="progressbar"
        aria-label="Avance del gasto esperado"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.max(0, Math.min(pct, 100))}
        aria-valuetext={`${pct}%: ${money(spent)} de ${money(budget)}`}
      >
        <div style={{ width: `${Math.max(0, Math.min(pct, 100))}%` }} />
      </div>
      <span className="muted small">{pct}%</span>
    </div>
  );
}

function Total({ label, value, tone = "" }) {
  return (
    <span className="total">
      <span className="muted">{label}</span>
      <span className={`value ${tone}`}>{money(value)}</span>
    </span>
  );
}
