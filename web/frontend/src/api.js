export async function api(path, method = "GET", body) {
  const res = await fetch("/api" + path, {
    method,
    headers: { "X-Wallet": "1", ...(body && { "Content-Type": "application/json" }) },
    body: body && JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : "No se pudo completar la acción.");
  }
  return res.json();
}

export const money = (n) => (n < 0 ? "−$" : "$") + Math.abs(Math.round(n)).toLocaleString("es-CL");
