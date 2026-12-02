import { useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import axios from "axios";
import { api, errMsg } from "@/lib/api";

/* Module Restaurant : client API, petits composants partagés par les écrans internes et les pages publiques. */

export const R = "/restaurant";
export const get = (p, params) => api.get(p, { params }).then((r) => r.data);
export const send = (method, p, body) => api.request({ method, url: p, data: body }).then((r) => r.data);

export function useRq(key, path, opts = {}) {
  return useQuery({ queryKey: ["rs", ...key], queryFn: () => get(path, opts.params), staleTime: 0, ...opts });
}

/** Mutation qui rafraîchit tout le module (une seule saisie, visible partout). */
export function useRm(fn, onDone, okMsg) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["rs"] }); if (okMsg) toast.success(okMsg); onDone?.(r); },
    onError: (e) => toast.error(errMsg(e)),
  });
}

/* Pages publiques : sans jeton Clerk. */
export const pub = axios.create({ baseURL: `${process.env.REACT_APP_BACKEND_URL}/api/public/restaurant` });
export const pget = (p) => pub.get(p).then((r) => r.data);
export const ppost = (p, b) => pub.post(p, b).then((r) => r.data);

export const tr = (v, lang = "fr") => (v && typeof v === "object" ? v[lang] || v.fr || v.en || "" : v || "");
export const CUR = { EUR: "€", CAD: "$" };
export const money = (n, cur = "EUR") => (n == null || n === "" ? "—" : `${Number(n).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${CUR[cur] || cur}`);
export const num = (v) => (v === "" || v == null ? 0 : Number(String(v).replace(",", ".")) || 0);
export const fmtDay = (d, lang = "fr") => (d ? new Date(`${d}T12:00:00`).toLocaleDateString(lang === "en" ? "en-GB" : "fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : "");

export const SLOT_LABEL = { midi: "Midi", soir: "Soir", journee: "Journée", brunch: "Brunch" };
export const KIND_LABEL = { room: "Salle", terrace: "Terrasse", garden: "Jardin", rooftop: "Rooftop", bar: "Bar", whole_venue: "Privatisation totale", guest_room_block: "Bloc de chambres (hôtel)" };
export const CAT_LABEL = { amuse_bouche: "Amuse-bouche", entree: "Entrée", plat: "Plat", fromage: "Fromage", dessert: "Dessert", piece_cocktail: "Pièce cocktail", boisson: "Boisson", accompagnement: "Accompagnement", autre: "Autre" };
export const TAX_LABEL = { food: "Restauration", soft_drink: "Boissons sans alcool", alcohol: "Boissons alcoolisées", room_hire: "Location de salle", service: "Service", fee: "Frais" };
export const UNIT_LABEL = { person: "par personne", flat: "forfait", hour: "par heure", bottle: "par bouteille" };
export const BOOKING_LABEL = { option: "Option", confirmed: "Confirmé", blocked: "Bloqué", pending_email: "Option (e-mail à valider)" };
export const STATUS_LABEL = { demande: "Nouvelle demande", devis_envoye: "Devis envoyé", confirme: "Confirmé", en_preparation: "En préparation", realise: "Réalisé", facture: "Facturé", cloture: "Clôturé", annule: "Annulé", perdu: "Perdu" };

export const inputCls = "h-10 w-full rounded-lg border border-border bg-background px-3 text-sm";
export const areaCls = "min-h-[80px] w-full rounded-lg border border-border bg-background px-3 py-2 text-sm";
export const btn = "inline-flex h-9 items-center justify-center gap-1.5 rounded-full bg-foreground px-4 text-sm font-semibold text-background disabled:opacity-50";
export const btnGhost = "inline-flex h-9 items-center justify-center gap-1.5 rounded-full border border-border px-4 text-sm font-medium hover:bg-accent disabled:opacity-50";
export const card = "rounded-2xl border border-border bg-card p-5";

export function L({ label, children, className = "" }) {
  return <label className={`flex flex-col gap-1 ${className}`}><span className="text-xs font-medium text-muted-foreground">{label}</span>{children}</label>;
}

export function Txt({ value, onChange, ...p }) {
  return <input className={inputCls} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...p} />;
}

export function NumIn({ value, onChange, ...p }) {
  return <input className={inputCls} inputMode="decimal" value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...p} />;
}

export function Sel({ value, onChange, options, empty, ...p }) {
  // Sans choix « vide », le navigateur affiche la 1re option : on l'enregistre vraiment (sinon champ envoyé vide).
  const first = options.length ? (Array.isArray(options[0]) ? options[0][0] : options[0]) : undefined;
  useEffect(() => {
    if (empty === undefined && (value === "" || value == null) && first !== undefined) onChange(first);
  }, [empty, value, first]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <select className={inputCls} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...p}>
      {empty !== undefined && <option value="">{empty}</option>}
      {options.map((o) => (Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o} value={o}>{o}</option>))}
    </select>
  );
}

export function Check({ label, checked, onChange }) {
  return <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />{label}</label>;
}

export function Chips({ options, value = [], onChange }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {options.map(([k, label]) => {
        const on = value.includes(k);
        return <button type="button" key={k} onClick={() => onChange(on ? value.filter((x) => x !== k) : [...value, k])} className={`rounded-full border px-2.5 py-1 text-xs ${on ? "border-foreground bg-foreground text-background" : "border-border"}`}>{label}</button>;
      })}
    </div>
  );
}

export function I18nIn({ value = {}, onChange, area }) {
  const Comp = area ? "textarea" : "input";
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <Comp className={area ? areaCls : inputCls} placeholder="Français" value={value.fr || ""} onChange={(e) => onChange({ ...value, fr: e.target.value })} />
      <Comp className={area ? areaCls : inputCls} placeholder="English" value={value.en || ""} onChange={(e) => onChange({ ...value, en: e.target.value })} />
    </div>
  );
}

export function Modal({ title, onClose, children, wide }) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`mt-10 w-full ${wide ? "max-w-4xl" : "max-w-2xl"} rounded-2xl bg-background p-6 shadow-xl`}>
        <div className="mb-4 flex items-center justify-between"><h3 className="text-lg font-semibold">{title}</h3><button className="text-sm text-muted-foreground" onClick={onClose}>Fermer</button></div>
        {children}
      </div>
    </div>
  );
}

export function Pill({ children, tone = "neutral" }) {
  const t = { neutral: "bg-secondary text-secondary-foreground", ok: "bg-emerald-100 text-emerald-800", warn: "bg-amber-100 text-amber-800", bad: "bg-red-100 text-red-800" }[tone];
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${t}`}>{children}</span>;
}

export function Stat({ label, value, hint }) {
  return <div className={card}><div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div><div className="mt-1 text-2xl font-bold">{value ?? "—"}</div>{hint && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}</div>;
}

export const download = async (path, filename) => {
  const r = await api.get(path, { responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
};

export const copy = (t) => navigator.clipboard?.writeText(t).then(() => toast.success("Copié"));
