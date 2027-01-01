import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";

function Modal({ title, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!ref.current.open) ref.current.showModal();
  }, []);
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title}>
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}

export function ConfirmDialog({ text, action = "Eliminar", onCancel, onConfirm }) {
  return (
    <Modal title="Confirmar" onClose={onCancel}>
      <p>{text}</p>
      <div className="buttons">
        <button autoFocus onClick={onCancel}>
          Cancelar
        </button>
        <button className="danger" onClick={onConfirm}>
          {action}
        </button>
      </div>
    </Modal>
  );
}

const today = () => new Date().toLocaleDateString("sv-SE"); // local YYYY-MM-DD

// `span` is the [first, last] date of the month on screen; `spanName` its name.
export default function TransactionDialog({ tx, meta, defaultItem, span, spanName, onClose, onSaved }) {
  const isNew = !tx.id;
  const find = (acc, cat, desc) => meta.items.find((i) => i.acc === acc && i.cat === cat && i.desc === desc);
  // New entry: preselect the item (or first item of the group/account) picked in the sidebar.
  const [prefixAcc, prefixCat] = defaultItem.key.split("/");
  const initial = isNew
    ? meta.items.find((i) => String(i.id) === defaultItem.key.split("/")[2]) ||
      meta.items.find((i) => i.acc === prefixAcc && (!prefixCat || i.cat === prefixCat))
    : find(tx.acc, tx.cat, tx.desc);

  const [form, setForm] = useState({
    item: initial ? String(initial.id) : "",
    // A new entry starts inside the month on screen: today, or its closest date.
    date: tx.date || [span[0], today(), span[1]].sort()[1],
    amt: tx.amt ?? "",
    status: tx.status || "Paid",
    note: tx.note || "",
    installments_left: tx.installments_left || "",
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    const item = meta.items.find((i) => String(i.id) === form.item);
    // A row whose item was removed from the tree keeps its own labels.
    const source = item || (!isNew && tx);
    if (!source) return setError("Elige un ítem.");
    setSaving(true);
    try {
      const body = {
        acc: source.acc,
        type: source.type,
        cat: source.cat,
        desc: source.desc,
        date: form.date,
        amt: Number(form.amt),
        status: form.status,
        note: form.note.trim(),
        installments_left: Number(form.installments_left || 0),
      };
      const res = await api(isNew ? "/transactions" : `/transactions/${tx.id}`, isNew ? "POST" : "PUT", body);
      onSaved(res.period);
    } catch (err) {
      setError(err.message);
      setSaving(false);
    }
  }

  return (
    <Modal title={isNew ? "Agregar movimiento" : "Editar movimiento"} onClose={onClose}>
      <form onSubmit={submit}>
        <label>
          Ítem
          <select value={form.item} onChange={set("item")} required={isNew}>
            <option value="">{isNew ? "Elige…" : `${tx.desc} (fuera del árbol)`}</option>
            {Object.entries(meta.accounts).map(([acc, name]) => (
              <optgroup key={acc} label={name}>
                {meta.items
                  .filter((i) => i.acc === acc)
                  .map((i) => (
                    <option key={i.id} value={i.id}>
                      {i.cat} · {i.desc}
                    </option>
                  ))}
              </optgroup>
            ))}
          </select>
        </label>
        <label>
          Fecha
          <input type="date" value={form.date} onChange={set("date")} required />
        </label>
        {form.date && (form.date < span[0] || form.date > span[1]) && (
          <p role="alert" className="warn small">
            ⚠ Esta fecha no pertenece a {spanName}: se guardará en otro mes.
          </p>
        )}
        <label>
          Monto
          <input type="number" step="any" value={form.amt} onChange={set("amt")} required autoFocus />
        </label>
        <label>
          Estado
          <select value={form.status} onChange={set("status")}>
            <option value="Paid">Pagado</option>
            <option value="Unpaid">Pendiente</option>
          </select>
        </label>
        <label>
          Cuotas restantes
          <input type="number" min="0" step="1" value={form.installments_left} onChange={set("installments_left")} />
        </label>
        <label>
          Nota
          <input value={form.note} onChange={set("note")} />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="buttons">
          <button type="button" onClick={onClose}>
            Cancelar
          </button>
          <button className="primary" disabled={saving}>
            Guardar
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function NameDialog({ title, initial, onClose, onSave }) {
  const [name, setName] = useState(initial);
  const [error, setError] = useState("");
  async function submit(e) {
    e.preventDefault();
    try {
      await onSave(name.trim());
    } catch (err) {
      setError(err.message);
    }
  }
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit}>
        <label>
          Nombre
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={60} autoFocus />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="buttons">
          <button type="button" onClick={onClose}>
            Cancelar
          </button>
          <button className="primary">Guardar</button>
        </div>
      </form>
    </Modal>
  );
}

export function ItemDialog({ meta, defaults, onClose, onSaved }) {
  const [form, setForm] = useState({ acc: defaults.acc || "CC", type: "Expense", cat: defaults.cat || "", desc: "" });
  const [error, setError] = useState("");
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  // An existing group keeps its type, so one group never mixes income and expenses by accident.
  const existing = meta.items.find((i) => i.acc === form.acc && i.cat === form.cat.trim());
  const groups = [...new Set(meta.items.filter((i) => i.acc === form.acc).map((i) => i.cat))];

  async function submit(e) {
    e.preventDefault();
    try {
      await api("/items", "POST", { ...form, type: existing?.type || form.type });
      onSaved();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <Modal title="Nuevo ítem" onClose={onClose}>
      <form onSubmit={submit}>
        <label>
          Cuenta
          <select value={form.acc} onChange={set("acc")}>
            {Object.entries(meta.accounts).map(([acc, name]) => (
              <option key={acc} value={acc}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Grupo
          <input value={form.cat} onChange={set("cat")} list="groups" required maxLength={60} />
          <datalist id="groups">
            {groups.map((g) => (
              <option key={g} value={g} />
            ))}
          </datalist>
        </label>
        <label>
          Tipo
          <select value={existing?.type || form.type} onChange={set("type")} disabled={!!existing}>
            <option value="Expense">Gasto</option>
            <option value="Income">Ingreso</option>
          </select>
        </label>
        <label>
          Nombre del ítem
          <input value={form.desc} onChange={set("desc")} required maxLength={60} autoFocus />
        </label>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="buttons">
          <button type="button" onClick={onClose}>
            Cancelar
          </button>
          <button className="primary">Guardar</button>
        </div>
      </form>
    </Modal>
  );
}
