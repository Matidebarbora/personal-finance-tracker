import { useEffect, useMemo, useState } from "react";
import { api, money } from "./api.js";
import Chart from "./Chart.jsx";

const compact = (n) =>
  (n < 0 ? "−" : "") +
  (Math.abs(n) >= 1e6
    ? (Math.abs(n) / 1e6).toLocaleString("es-CL", { maximumFractionDigits: 1 }) + " M"
    : Math.round(Math.abs(n) / 1000) + " k");

const CATEGORY_COLORS = ["#3f8fd2", "#e39a3b", "#9b7bd0", "#4bb3a5", "#d9709a", "#8b93a1"];

function charts(dash, monthName, period) {
  const css = getComputedStyle(document.documentElement);
  const v = (name) => css.getPropertyValue(name).trim();
  const text = { color: v("--mut"), fontFamily: "Inter, system-ui, sans-serif" };
  const tooltip = { backgroundColor: v("--card"), borderColor: v("--line"), textStyle: { color: v("--tx") } };
  const axis = { axisLine: { lineStyle: { color: v("--line") } }, axisTick: { show: false }, axisLabel: { ...text, interval: 0 } };
  const values = { type: "value", axisLabel: { ...text, formatter: compact }, splitLine: { lineStyle: { color: v("--line") } } };
  const grid = { left: 56, right: 8, top: 24, bottom: 40 };
  const color = { start: v("--acc"), up: v("--pos"), down: v("--neg") };

  const steps = {
    aria: { enabled: true },
    grid,
    tooltip: {
      ...tooltip,
      formatter: (p) => {
        const s = dash.steps[p.dataIndex];
        return `${s.label}: <b>${money(s.kind === "end" ? s.to : s.to - s.from)}</b>`;
      },
    },
    xAxis: { type: "category", data: dash.steps.map((s) => s.label.replace(" ", "\n")), ...axis },
    yAxis: values,
    series: [
      {
        type: "custom",
        encode: { x: 0, y: [1, 2] },
        data: dash.steps.map((s, i) => [i, s.from, s.to]),
        renderItem: (params, a) => {
          const s = dash.steps[params.dataIndex];
          const from = a.coord([a.value(0), a.value(1)]);
          const to = a.coord([a.value(0), a.value(2)]);
          const width = a.size([1, 0])[0] * 0.56;
          const fill = s.kind === "end" ? (s.to < 0 ? v("--neg") : v("--pos")) : color[s.kind];
          const top = Math.min(from[1], to[1]);
          const height = Math.max(Math.abs(to[1] - from[1]), 1);
          return {
            type: "group",
            children: [
              { type: "rect", shape: { x: from[0] - width / 2, y: top, width, height, r: 3 }, style: { fill } },
              {
                type: "text",
                style: {
                  x: from[0],
                  y: top - 4,
                  text: compact(s.kind === "end" ? s.to : s.to - s.from),
                  textAlign: "center",
                  textVerticalAlign: "bottom",
                  fill: v("--tx"),
                },
              },
            ],
          };
        },
      },
    ],
  };

  const months = {
    aria: { enabled: true },
    grid: { ...grid, bottom: 24 },
    tooltip: { ...tooltip, valueFormatter: money },
    xAxis: { type: "category", data: dash.months.map((m) => monthName(m.period).slice(0, 3)), ...axis },
    yAxis: values,
    series: [
      {
        type: "bar",
        name: "Gasto",
        label: { show: true, position: "top", color: v("--tx"), formatter: (p) => compact(p.value) },
        data: dash.months.map((m) => ({
          value: m.total,
          itemStyle: { color: m.period === period ? v("--acc") : v("--mut"), borderRadius: [4, 4, 0, 0] },
        })),
      },
    ],
  };

  const categories = {
    aria: { enabled: true },
    color: CATEGORY_COLORS,
    tooltip: { ...tooltip, valueFormatter: money },
    series: [
      {
        type: "pie",
        radius: ["62%", "92%"],
        label: { show: false },
        itemStyle: { borderColor: v("--card"), borderWidth: 2 },
        data: dash.categories.map((c) => ({ name: c.name, value: c.total })),
      },
    ],
  };

  return { steps, months, categories };
}

export default function Dashboard({ data, theme, monthName }) {
  const [dash, setDash] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let stale = false;
    setError("");
    api(`/period/${data.period}/dashboard`).then(
      (d) => !stale && setDash({ period: data.period, ...d }),
      (e) => !stale && setError(e.message),
    );
    return () => {
      stale = true;
    };
  }, [data]);

  // Colors come from CSS variables; useTheme sets them in an effect, so build options after it.
  const [painted, setPainted] = useState(theme);
  useEffect(() => setPainted(theme), [theme]);
  const options = useMemo(() => dash && charts(dash, monthName, dash.period), [dash, painted]);

  if (error)
    return (
      <p role="alert" className="error">
        {error}
      </p>
    );
  if (!dash) return <p className="muted">Cargando…</p>;

  const spent = dash.categories.reduce((sum, c) => sum + c.total, 0);

  return (
    <div className="dashboard">
      <section className="card panel wide">
        <h2>Cómo se llega al real esperado</h2>
        <Chart
          option={options.steps}
          height={280}
          label={dash.steps.map((s) => `${s.label} ${money(s.kind === "end" ? s.to : s.to - s.from)}`).join(", ")}
        />
      </section>

      <section className="card panel">
        <h2>Gasto por período</h2>
        <Chart option={options.months} height={240} label="Gasto total de los últimos períodos" />
        <p className="muted small">No incluye los pagos de tarjeta, para no contar dos veces.</p>
      </section>

      <section className="card panel">
        <h2>Gasto por categoría</h2>
        {dash.categories.length ? (
          <div className="donut">
            <Chart option={options.categories} height={200} label="Distribución del gasto por categoría" />
            <ul>
              {dash.categories.map((c, i) => (
                <li key={c.name}>
                  <span className="swatch" style={{ background: CATEGORY_COLORS[i] }} />
                  <span>{c.name}</span>
                  <span className="muted nowrap">
                    {money(c.total)} · {Math.round((c.total / spent) * 100)}%
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="muted">Sin gastos en este período.</p>
        )}
      </section>

      <section className="card panel">
        <h2>Grupos: pagado / ingresado</h2>
        {dash.groups.map((g) => (
          <div className="group-row" key={g.account + g.category}>
            <div>
              {g.category}
              <div className="muted small">{g.account}</div>
            </div>
            <div className="bar">
              <div style={{ width: `${Math.max(0, Math.min(100, (g.actual / g.expected) * 100))}%` }} />
            </div>
            <div className="num muted">
              {money(g.actual)} / {money(g.expected)}
            </div>
          </div>
        ))}
      </section>

      <section className="card panel">
        <h2>Cuotas pendientes</h2>
        {dash.installments.length ? (
          dash.installments.map((c, i) => (
            <div className="installment" key={i}>
              <div>
                {c.desc}
                <div className="muted small">
                  {c.left === 1 ? "Última cuota" : `${c.left} cuotas de ${money(c.amount)}`}
                </div>
              </div>
              <strong>{money(c.total)}</strong>
            </div>
          ))
        ) : (
          <p className="muted">No hay cuotas. Indica las “cuotas restantes” al editar un movimiento.</p>
        )}
      </section>
    </div>
  );
}
